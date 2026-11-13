# One dashboard: API golden signals, queue health, function health, business metrics.

locals {
  queues = {
    inventory = module.inventory_queue
    shortage  = module.shortage_queue
    history   = module.history_queue
  }
  functions = [
    module.ingest_fn.name,
    module.inventory_fn.name,
    module.shortage_fn.name,
    module.history_fn.name,
    module.api_fn.name,
  ]
  api_dim = ["ApiId", aws_apigatewayv2_api.main.id]
}

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = "${local.prefix}-overview"

  dashboard_body = jsonencode({
    widgets = concat([
      {
        type = "metric", x = 0, y = 0, width = 8, height = 6
        properties = {
          title   = "API traffic (requests/min)"
          region  = var.region
          stat    = "Sum"
          period  = 60
          metrics = [["AWS/ApiGateway", "Count", local.api_dim[0], local.api_dim[1]]]
        }
      },
      {
        type = "metric", x = 8, y = 0, width = 8, height = 6
        properties = {
          title  = "API latency (ms)"
          region = var.region
          period = 60
          metrics = [
            ["AWS/ApiGateway", "Latency", local.api_dim[0], local.api_dim[1], { stat = "p50", label = "p50" }],
            ["AWS/ApiGateway", "Latency", local.api_dim[0], local.api_dim[1], { stat = "p95", label = "p95" }],
          ]
        }
      },
      {
        type = "metric", x = 16, y = 0, width = 8, height = 6
        properties = {
          title  = "API errors"
          region = var.region
          stat   = "Sum"
          period = 60
          metrics = [
            ["AWS/ApiGateway", "4xx", local.api_dim[0], local.api_dim[1]],
            ["AWS/ApiGateway", "5xx", local.api_dim[0], local.api_dim[1]],
          ]
        }
      },
      {
        type = "metric", x = 0, y = 6, width = 8, height = 6
        properties = {
          title  = "Queue depth (messages waiting)"
          region = var.region
          stat   = "Maximum"
          period = 60
          metrics = [
            for q in values(local.queues) :
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", q.queue_name]
          ]
        }
      },
      {
        type = "metric", x = 8, y = 6, width = 8, height = 6
        properties = {
          title  = "Age of oldest message (s)"
          region = var.region
          stat   = "Maximum"
          period = 60
          metrics = [
            for q in values(local.queues) :
            ["AWS/SQS", "ApproximateAgeOfOldestMessage", "QueueName", q.queue_name]
          ]
        }
      },
      {
        type = "metric", x = 16, y = 6, width = 8, height = 6
        properties = {
          title  = "Dead-letter queues (should stay at 0)"
          region = var.region
          stat   = "Maximum"
          period = 60
          metrics = [
            for q in values(local.queues) :
            ["AWS/SQS", "ApproximateNumberOfMessagesVisible", "QueueName", q.dlq_name]
          ]
        }
      },
      {
        type = "metric", x = 0, y = 12, width = 12, height = 6
        properties = {
          title   = "Lambda errors"
          region  = var.region
          stat    = "Sum"
          period  = 60
          metrics = [for f in local.functions : ["AWS/Lambda", "Errors", "FunctionName", f]]
        }
      },
      {
        type = "metric", x = 12, y = 12, width = 12, height = 6
        properties = {
          title   = "Lambda duration p95 (ms)"
          region  = var.region
          stat    = "p95"
          period  = 60
          metrics = [for f in local.functions : ["AWS/Lambda", "Duration", "FunctionName", f]]
        }
      },
      {
        type = "metric", x = 0, y = 18, width = 8, height = 6
        properties = {
          title   = "Sales accepted per store (per min)"
          region  = var.region
          metrics = [[{ expression = "SEARCH('{SmartRetail,StoreId} MetricName=\"SalesAccepted\"', 'Sum', 60)", id = "e1" }]]
        }
      },
      {
        type = "metric", x = 8, y = 18, width = 8, height = 6
        properties = {
          title   = "Sales rejected (out of stock)"
          region  = var.region
          metrics = [[{ expression = "SEARCH('{SmartRetail,StoreId} MetricName=\"SalesRejected\"', 'Sum', 60)", id = "e1" }]]
        }
      },
      {
        type = "metric", x = 16, y = 18, width = 8, height = 6
        properties = {
          title   = "Shortage alerts opened"
          region  = var.region
          metrics = [[{ expression = "SEARCH('{SmartRetail,StoreId} MetricName=\"ShortageAlerts\"', 'Sum', 60)", id = "e1" }]]
        }
      },
      {
        type = "metric", x = 0, y = 24, width = 8, height = 6
        properties = {
          title   = "Unusual demand flags"
          region  = var.region
          metrics = [[{ expression = "SEARCH('{SmartRetail,StoreId} MetricName=\"DemandAnomalies\"', 'Sum', 60)", id = "e1" }]]
        }
      },
      {
        type = "metric", x = 8, y = 24, width = 8, height = 6
        properties = {
          title  = "Forecast error vs naive baseline (MAE, units/day)"
          region = var.region
          stat   = "Average"
          period = 86400
          metrics = [
            ["SmartRetail", "ForecastMAE"],
            ["SmartRetail", "BaselineMAE"],
            ["SmartRetail", "LiveForecastMAE"],
          ]
        }
      },
      ], var.enable_firehose ? [
      {
        type = "metric", x = 16, y = 24, width = 8, height = 6
        properties = {
          title  = "Events delivered to the data lake"
          region = var.region
          stat   = "Sum"
          period = 60
          metrics = [
            ["AWS/Firehose", "IncomingRecords", "DeliveryStreamName", aws_kinesis_firehose_delivery_stream.sales[0].name],
            ["AWS/Firehose", "DeliveryToS3.Records", "DeliveryStreamName", aws_kinesis_firehose_delivery_stream.sales[0].name],
          ]
        }
      },
    ] : [])
  })
}

resource "aws_cloudwatch_metric_alarm" "api_5xx" {
  alarm_name          = "${local.prefix}-api-5xx"
  alarm_description   = "The API returned server errors"
  namespace           = "AWS/ApiGateway"
  metric_name         = "5xx"
  dimensions          = { ApiId = aws_apigatewayv2_api.main.id }
  statistic           = "Sum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 5
  comparison_operator = "GreaterThanOrEqualToThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
}
