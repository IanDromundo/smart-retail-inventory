# Data lake: a fourth subscriber on the events topic streams every sale to S3.
# The three operational consumers are untouched, which is the point of fan-out.
#
#   raw/sales/dt=YYYY-MM-DD/   JSON lines (gzip), as received
#   ml/<run>/                  training data, models, forecasts, metrics
#   athena-results/            query output

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "lake" {
  bucket        = "${local.prefix}-lake-${data.aws_caller_identity.current.account_id}"
  force_destroy = var.environment != "prod" # lets `terraform destroy` remove a non-empty dev bucket
}

resource "aws_s3_bucket_public_access_block" "lake" {
  bucket                  = aws_s3_bucket.lake.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

# Accepted risk (Trivy AWS-0132): the lake is encrypted with S3-managed keys
# (SSE-S3) and holds simulated sales only. A customer-managed KMS key would add
# cost and key policies for every reader (Athena, SageMaker, Firehose).
#trivy:ignore:AWS-0132
resource "aws_s3_bucket_server_side_encryption_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "lake" {
  bucket = aws_s3_bucket.lake.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id

  rule {
    id     = "expire-query-results"
    status = "Enabled"
    filter {
      prefix = "athena-results/"
    }
    expiration {
      days = 7
    }
  }

  rule {
    id     = "archive-old-raw-data"
    status = "Enabled"
    filter {
      prefix = "raw/"
    }
    transition {
      days          = 90
      storage_class = "STANDARD_IA"
    }
    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
}

# --- Firehose: SNS -> S3 ----------------------------------------------------
# Amazon Data Firehose is only available on the Paid plan of the new AWS
# experience, so it is off by default. Turn it on with -var enable_firehose=true
# once the project is upgraded. Without it, the lake bucket, Glue table and
# Athena still work with data uploaded directly (simulator backfill + aws s3 sync).

data "aws_iam_policy_document" "firehose_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["firehose.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "firehose" {
  count = var.enable_firehose ? 1 : 0

  statement {
    actions   = ["s3:PutObject", "s3:AbortMultipartUpload"]
    resources = ["${aws_s3_bucket.lake.arn}/raw/*", "${aws_s3_bucket.lake.arn}/errors/*"]
  }
  statement {
    actions   = ["s3:GetBucketLocation", "s3:ListBucket", "s3:ListBucketMultipartUploads"]
    resources = [aws_s3_bucket.lake.arn]
  }
  statement {
    actions   = ["logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.firehose[0].arn}:*"]
  }
}

resource "aws_iam_role" "firehose" {
  count = var.enable_firehose ? 1 : 0

  name               = "${local.prefix}-firehose-role"
  assume_role_policy = data.aws_iam_policy_document.firehose_assume.json
}

resource "aws_iam_role_policy" "firehose" {
  count = var.enable_firehose ? 1 : 0

  name   = "write-lake"
  role   = aws_iam_role.firehose[0].id
  policy = data.aws_iam_policy_document.firehose[0].json
}

resource "aws_cloudwatch_log_group" "firehose" {
  count = var.enable_firehose ? 1 : 0

  name              = "/aws/firehose/${local.prefix}-sales"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_stream" "firehose" {
  count = var.enable_firehose ? 1 : 0

  name           = "delivery"
  log_group_name = aws_cloudwatch_log_group.firehose[0].name
}

resource "aws_kinesis_firehose_delivery_stream" "sales" {
  count = var.enable_firehose ? 1 : 0

  name        = "${local.prefix}-sales"
  destination = "extended_s3"

  server_side_encryption {
    enabled = true
  }

  extended_s3_configuration {
    role_arn            = aws_iam_role.firehose[0].arn
    bucket_arn          = aws_s3_bucket.lake.arn
    prefix              = "raw/sales/dt=!{timestamp:yyyy-MM-dd}/"
    error_output_prefix = "errors/sales/!{firehose:error-output-type}/dt=!{timestamp:yyyy-MM-dd}/"
    buffering_interval  = 60
    buffering_size      = 5
    compression_format  = "GZIP"

    cloudwatch_logging_options {
      enabled         = true
      log_group_name  = aws_cloudwatch_log_group.firehose[0].name
      log_stream_name = aws_cloudwatch_log_stream.firehose[0].name
    }
  }
}

data "aws_iam_policy_document" "sns_firehose_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "sns_firehose" {
  count = var.enable_firehose ? 1 : 0

  statement {
    actions   = ["firehose:PutRecord", "firehose:PutRecordBatch"]
    resources = [aws_kinesis_firehose_delivery_stream.sales[0].arn]
  }
}

