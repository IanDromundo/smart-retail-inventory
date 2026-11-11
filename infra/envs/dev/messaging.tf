# Event bus: one topic, fanned out to one queue per consumer.
#
#   sale, restock   -> inventory queue -> update stock
#   stock_updated   -> shortage queue  -> alert + restock task
#   sale, rejected  -> history queue   -> sales record

# Accepted risk (Trivy AWS-0136): the topic is encrypted with the AWS-managed
# SNS key. A customer-managed key is not worth its cost and key policy here.
#trivy:ignore:AWS-0136
resource "aws_sns_topic" "events" {
  name              = "${local.prefix}-events"
  kms_master_key_id = "alias/aws/sns"
}

# Human-facing notifications: shortage alerts and CloudWatch alarms.
# Not encrypted with the AWS-managed key because CloudWatch alarms cannot
# publish to a topic that uses it; use a customer-managed key to encrypt it.
# Accepted risk (Trivy AWS-0095): messages are "stock is low" notices and alarm
# names, with no personal or payment data.
#trivy:ignore:AWS-0095
resource "aws_sns_topic" "alerts" {
  name = "${local.prefix}-alerts"
}

resource "aws_sns_topic_subscription" "alert_email" {
  count     = var.alert_email == "" ? 0 : 1
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

module "inventory_queue" {
  source           = "../../modules/queue_consumer"
  name             = "${local.prefix}-inventory"
  topic_arn        = aws_sns_topic.events.arn
  event_types      = ["sale", "restock"]
  lambda_arn       = module.inventory_fn.arn
  lambda_role_name = module.inventory_fn.role_name
  alarm_topic_arn  = aws_sns_topic.alerts.arn
}

module "shortage_queue" {
  source           = "../../modules/queue_consumer"
  name             = "${local.prefix}-shortage"
  topic_arn        = aws_sns_topic.events.arn
  event_types      = ["stock_updated"]
  lambda_arn       = module.shortage_fn.arn
  lambda_role_name = module.shortage_fn.role_name
  alarm_topic_arn  = aws_sns_topic.alerts.arn
}

module "history_queue" {
  source           = "../../modules/queue_consumer"
  name             = "${local.prefix}-history"
  topic_arn        = aws_sns_topic.events.arn
  event_types      = ["sale", "sale_rejected"]
  lambda_arn       = module.history_fn.arn
  lambda_role_name = module.history_fn.role_name
  alarm_topic_arn  = aws_sns_topic.alerts.arn
}
