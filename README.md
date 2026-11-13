# Smart Retail Inventory & Demand Platform

Event-driven inventory platform on AWS: simulated store sales update stock, shortages raise one alert and a restock task, and warehouse staff close the loop.

```
simulator / dashboard
        |
   API Gateway (HTTP)
        |
  ingest Lambda --> SNS "events" topic
                        |-- sale, restock ------> SQS -> inventory Lambda -> DynamoDB (stock)
                        |                                   '--> publishes stock_updated / sale_rejected
                        |-- stock_updated ------> SQS -> shortage Lambda  -> task + SNS alert email
                        '-- sale, sale_rejected -> SQS -> history Lambda   -> DynamoDB (sales)
                        '-- sale, rejected, restock -> Firehose -> S3 data lake -> Athena
  api Lambda <-- GET / (dashboard page), /inventory, /tasks, /sales, /forecast
                 POST /tasks/{id}/approve | reject | complete (complete publishes restock)
  Cognito user pool --> JWT authorizer on the dashboard routes; POST /sales needs the sales API key
  EC2 simulator (Systems Manager) --> POST /sales

  S3 data lake -> ml/forecast.py -> SageMaker DeepAR -> forecast table + reorder points in DynamoDB
```

Every queue has a dead-letter queue and two alarms. Every Lambda has its own IAM role.

## What is built

| Area | Status |
|---|---|
| Sales API, validation, SNS fan-out with filter policies | done |
| Inventory consumer: idempotent, no negative stock | done |
| Shortage consumer: one alert per shortage, restock task | done (fixed reorder point) |
| Sales history | done |
| Dashboard API and web page (manager / warehouse views) | done |
| Login with Cognito (managers / warehouse), JWT authorizer, role checks | done, tested on AWS (11 Nov) |
| Manager approval step: approve or reject, then warehouse delivers | done, tested on AWS (11 Nov) |
| Dashboard served by the API itself (HTTPS, nothing to configure) | done, tested on AWS (11 Nov) |
| Sales API key for the tills; simulator retries throttled requests | done, tested on AWS (11 Nov) |
| Simulator on EC2, started through Systems Manager | done, tested on AWS (11 Nov): 150 of 150 sales accepted |
| Unusual-demand alert without a forecast (half a shelf in a day) | done, unit-tested |
| Demo reset script | done, unit-tested |
| Nightly forecast job: EventBridge schedule (20:00) → Step Functions → SageMaker (linear + logistic regression) → forecast on the dashboard | done, tested on AWS (13 Nov): one full run in about 5 minutes |
| CloudWatch dashboard, DLQ and backlog alarms, X-Ray tracing | done |
| Terraform modules, remote state, CI checks | done |
| Data lake: Firehose to S3, Glue table, Athena workgroup and saved queries | done, not yet run on AWS; Firehose off by default (Paid plan only) |
| Demand forecast: DeepAR training + batch forecast, scored against a naive baseline | done, SageMaker calls not yet run on AWS |
| Forecast-driven reorder point, restock quantity and days of cover | done |
| Unusual-demand detection (daily sales vs forecast P90) | done |
| Deploy from CI (plan on PR, apply on release) | next |

## Layout

```
services/     one folder per Lambda (handler.py); forecast/ runs around the nightly SageMaker job
infra/
  bootstrap/  creates the Terraform state bucket (run once)
  modules/    lambda_function, queue_consumer
  envs/dev/   the dev environment
ml/           forecast.py: DeepAR forecast pipeline (run by hand)
              nightly_train.py: linear + logistic regression, run every evening inside SageMaker
              prepare_history.py: builds the base sales history from the Kaggle dataset
simulator/    sales generator and history backfill (standard library only)
scripts/      seed.py loads the catalog; reset_demo.py resets a demo; run_demo.sh sends a burst
data/         catalog.json: stores and products
frontend/     index.html dashboard (packaged into the api Lambda and served at GET /)
tests/        unit tests + full flow against an in-memory AWS
Report/       project report, flow report (how one run works, step by step), slides, architecture diagram,
              possible improvements, and their generators (Report/source)
proof/        demo test and screenshot plan
```

