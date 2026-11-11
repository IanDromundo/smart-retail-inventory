# Lambda functions. Each has its own role, allowed only what it uses.

locals {
  services_dir = "${path.module}/../../../services"
}

# --- ingest: POST /sales -------------------------------------------------

data "aws_iam_policy_document" "ingest" {
  statement {
    actions   = ["dynamodb:GetItem"]
    resources = [aws_dynamodb_table.inventory.arn]
  }
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.events.arn]
  }
}

module "ingest_fn" {
  source      = "../../modules/lambda_function"
  name        = "${local.prefix}-ingest"
  source_dir  = "${local.services_dir}/ingest"
  policy_json = data.aws_iam_policy_document.ingest.json
  environment = {
    EVENTS_TOPIC_ARN = aws_sns_topic.events.arn
    INVENTORY_TABLE  = aws_dynamodb_table.inventory.name
    SALES_API_KEY    = random_password.sales_api_key.result
  }
}

# --- inventory consumer --------------------------------------------------

data "aws_iam_policy_document" "inventory" {
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.inventory.arn]
  }
  statement {
    actions   = ["dynamodb:PutItem"]
    resources = [aws_dynamodb_table.idempotency.arn]
  }
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.demand.arn]
  }
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.events.arn]
  }
}

module "inventory_fn" {
  source      = "../../modules/lambda_function"
  name        = "${local.prefix}-inventory"
  source_dir  = "${local.services_dir}/inventory"
  policy_json = data.aws_iam_policy_document.inventory.json
  environment = {
    EVENTS_TOPIC_ARN  = aws_sns_topic.events.arn
    INVENTORY_TABLE   = aws_dynamodb_table.inventory.name
    IDEMPOTENCY_TABLE = aws_dynamodb_table.idempotency.name
    DEMAND_TABLE      = aws_dynamodb_table.demand.name
  }
}

# --- shortage consumer ---------------------------------------------------

data "aws_iam_policy_document" "shortage" {
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.inventory.arn]
  }
  statement {
    actions   = ["dynamodb:PutItem"]
    resources = [aws_dynamodb_table.tasks.arn]
  }
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }
}

module "shortage_fn" {
  source      = "../../modules/lambda_function"
  name        = "${local.prefix}-shortage"
  source_dir  = "${local.services_dir}/shortage"
  policy_json = data.aws_iam_policy_document.shortage.json
  environment = {
    ALERTS_TOPIC_ARN = aws_sns_topic.alerts.arn
    INVENTORY_TABLE  = aws_dynamodb_table.inventory.name
    TASKS_TABLE      = aws_dynamodb_table.tasks.name
  }
}

# --- history consumer ----------------------------------------------------

data "aws_iam_policy_document" "history" {
  statement {
    actions   = ["dynamodb:PutItem"]
    resources = [aws_dynamodb_table.sales.arn]
  }
}

module "history_fn" {
  source      = "../../modules/lambda_function"
  name        = "${local.prefix}-history"
  source_dir  = "${local.services_dir}/history"
  policy_json = data.aws_iam_policy_document.history.json
  environment = {
    SALES_TABLE = aws_dynamodb_table.sales.name
  }
}

# --- dashboard API -------------------------------------------------------

data "aws_iam_policy_document" "api" {
  statement {
    actions   = ["dynamodb:Query", "dynamodb:Scan"]
    resources = [aws_dynamodb_table.inventory.arn]
  }
  statement {
    actions = ["dynamodb:Query"]
    resources = [
      aws_dynamodb_table.sales.arn,
      aws_dynamodb_table.forecast.arn,
      "${aws_dynamodb_table.tasks.arn}/index/status-index",
    ]
  }
  statement {
    actions   = ["dynamodb:GetItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.tasks.arn]
  }
  statement {
    sid       = "SnoozeAfterReject"
    actions   = ["dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.inventory.arn]
  }
  statement {
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.events.arn]
  }
}

module "api_fn" {
  source      = "../../modules/lambda_function"
  name        = "${local.prefix}-api"
  source_dir  = "${local.services_dir}/api"
  policy_json = data.aws_iam_policy_document.api.json
  # The dashboard page is served by this function at GET /.
  extra_files = {
    "index.html" = "${path.module}/../../../frontend/index.html"
  }
  environment = {
    EVENTS_TOPIC_ARN    = aws_sns_topic.events.arn
    INVENTORY_TABLE     = aws_dynamodb_table.inventory.name
    SALES_TABLE         = aws_dynamodb_table.sales.name
    TASKS_TABLE         = aws_dynamodb_table.tasks.name
    FORECAST_TABLE      = aws_dynamodb_table.forecast.name
    AUTH_REQUIRED       = "true"
    COGNITO_REGION      = var.region
    USER_POOL_CLIENT_ID = aws_cognito_user_pool_client.dashboard.id
    SNOOZE_SECONDS      = tostring(var.reject_snooze_seconds)
  }
}
