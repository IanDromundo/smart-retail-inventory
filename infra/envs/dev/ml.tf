# Demand forecasting: tables the forecast feeds, and the role SageMaker runs as.
# Training and batch transform jobs are started by ml/forecast.py; nothing here
# costs money while idle (no endpoint, no notebook).

# Units sold per product per day, maintained by the inventory Lambda.
resource "aws_dynamodb_table" "demand" {
  name         = "${local.prefix}-demand"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "store_product"
  range_key    = "date"

  attribute {
    name = "store_product"
    type = "S"
  }
  attribute {
    name = "date"
    type = "S"
  }
}

# P10 / P50 / P90 forecast per product per day, written by ml/forecast.py.
resource "aws_dynamodb_table" "forecast" {
  name         = "${local.prefix}-forecast"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "store_product"
  range_key    = "date"

  attribute {
    name = "store_product"
    type = "S"
  }
  attribute {
    name = "date"
    type = "S"
  }
}

data "aws_iam_policy_document" "sagemaker_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["sagemaker.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "sagemaker" {
  statement {
    sid       = "ReadWriteMlPrefix"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.lake.arn}/ml/*"]
  }
  statement {
    sid       = "ListLake"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.lake.arn]
  }
  statement {
    sid = "PullAlgorithmImage"
    actions = [
      "ecr:GetAuthorizationToken",
      "ecr:BatchCheckLayerAvailability",
      "ecr:GetDownloadUrlForLayer",
      "ecr:BatchGetImage",
    ]
    resources = ["*"] # GetAuthorizationToken has no resource; images live in an AWS-owned account
  }
  statement {
    sid       = "JobLogsAndMetrics"
    actions   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
    resources = ["arn:aws:logs:${var.region}:${data.aws_caller_identity.current.account_id}:log-group:/aws/sagemaker/*"]
  }
  statement {
    sid       = "JobMetrics"
    actions   = ["cloudwatch:PutMetricData"]
    resources = ["*"]
  }
}

resource "aws_iam_role" "sagemaker" {
  name               = "${local.prefix}-sagemaker-role"
  assume_role_policy = data.aws_iam_policy_document.sagemaker_assume.json
}

resource "aws_iam_role_policy" "sagemaker" {
  name   = "forecast-jobs"
  role   = aws_iam_role.sagemaker.id
  policy = data.aws_iam_policy_document.sagemaker.json
}
