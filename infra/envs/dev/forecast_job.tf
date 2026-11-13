# Nightly forecast job.
#
#   EventBridge Scheduler (every day 20:00, Europe/Madrid)
#     -> Step Functions workflow
#          1. forecast function, "collect": today's sales -> history in S3
#          2. SageMaker processing job: retrain linear + logistic regression on
#             the whole history and predict tomorrow (ml/nightly_train.py)
#          3. forecast function, "load": predictions -> DynamoDB -> dashboard
#          on any failure: email through the alerts topic
#
# The history bucket is created by infra/bootstrap, so the history survives a
# `terraform destroy` of this environment. Start a run by hand with
# scripts/run_forecast.sh.
#
# Why a processing job and not a training job: this project's SageMaker limits
# allow no CPU machines for training jobs (only GPU ones), but allow ml.t3
# machines for processing jobs. The script is the same either way.

locals {
  history_bucket     = var.history_bucket != "" ? var.history_bucket : "sri-history-${data.aws_caller_identity.current.account_id}"
  history_bucket_arn = "arn:aws:s3:::${local.history_bucket}"
  forecast_job_name  = "${local.prefix}-forecast"
  forecast_job_arn   = "arn:aws:sagemaker:${var.region}:${data.aws_caller_identity.current.account_id}:processing-job/${local.forecast_job_name}-*"
}

# The training script, uploaded where the SageMaker job can read it.
resource "aws_s3_object" "forecast_code" {
  bucket      = local.history_bucket
  key         = "code/nightly_train.py"
  source      = "${path.module}/../../../ml/nightly_train.py"
  source_hash = filemd5("${path.module}/../../../ml/nightly_train.py")
}

# --- the function that runs before and after the SageMaker job ---------------

data "aws_iam_policy_document" "forecast_fn" {
  statement {
    sid       = "ReadTodaysSales"
    actions   = ["dynamodb:Scan"]
    resources = [aws_dynamodb_table.demand.arn]
  }
  statement {
    sid       = "ReadAndWriteForecasts"
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem"]
    resources = [aws_dynamodb_table.forecast.arn]
  }
  statement {
    sid       = "ShowForecastOnProducts"
    actions   = ["dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.inventory.arn]
  }
  statement {
    sid       = "AddTodayToHistory"
    actions   = ["s3:PutObject"]
    resources = ["${local.history_bucket_arn}/history/daily/*"]
  }
  statement {
    sid       = "ReadPredictions"
    actions   = ["s3:GetObject"]
    resources = ["${local.history_bucket_arn}/models/*"]
  }
}

module "forecast_fn" {
  source      = "../../modules/lambda_function"
  name        = "${local.prefix}-forecast"
  source_dir  = "${local.services_dir}/forecast"
  policy_json = data.aws_iam_policy_document.forecast_fn.json
  timeout     = 120
  environment = {
    DEMAND_TABLE    = aws_dynamodb_table.demand.name
    FORECAST_TABLE  = aws_dynamodb_table.forecast.name
    INVENTORY_TABLE = aws_dynamodb_table.inventory.name
    HISTORY_BUCKET  = local.history_bucket
    JOB_PREFIX      = local.forecast_job_name
  }
}

# --- what the SageMaker job may touch -----------------------------------------

data "aws_iam_policy_document" "sagemaker_nightly" {
  statement {
    sid       = "ReadHistoryAndCode"
    actions   = ["s3:GetObject"]
    resources = ["${local.history_bucket_arn}/history/*", "${local.history_bucket_arn}/code/*"]
  }
  statement {
    sid       = "ListHistoryBucket"
    actions   = ["s3:ListBucket"]
    resources = [local.history_bucket_arn]
  }
  statement {
    sid       = "WriteModelsAndPredictions"
    actions   = ["s3:PutObject"]
    resources = ["${local.history_bucket_arn}/models/*"]
  }
}

resource "aws_iam_role_policy" "sagemaker_nightly" {
  name   = "nightly-forecast"
  role   = aws_iam_role.sagemaker.id
  policy = data.aws_iam_policy_document.sagemaker_nightly.json
}

# --- the workflow ---------------------------------------------------------------

data "aws_iam_policy_document" "forecast_workflow_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "forecast_workflow" {
  statement {
    sid       = "CallTheForecastFunction"
    actions   = ["lambda:InvokeFunction"]
    resources = [module.forecast_fn.arn]
  }
  statement {
    sid       = "RunTheSageMakerJob"
    actions   = ["sagemaker:CreateProcessingJob", "sagemaker:DescribeProcessingJob", "sagemaker:StopProcessingJob", "sagemaker:AddTags"]
    resources = [local.forecast_job_arn]
  }
  statement {
    sid       = "HandTheJobItsRole"
    actions   = ["iam:PassRole"]
    resources = [aws_iam_role.sagemaker.arn]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["sagemaker.amazonaws.com"]
    }
  }
  statement {
    sid       = "WaitForTheJob" # Step Functions tracks the job through this managed rule
    actions   = ["events:PutTargets", "events:PutRule", "events:DescribeRule"]
    resources = ["arn:aws:events:${var.region}:${data.aws_caller_identity.current.account_id}:rule/StepFunctionsGetEventsForSageMakerProcessingJobsRule"]
  }
  statement {
    sid       = "EmailOnFailure"
    actions   = ["sns:Publish"]
    resources = [aws_sns_topic.alerts.arn]
  }
  statement {
    sid       = "Tracing"
    actions   = ["xray:PutTraceSegments", "xray:PutTelemetryRecords", "xray:GetSamplingRules", "xray:GetSamplingTargets"]
    resources = ["*"] # X-Ray actions do not support resource-level permissions
  }
}

