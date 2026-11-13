#!/usr/bin/env bash
# Run the nightly forecast now instead of waiting for 20:00.
#
#   scripts/run_forecast.sh
#
# Starts the same Step Functions workflow the schedule starts: collect today's
# sales, retrain the model in SageMaker, store tomorrow's forecast. Takes about
# five minutes, most of it SageMaker starting a machine.
# Needs AWS_PROFILE set and a deployed stack.
set -euo pipefail

cd "$(dirname "$0")/.."
tf() { terraform -chdir=infra/envs/dev output -raw "$1"; }

REGION="$(tf region)"
WORKFLOW="$(tf forecast_workflow_arn)"

EXECUTION="$(aws stepfunctions start-execution --region "$REGION" --state-machine-arn "$WORKFLOW" \
  --input '{"source":"manual"}' --query executionArn --output text)"
echo "Started: $EXECUTION"
echo "Watch it in the console: Step Functions -> State machines -> ${WORKFLOW##*:}"

while true; do
  STATUS="$(aws stepfunctions describe-execution --region "$REGION" --execution-arn "$EXECUTION" --query status --output text)"
  [ "$STATUS" != "RUNNING" ] && break
  printf '.'
  sleep 15
done
echo
echo "Finished: $STATUS"
aws stepfunctions describe-execution --region "$REGION" --execution-arn "$EXECUTION" \
  --query 'output' --output text | python3 -c '
import json, sys
text = sys.stdin.read().strip()
if text and text != "None":
    result = json.loads(text)
    print(json.dumps({"collected": result.get("collect", {}).get("value"), "loaded": result.get("load", {}).get("value")}, indent=2))
'
[ "$STATUS" = "SUCCEEDED" ]
