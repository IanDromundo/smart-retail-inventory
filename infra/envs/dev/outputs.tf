output "api_url" {
  value       = aws_apigatewayv2_api.main.api_endpoint
  description = "Base URL for the simulator and the dashboard"
}

output "inventory_table" {
  value = aws_dynamodb_table.inventory.name
}

output "dashboard_url" {
  value = "https://${var.region}.console.aws.amazon.com/cloudwatch/home?region=${var.region}#dashboards:name=${aws_cloudwatch_dashboard.main.dashboard_name}"
}

output "dead_letter_queues" {
  value = { for name, q in local.queues : name => q.dlq_name }
}

output "lake_bucket" {
  value = aws_s3_bucket.lake.bucket
}

output "sagemaker_role_arn" {
  value = aws_iam_role.sagemaker.arn
}

output "athena_workgroup" {
  value = aws_athena_workgroup.main.name
}

output "glue_database" {
  value = aws_glue_catalog_database.lake.name
}