resource "aws_iam_role" "forecast_workflow" {
  name               = "${local.prefix}-forecast-workflow-role"
  assume_role_policy = data.aws_iam_policy_document.forecast_workflow_assume.json
}

resource "aws_iam_role_policy" "forecast_workflow" {
  name   = "run-forecast"
  role   = aws_iam_role.forecast_workflow.id
  policy = data.aws_iam_policy_document.forecast_workflow.json
}

locals {
  forecast_retry = [{
    ErrorEquals     = ["Lambda.ServiceException", "Lambda.TooManyRequestsException", "Lambda.SdkClientException"]
    IntervalSeconds = 5
    MaxAttempts     = 3
    BackoffRate     = 2
  }]
  forecast_catch = [{
    ErrorEquals = ["States.ALL"]
    ResultPath  = "$.error"
    Next        = "NotifyFailure"
  }]
}

resource "aws_sfn_state_machine" "forecast" {
  name     = "${local.prefix}-nightly-forecast"
  role_arn = aws_iam_role.forecast_workflow.arn

  tracing_configuration {
    enabled = true
  }

  definition = jsonencode({
    Comment = "Every evening: add today's sales to the history, retrain the model in SageMaker, store tomorrow's forecast."
    StartAt = "CollectTodaysSales"
    States = {
      CollectTodaysSales = {
        Type     = "Task"
        Resource = "arn:aws:states:::lambda:invoke"
        Parameters = {
          FunctionName = module.forecast_fn.arn
          Payload      = { action = "collect" }
        }
        ResultSelector = { "value.$" = "$.Payload" }
        ResultPath     = "$.collect"
        Retry          = local.forecast_retry
        Catch          = local.forecast_catch
        Next           = "TrainAndPredict"
      }
      TrainAndPredict = {
        Type     = "Task"
        Resource = "arn:aws:states:::sagemaker:createProcessingJob.sync"
        Parameters = {
          "ProcessingJobName.$" = "$.collect.value.job_name"
          RoleArn               = aws_iam_role.sagemaker.arn
          AppSpecification = {
            ImageUri               = var.forecast_image
            ContainerEntrypoint    = ["python3", "/opt/ml/processing/input/code/nightly_train.py"]
            "ContainerArguments.$" = "$.collect.value.container_arguments"
          }
          ProcessingInputs = [
            {
              InputName = "code"
              S3Input = {
                S3Uri       = "s3://${local.history_bucket}/code/"
                LocalPath   = "/opt/ml/processing/input/code"
                S3DataType  = "S3Prefix"
                S3InputMode = "File"
              }
            },
            {
              InputName = "train"
              S3Input = {
                S3Uri       = "s3://${local.history_bucket}/history/"
                LocalPath   = "/opt/ml/processing/input/train"
                S3DataType  = "S3Prefix"
                S3InputMode = "File"
              }
            },
          ]
          ProcessingOutputConfig = {
            Outputs = [{
              OutputName = "model"
              S3Output = {
                "S3Uri.$"    = "$.collect.value.output_s3_uri"
                LocalPath    = "/opt/ml/processing/output"
                S3UploadMode = "EndOfJob"
              }
            }]
          }
          ProcessingResources = {
            ClusterConfig = {
              InstanceCount  = 1
              InstanceType   = var.forecast_instance_type
              VolumeSizeInGB = 5
            }
          }
          StoppingCondition = { MaxRuntimeInSeconds = 1200 }
        }
        ResultPath = "$.job"
        Catch      = local.forecast_catch
        Next       = "LoadPredictions"
      }
      LoadPredictions = {
        Type     = "Task"
        Resource = "arn:aws:states:::lambda:invoke"
        Parameters = {
          FunctionName = module.forecast_fn.arn
          Payload = {
            action            = "load"
            "output_prefix.$" = "$.collect.value.output_prefix"
          }
        }
        ResultSelector = { "value.$" = "$.Payload" }
        ResultPath     = "$.load"
        Retry          = local.forecast_retry
        Catch          = local.forecast_catch
        End            = true
      }
      NotifyFailure = {
        Type     = "Task"
        Resource = "arn:aws:states:::sns:publish"
        Parameters = {
          TopicArn    = aws_sns_topic.alerts.arn
          Subject     = "Nightly forecast failed"
          "Message.$" = "States.Format('The nightly forecast workflow failed. Details: {}', States.JsonToString($.error))"
        }
        Next = "Failed"
      }
      Failed = {
        Type  = "Fail"
        Error = "ForecastFailed"
      }
    }
  })

  depends_on = [aws_iam_role_policy.forecast_workflow]
}

