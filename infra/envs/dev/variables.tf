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
