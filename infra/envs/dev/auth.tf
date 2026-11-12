# Sign-in for the dashboard: a Cognito user pool with two groups.
#
#   managers   approve or reject restock tasks (and may also complete them)
#   warehouse  mark approved tasks as delivered
#
# The dashboard sends username and password to Cognito and gets a signed token
# (valid 1 hour). API Gateway checks the token on every dashboard route
# (api.tf); the API function reads the group from it.

resource "aws_cognito_user_pool" "main" {
  name = "${local.prefix}-users"

  # Accounts are created here, by Terraform; nobody can sign themselves up.
  admin_create_user_config {
    allow_admin_create_user_only = true
  }

  password_policy {
    minimum_length    = 12
    require_lowercase = true
    require_uppercase = true
    require_numbers   = true
    require_symbols   = false
  }
}

resource "aws_cognito_user_pool_client" "dashboard" {
  name         = "${local.prefix}-dashboard"
  user_pool_id = aws_cognito_user_pool.main.id

  # A browser app cannot keep a secret, so the client has none.
  generate_secret               = false
  explicit_auth_flows           = ["ALLOW_USER_PASSWORD_AUTH", "ALLOW_REFRESH_TOKEN_AUTH"]
  prevent_user_existence_errors = "ENABLED"

  id_token_validity     = 60
  access_token_validity = 60
  token_validity_units {
    id_token      = "minutes"
    access_token  = "minutes"
    refresh_token = "days"
  }
}

resource "aws_cognito_user_group" "role" {
  for_each     = toset(["managers", "warehouse"])
  name         = each.value
  user_pool_id = aws_cognito_user_pool.main.id
}

# Demo accounts. Their passwords are random, kept in the (private, encrypted)
# Terraform state, and shown with:  terraform output -json demo_logins
locals {
  demo_users = {
    manager1   = "managers"
    warehouse1 = "warehouse"
  }
}

resource "random_password" "demo_user" {
  for_each    = local.demo_users
  length      = 16
  special     = false
  min_lower   = 2
  min_upper   = 2
  min_numeric = 2
}

resource "aws_cognito_user" "demo" {
  for_each     = local.demo_users
  user_pool_id = aws_cognito_user_pool.main.id
  username     = each.key
  password     = random_password.demo_user[each.key].result
}

resource "aws_cognito_user_in_group" "demo" {
  for_each     = local.demo_users
  user_pool_id = aws_cognito_user_pool.main.id
  group_name   = aws_cognito_user_group.role[each.value].name
  username     = aws_cognito_user.demo[each.key].username
}

# Key for the tills (the simulator) to post sales. Machines have no login, so
# they send this key in the x-api-key header; the ingest function checks it.
resource "random_password" "sales_api_key" {
  length  = 40
  special = false
}

resource "aws_ssm_parameter" "sales_api_key" {
  name        = "/${local.prefix}/sales-api-key"
  description = "Key the simulator sends in x-api-key when posting sales"
  type        = "SecureString"
  value       = random_password.sales_api_key.result
}
