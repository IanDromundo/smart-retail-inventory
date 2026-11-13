variable "region" {
  type    = string
  default = "eu-north-1"
}

variable "project" {
  type    = string
  default = "sri"
}

variable "environment" {
  type    = string
  default = "dev"
}

variable "alert_email" {
  type        = string
  default     = ""
  description = "Address that receives shortage alerts and alarms. Empty = no email subscription."
}

variable "cors_allowed_origins" {
  type        = list(string)
  default     = ["*"]
  description = "Origins allowed to call the API from a browser. Tighten once the dashboard is hosted."
}

locals {
  prefix = "${var.project}-${var.environment}"
}

variable "enable_firehose" {
  type        = bool
  default     = false
  description = "Stream events to the data lake through Amazon Data Firehose. Needs the Paid plan in the new AWS experience."
}

variable "enable_simulator" {
  type        = bool
  default     = true
  description = "Run the sales simulator on an EC2 instance (about 0.01 USD per hour while the stack is up)."
}

variable "simulator_instance_type" {
  type    = string
  default = "t3.micro"
}

variable "reject_snooze_seconds" {
  type        = number
  default     = 3600
  description = "After a manager rejects a restock task, no new alert is raised for this product for this long."
}

variable "history_bucket" {
  type        = string
  default     = ""
  description = "Bucket with the sales history and models, created by infra/bootstrap. Empty = sri-history-<account id>."
}

variable "forecast_image" {
  type        = string
  default     = "662702820516.dkr.ecr.eu-north-1.amazonaws.com/sagemaker-scikit-learn:1.2-1-cpu-py3"
  description = "SageMaker scikit-learn container for the nightly forecast. The registry account differs per Region."
}

variable "forecast_instance_type" {
  type        = string
  default     = "ml.t3.medium"
  description = "Machine for the nightly SageMaker processing job."
}

variable "forecast_schedule" {
  type        = string
  default     = "cron(0 20 * * ? *)"
  description = "When the nightly forecast runs, in forecast_timezone."
}

variable "forecast_timezone" {
  type    = string
  default = "Europe/Madrid"
}

variable "forecast_use_scheduler" {
  type        = bool
  default     = true
  description = "true = EventBridge Scheduler (time-zone aware). false = EventBridge rule on forecast_schedule_utc."
}

variable "forecast_schedule_utc" {
  type        = string
  default     = "cron(0 19 * * ? *)"
  description = "Only used when forecast_use_scheduler is false. 19:00 UTC is 20:00 in Madrid in winter."
}