# --- the schedule ---------------------------------------------------------------

data "aws_iam_policy_document" "forecast_schedule_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com", "events.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "forecast_schedule" {
  statement {
    actions   = ["states:StartExecution"]
    resources = [aws_sfn_state_machine.forecast.arn]
  }
}

resource "aws_iam_role" "forecast_schedule" {
  name               = "${local.prefix}-forecast-schedule-role"
  assume_role_policy = data.aws_iam_policy_document.forecast_schedule_assume.json
}

resource "aws_iam_role_policy" "forecast_schedule" {
  name   = "start-forecast"
  role   = aws_iam_role.forecast_schedule.id
  policy = data.aws_iam_policy_document.forecast_schedule.json
}

# Every day at 20:00 local time. EventBridge Scheduler knows time zones, so the
# job stays at 20:00 when the clocks change.
resource "aws_scheduler_schedule" "forecast" {
  count                        = var.forecast_use_scheduler ? 1 : 0
  name                         = "${local.prefix}-nightly-forecast"
  description                  = "Retrain the sales forecast every evening"
  schedule_expression          = var.forecast_schedule
  schedule_expression_timezone = var.forecast_timezone

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = aws_sfn_state_machine.forecast.arn
    role_arn = aws_iam_role.forecast_schedule.arn
    input    = jsonencode({ source = "schedule" })

    retry_policy {
      maximum_retry_attempts       = 2
      maximum_event_age_in_seconds = 3600
    }
  }

  depends_on = [aws_iam_role_policy.forecast_schedule]
}

# Fallback if EventBridge Scheduler is not available in the project: a classic
# EventBridge rule. Rules only know UTC, so 20:00 in Madrid is 19:00 UTC in
# winter and 18:00 UTC in summer.
resource "aws_cloudwatch_event_rule" "forecast" {
  count               = var.forecast_use_scheduler ? 0 : 1
  name                = "${local.prefix}-nightly-forecast"
  description         = "Retrain the sales forecast every evening (UTC)"
  schedule_expression = var.forecast_schedule_utc
}

resource "aws_cloudwatch_event_target" "forecast" {
  count    = var.forecast_use_scheduler ? 0 : 1
  rule     = aws_cloudwatch_event_rule.forecast[0].name
  arn      = aws_sfn_state_machine.forecast.arn
  role_arn = aws_iam_role.forecast_schedule.arn
  input    = jsonencode({ source = "schedule" })
}
