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
