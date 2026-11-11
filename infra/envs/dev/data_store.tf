# DynamoDB tables. On-demand billing: no cost while idle.

resource "aws_dynamodb_table" "inventory" {
  name         = "${local.prefix}-inventory"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "store_id"
  range_key    = "product_id"

  attribute {
    name = "store_id"
    type = "S"
  }
  attribute {
    name = "product_id"
    type = "S"
  }

  point_in_time_recovery {
    enabled = true
  }
}

resource "aws_dynamodb_table" "sales" {
  name         = "${local.prefix}-sales"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "store_product"
  range_key    = "sort_key"

  attribute {
    name = "store_product"
    type = "S"
  }
  attribute {
    name = "sort_key"
    type = "S"
  }
}

resource "aws_dynamodb_table" "tasks" {
  name         = "${local.prefix}-tasks"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "task_id"

  attribute {
    name = "task_id"
    type = "S"
  }
  attribute {
    name = "status"
    type = "S"
  }
  attribute {
    name = "created_at"
    type = "S"
  }

  global_secondary_index {
    name            = "status-index"
    projection_type = "ALL"

    key_schema {
      attribute_name = "status"
      key_type       = "HASH"
    }
    key_schema {
      attribute_name = "created_at"
      key_type       = "RANGE"
    }
  }
}

# One record per processed transaction, so a redelivered message is applied once.
resource "aws_dynamodb_table" "idempotency" {
  name         = "${local.prefix}-idempotency"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "id"

  attribute {
    name = "id"
    type = "S"
  }

  ttl {
    attribute_name = "expires_at"
    enabled        = true
  }
}