## Run the tests (no AWS account needed)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
```

```bash
.venv/bin/pytest -q
```

## Deploy

Prerequisites: Terraform >= 1.10, the AWS CLI, and credentials for the project account exported in your shell (`aws sts get-caller-identity` must show the right account).

1. Create the state bucket (once per account):

```bash
terraform -chdir=infra/bootstrap init && terraform -chdir=infra/bootstrap apply
```

2. Copy `infra/envs/dev/backend.hcl.example` to `backend.hcl` and put in the bucket name from step 1.

3. Deploy. Set `alert_email` to receive shortage alerts, then confirm the subscription email AWS sends you.

```bash
terraform -chdir=infra/envs/dev init -backend-config=backend.hcl
```

```bash
terraform -chdir=infra/envs/dev apply -var alert_email=you@example.com
```

Amazon Data Firehose (live streaming of events into the data lake) is only available on the Paid plan of the new AWS experience, so it is off by default. The lake bucket, Glue table and Athena still work with the backfill uploaded by `aws s3 sync` (see Forecast). After the project is upgraded, add `-var enable_firehose=true` to the apply command.

4. Load the catalog:

```bash
.venv/bin/python scripts/seed.py --table sri-dev-inventory
```

5. Open the `api_url` output in a browser: the dashboard is served there. Sign in as `manager1` or
   `warehouse1`; the passwords are generated on every deploy:

```bash
terraform -chdir=infra/envs/dev output -json demo_logins
```

The full demo procedure is in [DEMO.md](DEMO.md).

## Forecast

The model needs history. Generate a year of sales with weekly and seasonal patterns and upload it to the lake:

```bash
python3 simulator/simulate.py backfill --days 365 --out backfill
```

```bash
aws s3 sync backfill s3://$(terraform -chdir=infra/envs/dev output -raw lake_bucket)/
```

Run the forecast (about 10 to 15 minutes; one small training job and one batch transform job):

```bash
.venv/bin/python ml/forecast.py --bucket $(terraform -chdir=infra/envs/dev output -raw lake_bucket) --role-arn $(terraform -chdir=infra/envs/dev output -raw sagemaker_role_arn)
```

It prints the model's error next to the naive baseline ("same weekday last week"), writes 14 days of P10/P50/P90 per product to the forecast table, and sets each product's reorder point and target stock:

- reorder point = P90 demand over the 2-day lead time
- target stock = expected demand over lead time + 7-day review period, plus safety stock

The shortage Lambda reads those values, so alerts and restock quantities follow the forecast with no redeploy. If SageMaker quota is not available yet, add `--model naive --source s3` to run the same pipeline with the baseline as the forecast.

Re-running `seed.py` resets stock and the forecast-based levels; run the forecast again afterwards.

## Nightly forecast

Every day at 20:00 (Europe/Madrid) an EventBridge schedule starts a Step Functions workflow:

1. **Collect:** the `forecast` function saves today's sales per product to the history in S3, and measures how far yesterday's forecast was from what was sold.
2. **Train and predict:** a SageMaker job (`ml/nightly_train.py`, scikit-learn container) retrains two models on the whole history: a **linear regression** for the units each product will sell tomorrow, and a **logistic regression** for the probability that tomorrow is a high-demand day (more than 20% above the recent average).
3. **Load:** the function stores the predictions; the dashboard shows them as "Forecast / day", "Days of cover" and "High-demand risk".

If a step fails, an email goes out through the alerts topic. "Learning" means retraining: each evening the history contains one more day.

One-time setup, by one person, for the whole team:

```bash
terraform -chdir=infra/bootstrap apply
```

This adds the bucket `sri-history-<account id>`, which keeps the history and the models when the dev stack is destroyed. Then load the base history, built from the Kaggle "Store Sales" dataset (download it from Kaggle first; it is not in this repository):

```bash
.venv/bin/python ml/prepare_history.py --kaggle ../store-sales-time-series-forecasting --bucket sri-history-<account id>
```

Run the job now instead of waiting for 20:00 (about five minutes):

```bash
scripts/run_forecast.sh
```

On the real Kaggle history the linear model's average error is 3.9 units a day, against 4.7 for the naive baseline "same weekday last week".

Limits: the job only runs while the stack is deployed; sales after 20:00 are counted the next time the job runs for that day; days without any sales add nothing to the history; this project's SageMaker limits allow no CPU machines for training jobs, so the model is trained in a SageMaker processing job (`ml.t3.medium`).

## Demo

Steady background traffic:

```bash
SALES_API_KEY="$(terraform -chdir=infra/envs/dev output -raw sales_api_key)" python3 simulator/simulate.py live --api "$(terraform -chdir=infra/envs/dev output -raw api_url)" --rate 2 --duration 120
```

The proposal's scenario, 100 purchases in one store:

```bash
scripts/run_demo.sh S01 P005 150
```

Stock falls on the dashboard, a Low stock and an Unusual demand email arrive, the manager approves the recommended restock, and the warehouse user's "Mark delivered" raises the stock again. `scripts/run_demo.sh` runs the burst on the EC2 simulator (`MODE=local` runs it from your laptop). Reset with `.venv/bin/python scripts/reset_demo.py`.

## Tear down

```bash
terraform -chdir=infra/envs/dev destroy
```

## Known limits

- Login, roles, the approval and reject steps, the sales key and the EC2 burst were tested on the real account: through the API on 11 Nov, and by hand through the dashboard on 12 Nov (sign-in as both users, both alert emails received). The test plan is in `proof/README.md`.
- Demo passwords and the sales API key are generated by Terraform and stored in its state (private, encrypted bucket). A production system would use Secrets Manager and real user accounts.
- The sales API key is one shared key for all tills.
- The forecast is trained on simulated history, so it learns the simulator's own patterns. Real sales data would be harder.
- The forecast runs when someone starts the script; it is not scheduled yet.
- The DeepAR path and the Firehose/Athena resources are validated but have not run against a real account.
- If the alert email fails to send after the task is created, the task still exists but the email is not retried.
