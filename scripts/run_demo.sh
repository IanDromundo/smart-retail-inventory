#!/usr/bin/env bash
# Send a burst of purchases of one product to one store.
#
#   scripts/run_demo.sh                    # 150 x olive oil (P005) in store S01, from the EC2 simulator
#   scripts/run_demo.sh S02 P001 80        # store, product, number of purchases
#   MODE=local scripts/run_demo.sh         # same burst from this computer instead of EC2
#
# Needs AWS_PROFILE set and a deployed stack (terraform apply in infra/envs/dev).
set -euo pipefail

STORE="${1:-S01}"
PRODUCT="${2:-P005}"
COUNT="${3:-150}"
cd "$(dirname "$0")/.."
tf() { terraform -chdir=infra/envs/dev output -raw "$1"; }

REGION="$(tf region)"
BURST="burst --store $STORE --product $PRODUCT --count $COUNT --concurrency 4"

if [ "${MODE:-ec2}" = "local" ]; then
  SALES_API_KEY="$(tf sales_api_key)" python3 simulator/simulate.py $BURST --api "$(tf api_url)"
  exit 0
fi

INSTANCE="$(tf simulator_instance_id)"
if [ -z "$INSTANCE" ]; then
  echo "No EC2 simulator in this stack (enable_simulator = false). Use: MODE=local $0" >&2
  exit 1
fi

echo "Starting on EC2 instance $INSTANCE: simulate $BURST"
COMMAND="$(aws ssm send-command --region "$REGION" --instance-ids "$INSTANCE" \
  --document-name AWS-RunShellScript --comment "Smart Retail demo burst" \
  --parameters "commands=[\"simulate $BURST\"]" --query Command.CommandId --output text)"
aws ssm wait command-executed --region "$REGION" --command-id "$COMMAND" --instance-id "$INSTANCE" || true
aws ssm get-command-invocation --region "$REGION" --command-id "$COMMAND" --instance-id "$INSTANCE" \
  --query '[Status, StandardOutputContent, StandardErrorContent]' --output text
