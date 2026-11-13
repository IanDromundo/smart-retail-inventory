# Run once: creates the S3 bucket that stores Terraform state for all environments.
# This configuration keeps its own state locally (it cannot store state in a
# bucket that does not exist yet).

terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}

variable "region" {
  type    = string
  default = "eu-north-1"
}

provider "aws" {
  region = var.region
}

data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "state" {
  bucket = "sri-tfstate-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_versioning" "state" {
  bucket = aws_s3_bucket.state.id
  versioning_configuration {
    status = "Enabled"
  }
}

# Accepted risk (Trivy AWS-0132): the bucket is encrypted with S3-managed keys
# (SSE-S3). A customer-managed KMS key would add about 1 USD per month and key
# policies to maintain, for no practical gain in a course project.
#trivy:ignore:AWS-0132
resource "aws_s3_bucket_server_side_encryption_configuration" "state" {
  bucket = aws_s3_bucket.state.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "state" {
  bucket                  = aws_s3_bucket.state.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

output "state_bucket" {
  value = aws_s3_bucket.state.bucket
}

# Sales history and trained models for the nightly forecast. It lives here, not
# in an environment, so it survives `terraform destroy` of the dev stack: the
# model can only learn from yesterday if yesterday is still there.
resource "aws_s3_bucket" "history" {
  bucket = "sri-history-${data.aws_caller_identity.current.account_id}"
}

resource "aws_s3_bucket_versioning" "history" {
  bucket = aws_s3_bucket.history.id
  versioning_configuration {
    status = "Enabled"
  }
}

# Accepted risk (Trivy AWS-0132): encrypted with S3-managed keys (SSE-S3). The
# bucket holds simulated and public-dataset sales figures only.
#trivy:ignore:AWS-0132
resource "aws_s3_bucket_server_side_encryption_configuration" "history" {
  bucket = aws_s3_bucket.history.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "history" {
  bucket                  = aws_s3_bucket.history.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

output "history_bucket" {
  value = aws_s3_bucket.history.bucket
}
