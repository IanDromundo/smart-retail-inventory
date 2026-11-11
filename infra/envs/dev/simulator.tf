# Sales simulator on EC2, as in the proposal.
#
# One small instance in its own VPC. Nothing can connect to it from outside
# (no inbound rules, no SSH key); we run commands on it with Systems Manager:
#
#   scripts/run_demo.sh            # a burst of purchases
#
# Switch it off with -var enable_simulator=false; the laptop simulator
# (simulator/simulate.py) works either way.

locals {
  simulator_count = var.enable_simulator ? 1 : 0
}

# --- network ----------------------------------------------------------------

resource "aws_vpc" "simulator" {
  count                = local.simulator_count
  cidr_block           = "10.20.0.0/24"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = "${local.prefix}-simulator" }
}

resource "aws_internet_gateway" "simulator" {
  count  = local.simulator_count
  vpc_id = aws_vpc.simulator[0].id
  tags   = { Name = "${local.prefix}-simulator" }
}

resource "aws_subnet" "simulator" {
  count      = local.simulator_count
  vpc_id     = aws_vpc.simulator[0].id
  cidr_block = "10.20.0.0/26"
  tags       = { Name = "${local.prefix}-simulator-public" }
}

resource "aws_route_table" "simulator" {
  count  = local.simulator_count
  vpc_id = aws_vpc.simulator[0].id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.simulator[0].id
  }
  tags = { Name = "${local.prefix}-simulator-public" }
}

resource "aws_route_table_association" "simulator" {
  count          = local.simulator_count
  subnet_id      = aws_subnet.simulator[0].id
  route_table_id = aws_route_table.simulator[0].id
}

resource "aws_security_group" "simulator" {
  count       = local.simulator_count
  name        = "${local.prefix}-simulator"
  description = "Simulator: no inbound traffic, HTTPS out only"
  vpc_id      = aws_vpc.simulator[0].id
  tags        = { Name = "${local.prefix}-simulator" }
}

# Accepted risk (Trivy AWS-0104): the instance must reach the sales API, S3 and
# Systems Manager, which are public AWS endpoints without fixed addresses.
# Outbound traffic is limited to HTTPS, and nothing can connect inwards.
#trivy:ignore:AWS-0104
resource "aws_vpc_security_group_egress_rule" "simulator_https" {
  count             = local.simulator_count
  security_group_id = aws_security_group.simulator[0].id
  description       = "HTTPS to the sales API, S3 and Systems Manager"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  cidr_ipv4         = "0.0.0.0/0"
}

# --- permissions ------------------------------------------------------------

data "aws_iam_policy_document" "simulator_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

data "aws_iam_policy_document" "simulator" {
  statement {
    sid       = "DownloadSimulatorCode"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.lake.arn}/simulator/*"]
  }
  statement {
    sid       = "ReadSalesApiKey"
    actions   = ["ssm:GetParameter"]
    resources = [aws_ssm_parameter.sales_api_key.arn]
  }
}

resource "aws_iam_role" "simulator" {
  count              = local.simulator_count
  name               = "${local.prefix}-simulator-role"
  assume_role_policy = data.aws_iam_policy_document.simulator_assume.json
}

# Lets Systems Manager run commands on the instance (no SSH needed).
resource "aws_iam_role_policy_attachment" "simulator_ssm" {
  count      = local.simulator_count
  role       = aws_iam_role.simulator[0].name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

resource "aws_iam_role_policy" "simulator" {
  count  = local.simulator_count
  name   = "simulator"
  role   = aws_iam_role.simulator[0].id
  policy = data.aws_iam_policy_document.simulator.json
}

resource "aws_iam_instance_profile" "simulator" {
  count = local.simulator_count
  name  = "${local.prefix}-simulator"
  role  = aws_iam_role.simulator[0].name
}

# --- code and instance ------------------------------------------------------

# The instance downloads the simulator from the lake bucket when it starts.
resource "aws_s3_object" "simulator_code" {
  for_each = var.enable_simulator ? {
    "simulator/simulate.py"  = "${path.module}/../../../simulator/simulate.py"
    "simulator/catalog.json" = "${path.module}/../../../data/catalog.json"
  } : {}
  bucket      = aws_s3_bucket.lake.id
  key         = each.key
  source      = each.value
  source_hash = filemd5(each.value)
}

data "aws_ssm_parameter" "amazon_linux" {
  count = local.simulator_count
  name  = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64"
}

resource "aws_instance" "simulator" {
  count                       = local.simulator_count
  ami                         = data.aws_ssm_parameter.amazon_linux[0].value
  instance_type               = var.simulator_instance_type
  subnet_id                   = aws_subnet.simulator[0].id
  vpc_security_group_ids      = [aws_security_group.simulator[0].id]
  iam_instance_profile        = aws_iam_instance_profile.simulator[0].name
  associate_public_ip_address = true # needed to reach AWS without a NAT gateway
  user_data_replace_on_change = true

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required" # IMDSv2 only
  }

  root_block_device {
    encrypted = true
  }

  # Installs the `simulate` command. It already knows the API address, and
  # reads the sales API key from Parameter Store each time it runs.
  user_data = <<-EOT
    #!/bin/bash
    set -euxo pipefail
    install -d /opt/simulator/simulator /opt/simulator/data
    aws s3 cp s3://${aws_s3_bucket.lake.id}/simulator/simulate.py /opt/simulator/simulator/simulate.py --region ${var.region}
    aws s3 cp s3://${aws_s3_bucket.lake.id}/simulator/catalog.json /opt/simulator/data/catalog.json --region ${var.region}
    cat > /usr/local/bin/simulate <<'SCRIPT'
    #!/bin/bash
    # Usage: simulate burst --store S01 --product P005 --count 150
    #        simulate live --rate 2 --duration 120
    set -euo pipefail
    mode="$1"; shift
    SALES_API_KEY="$(aws ssm get-parameter --region ${var.region} --name ${aws_ssm_parameter.sales_api_key.name} --with-decryption --query Parameter.Value --output text)"
    export SALES_API_KEY
    exec python3 /opt/simulator/simulator/simulate.py "$mode" --api "${aws_apigatewayv2_api.main.api_endpoint}" "$@"
    SCRIPT
    chmod 755 /usr/local/bin/simulate
  EOT

  tags = { Name = "${local.prefix}-simulator" }

  depends_on = [
    aws_s3_object.simulator_code,
    aws_iam_role_policy.simulator,
    aws_iam_role_policy_attachment.simulator_ssm,
    aws_route_table_association.simulator,
  ]
}
