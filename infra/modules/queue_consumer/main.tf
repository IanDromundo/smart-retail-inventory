# SNS subscription -> SQS queue (+ dead-letter queue) -> Lambda, with alarms.
# Instantiated once per consumer so every consumer gets the same safety net.

variable "name" {
  type        = string
  description = "Queue name"
}

variable "topic_arn" {
  type = string
}

variable "event_types" {
  type        = list(string)
  description = "event_type values this consumer receives (SNS filter policy)"
}

variable "lambda_arn" {
  type = string
}

variable "lambda_role_name" {
  type = string
}

variable "lambda_timeout" {
  type    = number
  default = 10
}

variable "max_concurrency" {
  type        = number
  default     = 2
  description = "Most parallel copies of the consumer Lambda (minimum 2)"
}

variable "max_receive_count" {
  type    = number
  default = 3
}

variable "alarm_topic_arn" {
  type        = string
  description = "SNS topic notified when an alarm fires"
}

resource "aws_sqs_queue" "dlq" {
  name                      = "${var.name}-dlq"
  message_retention_seconds = 1209600 # 14 days
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "main" {
  name                       = var.name
  visibility_timeout_seconds = var.lambda_timeout * 6
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = var.max_receive_count
  })
}

data "aws_iam_policy_document" "allow_topic" {
  statement {
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.main.arn]
    principals {
      type        = "Service"
      identifiers = ["sns.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [var.topic_arn]
    }
  }
}

resource "aws_sqs_queue_policy" "main" {
  queue_url = aws_sqs_queue.main.id
  policy    = data.aws_iam_policy_document.allow_topic.json
}

resource "aws_sns_topic_subscription" "main" {
  topic_arn            = var.topic_arn
  protocol             = "sqs"
  endpoint             = aws_sqs_queue.main.arn
  raw_message_delivery = true
  filter_policy        = jsonencode({ event_type = var.event_types })
}

data "aws_iam_policy_document" "consume" {
  statement {
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.main.arn]
  }
}

resource "aws_iam_role_policy" "consume" {
  name   = "consume-${var.name}"
  role   = var.lambda_role_name
  policy = data.aws_iam_policy_document.consume.json
}

resource "aws_lambda_event_source_mapping" "main" {
  event_source_arn        = aws_sqs_queue.main.arn
  function_name           = var.lambda_arn
  batch_size              = 10
  function_response_types = ["ReportBatchItemFailures"]

  # Cap the parallel copies of this consumer. A new account runs at most 10
  # Lambda functions at once; without a cap the consumers crowd out the
  # function that receives sales (503s), and many parallel writers to one
  # product collide in DynamoDB.
  scaling_config {
    maximum_concurrency = var.max_concurrency
  }

  depends_on = [aws_iam_role_policy.consume]
}

resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "${var.name}-dlq-not-empty"
  alarm_description   = "Messages failed ${var.max_receive_count} times and were moved to the dead-letter queue"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dlq.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alarm_topic_arn]
  ok_actions          = [var.alarm_topic_arn]
}

resource "aws_cloudwatch_metric_alarm" "backlog_age" {
  alarm_name          = "${var.name}-backlog-age"
  alarm_description   = "Oldest message has waited more than 5 minutes: the consumer is not keeping up"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateAgeOfOldestMessage"
  dimensions          = { QueueName = aws_sqs_queue.main.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 3
  threshold           = 300
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [var.alarm_topic_arn]
}

output "queue_name" {
  value = aws_sqs_queue.main.name
}

output "queue_arn" {
  value = aws_sqs_queue.main.arn
}

output "dlq_name" {
  value = aws_sqs_queue.dlq.name
}

output "dlq_arn" {
  value = aws_sqs_queue.dlq.arn
}
