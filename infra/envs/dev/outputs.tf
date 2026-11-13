output "api_url" {
  value       = aws_apigatewayv2_api.main.api_endpoint
  description = "Base URL of the API. Open it in a browser for the dashboard."
}

output "region" {
  value = var.region
}

output "demo_logins" {
  value       = { for user, _ in local.demo_users : user => random_password.demo_user[user].result }
  sensitive   = true
  description = "Dashboard users and passwords: terraform output -json demo_logins"
}

output "sales_api_key" {
  value       = random_password.sales_api_key.result
  sensitive   = true
  description = "Key the simulator sends when posting sales: terraform output -raw sales_api_key"
}

output "user_pool_id" {
  value = aws_cognito_user_pool.main.id
}

output "user_pool_client_id" {
  value = aws_cognito_user_pool_client.dashboard.id
}

output "simulator_instance_id" {
  value       = var.enable_simulator ? aws_instance.simulator[0].id : ""
  description = "EC2 simulator instance (empty when enable_simulator is false)"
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

output "history_bucket" {
  value       = local.history_bucket
  description = "Sales history and models for the nightly forecast (created by infra/bootstrap)"
}

output "forecast_workflow_arn" {
  value       = aws_sfn_state_machine.forecast.arn
  description = "Nightly forecast workflow. Start it by hand with scripts/run_forecast.sh"
}