resource "aws_iam_role" "sns_firehose" {
  count = var.enable_firehose ? 1 : 0

  name               = "${local.prefix}-sns-firehose-role"
  assume_role_policy = data.aws_iam_policy_document.sns_firehose_assume.json
}

resource "aws_iam_role_policy" "sns_firehose" {
  count = var.enable_firehose ? 1 : 0

  name   = "put-records"
  role   = aws_iam_role.sns_firehose[0].id
  policy = data.aws_iam_policy_document.sns_firehose[0].json
}

resource "aws_sns_topic_subscription" "lake" {
  count = var.enable_firehose ? 1 : 0

  topic_arn             = aws_sns_topic.events.arn
  protocol              = "firehose"
  endpoint              = aws_kinesis_firehose_delivery_stream.sales[0].arn
  subscription_role_arn = aws_iam_role.sns_firehose[0].arn
  raw_message_delivery  = true
  filter_policy         = jsonencode({ event_type = ["sale", "sale_rejected", "restock"] })

  depends_on = [aws_iam_role_policy.sns_firehose]
}

# --- Catalog and Athena -----------------------------------------------------

resource "aws_glue_catalog_database" "lake" {
  name = replace("${local.prefix}_lake", "-", "_")
}

# Partition projection: Athena works out the dt= partitions from the date
# range, so no crawler or "MSCK REPAIR" is needed when a new day arrives.
resource "aws_glue_catalog_table" "sales_raw" {
  name          = "sales_raw"
  database_name = aws_glue_catalog_database.lake.name
  table_type    = "EXTERNAL_TABLE"

  parameters = {
    "classification"              = "json"
    "compressionType"             = "gzip"
    "projection.enabled"          = "true"
    "projection.dt.type"          = "date"
    "projection.dt.format"        = "yyyy-MM-dd"
    "projection.dt.range"         = "2024-01-01,NOW"
    "projection.dt.interval"      = "1"
    "projection.dt.interval.unit" = "DAYS"
    "storage.location.template"   = "s3://${aws_s3_bucket.lake.bucket}/raw/sales/dt=$${dt}/"
  }

  partition_keys {
    name = "dt"
    type = "string"
  }

  storage_descriptor {
    location      = "s3://${aws_s3_bucket.lake.bucket}/raw/sales/"
    input_format  = "org.apache.hadoop.mapred.TextInputFormat"
    output_format = "org.apache.hadoop.hive.ql.io.HiveIgnoreKeyTextOutputFormat"

    ser_de_info {
      serialization_library = "org.openx.data.jsonserde.JsonSerDe"
      parameters            = { "ignore.malformed.json" = "true" }
    }

    columns {
      name = "event_type"
      type = "string"
    }
    columns {
      name = "transaction_id"
      type = "string"
    }
    columns {
      name = "store_id"
      type = "string"
    }
    columns {
      name = "product_id"
      type = "string"
    }
    columns {
      name = "quantity"
      type = "int"
    }
    columns {
      name = "unit_price"
      type = "double"
    }
    columns {
      name = "timestamp"
      type = "string"
    }
  }
}

resource "aws_athena_workgroup" "main" {
  name          = local.prefix
  force_destroy = true

  configuration {
    enforce_workgroup_configuration = true
    bytes_scanned_cutoff_per_query  = 1073741824 # 1 GB cap per query, as a cost guard

    result_configuration {
      output_location = "s3://${aws_s3_bucket.lake.bucket}/athena-results/"
      encryption_configuration {
        encryption_option = "SSE_S3"
      }
    }
  }
}

resource "aws_athena_named_query" "daily_demand" {
  name      = "daily-demand"
  workgroup = aws_athena_workgroup.main.id
  database  = aws_glue_catalog_database.lake.name
  query     = <<-SQL
    SELECT store_id, product_id, substr("timestamp", 1, 10) AS day, SUM(quantity) AS units
    FROM sales_raw
    WHERE event_type = 'sale'
    GROUP BY 1, 2, 3
    ORDER BY 1, 2, 3
  SQL
}

resource "aws_athena_named_query" "lost_sales" {
  name      = "lost-sales-last-30-days"
  workgroup = aws_athena_workgroup.main.id
  database  = aws_glue_catalog_database.lake.name
  query     = <<-SQL
    SELECT store_id, product_id,
           SUM(quantity) AS units_not_sold,
           ROUND(SUM(quantity * unit_price), 2) AS revenue_lost
    FROM sales_raw
    WHERE event_type = 'sale_rejected'
      AND dt >= date_format(date_add('day', -30, current_date), '%Y-%m-%d')
    GROUP BY 1, 2
    ORDER BY revenue_lost DESC
  SQL
}
