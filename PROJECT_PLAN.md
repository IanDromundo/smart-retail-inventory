# Cloud Solutions Project Plan: Smart Retail Inventory & Demand Platform

Team: Julian, Justin, Ian, Luuk. Based on `Smart_Retail_Inventory.pdf` and René's feedback.

> **Correction to the first version of this plan.** It assumed a financial stock-market predictor. The proposal is a retail inventory platform, so René's "stock prediction might be a SageMaker service" means **forecasting product stock and demand**. This version replaces the earlier one entirely.

> **Still to confirm**
> - Dates in the brief say 2025. Shifted a year: **MVP about 20 Nov 2026**, **presentations 27 Nov to 1 Dec 2026**.

---

## 1. Review of the proposal

**What is already good**
- A real event-driven design: API Gateway, Lambda, SNS fan-out to SQS, independent consumers, dead-letter queues. This is a pattern used in production and it demos well.
- A clear demo story with two user roles.
- Fully serverless apart from the simulator, so it is cheap.

**Why René calls it simplistic**
- As drawn, it is about six Lambdas doing CRUD and a threshold check. Most of it is wiring.
- "Detects unusual demand" and "recommended restocking" are in the description, but nothing in the architecture produces them. A fixed threshold is not detection or recommendation.
- No analytics or ML layer, no IaC, no CI/CD, and observability is one line.

**Weak points to fix or be ready to defend**
| Point | Issue | Fix |
|---|---|---|
| Duplicate messages | SQS standard delivers at least once; a retried message would decrement stock twice | Idempotency: conditional write keyed on `transaction_id` |
| Overselling | Two concurrent sales can push stock below zero | DynamoDB conditional update (`stock >= qty`), rejected sales go to a "backorder" path |
| Ordering | Sales and restocks for one product can arrive out of order | Use atomic `ADD` updates so order does not matter, or SQS FIFO with product as group ID; explain the choice |
| Alert storm | 100 purchases under the threshold send 100 emails | Keep alert state per product; alert only on the transition to "low" |
| Sales history in DynamoDB | Fine for lookups, poor for analytics and ML training | Also land events in S3 (data lake) |
| EC2 for the simulator | Hard to justify versus a Lambda or Fargate task | Either justify it (long-running load generator, CloudWatch Agent demo) or run it as a scheduled Fargate task |
| "Protected dashboard" | No mechanism named | Cognito user pool with `manager` and `warehouse` groups, API Gateway authorizer |
| Poison messages | One bad record fails a whole batch | Partial batch responses, DLQ, redrive |

Handling these well is itself the "clear understanding of the challenges" the brief asks for. Each one is a paragraph in the report.

---

## 2. How to move from "notable" to "excellent"

Keep your architecture as the operational core and add three layers around it. Each maps to a lecture:

| Layer | Addition | Lecture |
|---|---|---|
| Analytics | Sales events also flow to an S3 data lake (raw, processed, curated), Glue Catalog, Parquet, Athena | 10, 11 |
| ML | SageMaker demand forecast per store and product; restock quantity and anomaly detection derived from it | 12, 17 |
| Operations | Terraform for everything, GitHub Actions pipeline, full observability, failure demo | 14, 15, 16 |
| GenAI (optional) | Bedrock assistant for managers, with Guardrails | 18 |

The feature that ties it together: **forecast-driven restocking**. Today the alert says "stock is below 20". With the forecast it says "at the predicted demand, store 3 runs out of product X in 2 days; order 140 units". That is what the proposal text promises, and it is exactly René's suggestion.

---

## 3. Day-1 checks

You are on a **normal AWS account**, so there are no lab restrictions, but the money is real and the security is yours to set up.

- **Account hygiene**: MFA on the root user and never use it again. One IAM user or IAM Identity Center login per teammate, each with MFA. No shared access keys.
- **Budget**: create an AWS Budget (for example 20 USD) with email alerts at 50%, 80% and 100% to all four of you. Agree who pays and how you split it.
- **Quotas, request on day 1** (approval can take a day or more on new accounts):
  - SageMaker training instance quota for the type you plan to use (for example `ml.m5.large` or `ml.c5.xlarge`), and batch transform quota for the same type.
  - Bedrock: confirm the model you want is enabled in your region.
- **Region**: pick one and use it everywhere. `eu-west-1` or `us-east-1` have the widest service coverage.
- **Least-privilege IAM**: one role per Lambda, each allowed only its own queue, table and topic. Define them in Terraform. This is now a graded strength, not a limitation.
- **GitHub Actions via OIDC**: create an IAM OIDC identity provider for GitHub and a deploy role restricted to your repo and branch. No long-lived AWS keys stored in GitHub secrets. Use a read-only role for `plan` on PRs and a write role for `apply` on `main`.
- **Tagging**: apply `Project` and `Environment` tags through the Terraform provider's `default_tags`, then activate them as cost allocation tags so Cost Explorer can show spend per environment.
- **Cost traps to avoid**: always-on SageMaker endpoints, SageMaker Studio or notebook instances left running, NAT Gateways, OpenSearch, QuickSight after its trial, and anything bigger than a `t3.micro` for the simulator. Run `terraform destroy` on `dev` when nobody is working.
- **Expected spend** if you follow this: a few dollars for the whole project. Lambda, SQS, SNS, DynamoDB on-demand and API Gateway stay near zero at demo volumes. The main costs are SageMaker training minutes, Glue job runs, the canary, and the EC2 simulator hours.

---

## 4. Target architecture

```mermaid
flowchart TB
  SIM[EC2 simulator] --> APIGW[API Gateway]
  UI[Dashboard: S3 + CloudFront + Cognito] --> APIGW
  APIGW --> VAL[Lambda: validate sale]
  VAL --> SNS[SNS topic: sales-events]
  SNS --> Q1[SQS inventory] --> L1[Lambda: update stock]
  SNS --> Q2[SQS shortage] --> L2[Lambda: shortage + anomaly check]
  SNS --> Q3[SQS history] --> L3[Lambda: sales history]
  SNS --> FH[Firehose] --> S3RAW[S3 raw zone]
  Q1 -.-> DLQ[Dead-letter queues]
  Q2 -.-> DLQ
  Q3 -.-> DLQ
  L1 --> DDB[(DynamoDB)]
  L3 --> DDB
  L2 --> ALERT[SNS alerts: email]
  L2 --> DDB
  S3RAW --> GLUE[Glue job: daily demand features] --> S3CUR[S3 curated Parquet]
  S3CUR --> SM[SageMaker: train + batch forecast]
  SM --> DDB
  S3CUR --- ATH[Athena]
  DDB --> APIR[Lambda: read API] --> APIGW
  CW[CloudWatch + X-Ray] --- APIGW
```

The Firehose subscription is the fourth consumer on the same SNS topic. Adding it without touching the other three is a live proof of why you chose fan-out.

---

## 5. Components

### 5.1 Simulator
- Python script generating purchases for about 5 stores and 30 products with realistic patterns: weekday/weekend seasonality, product popularity, promotions, random noise, and an optional "spike" mode for the demo.
- Two modes: **backfill** (writes 1 to 2 years of history straight to S3 so the model has data) and **live** (posts to the API).
- Better realism: base the patterns on a public retail dataset (for example the Kaggle "Store Item Demand Forecasting" data) and replay it. A model trained on purely synthetic data only learns your own generator; say so in the limitations.
- EC2 deployed by Terraform with user data, accessed through SSM (no SSH key, no open port 22), CloudWatch Agent shipping its logs and memory/disk metrics.

### 5.2 Ingestion API
- API Gateway `POST /sales` with request validation (JSON schema), throttling and an API key for the simulator.
- Validation Lambda: checks store and product exist, quantity is positive, adds a `transaction_id` and timestamp, publishes to SNS with message attributes (`store_id`, `category`).
- Booster: SNS **filter policies** so a queue only receives what it needs.

### 5.3 Consumers
- **Inventory**: atomic conditional update in DynamoDB; idempotent on `transaction_id`; rejected sales recorded as backorders.
- **Shortage and anomaly**: compares stock against a reorder point. MVP uses a fixed threshold. With the forecast it uses `days of cover = stock / forecast daily demand`. Flags unusual demand when sales in the current window exceed the forecast's upper quantile. Creates a restock task and sends one alert per transition.
- **History**: writes the transaction record.
- All three: partial batch responses, DLQ after 3 attempts, structured JSON logs.

### 5.4 Data model (DynamoDB)
One table, single-table design, or three small tables if that is easier to explain:
- `INVENTORY`: PK `STORE#id`, SK `PRODUCT#id`; stock, reorder point, alert state.
- `SALES`: PK `STORE#id#PRODUCT#id`, SK timestamp; TTL to expire old items (history lives in S3).
- `FORECAST`: per store and product per day; P10, P50, P90.
- `TASKS`: restock tasks; GSI on status for the warehouse view.
- Booster: DynamoDB Streams on inventory to push changes to the dashboard.

### 5.5 Data lake and analytics
- Firehose writes raw events to `s3://.../raw/sales/dt=.../`, buffered, with Parquet conversion as a booster.
- Glue crawler and Data Catalog; Glue job aggregates to daily demand per store and product and adds features (day of week, promotion flag, lags, rolling means).
- Athena for analyst queries: top sellers, stockout frequency, lost sales from backorders.
- Evidence for the report: the same query on JSON and on Parquet, with bytes scanned.
- Optional: QuickSight dashboard for the business view. Fallback: charts in your own dashboard from Athena results.

### 5.6 Demand forecasting on SageMaker
- **Model**: built-in **DeepAR**. It trains one model across all store-product series and outputs quantiles, which map directly to inventory decisions. Simpler alternative: built-in XGBoost on the feature table.
- **Evaluation**: time-ordered split; compare with a naive baseline ("same as the same weekday last week") using MAE or weighted quantile loss. Unlike market prices, retail demand has real seasonality, so the model should beat the baseline, and you can show by how much.
- **Decision logic** (plain code, easy to explain):
  - Reorder point = forecast demand over the lead time + safety stock (P90 minus P50).
  - Recommended quantity = forecast demand over the review period minus current stock.
- **Serving**: nightly batch transform writes forecasts to DynamoDB. A serverless endpoint is optional for on-demand "what if" calls. No always-on endpoint.
- **Boosters**: hyperparameter tuning job; Model Registry with approval; SageMaker Pipeline (process, train, evaluate, register if better); forecast accuracy tracked daily as a CloudWatch metric with an alarm that triggers retraining.

### 5.7 Dashboard and roles
- Static web app on S3 + CloudFront; Cognito login with two groups.
- **Manager**: stock per store, active alerts, forecast chart with band, recommended restock quantities, approve a restock.
- **Warehouse employee**: task list, mark as shipped/received, which posts a restock event and raises stock.
- API Gateway Cognito authorizer; the Lambda checks the group claim, so a warehouse user cannot call manager routes. Show a 403 in the demo.
- Booster: **Step Functions** restock workflow using a task token: recommendation created, waits for manager approval, creates warehouse task, waits for completion, updates stock, closes the alert. It gives a visual execution graph for the demo.

### 5.8 GenAI (optional booster)
- Manager assistant on Bedrock: "Which products in store 3 will run out this week?" The Lambda retrieves forecasts and stock from DynamoDB and puts them in the prompt (RAG over your own data). Stretch: a Bedrock Agent with an action group calling your API.
- Guardrails: block off-topic requests and prompt attacks; show one blocked prompt.

### 5.9 Observability
- **CloudWatch dashboard**, three rows:
  - API (golden signals): request rate, p95 latency, 4xx/5xx, throttles.
  - Messaging: queue depth, **age of oldest message**, DLQ message count, Lambda errors and duration, concurrent executions.
  - Business: sales per minute per store, stockouts, open alerts, forecast error.
- **Alarms to SNS**: any message in a DLQ, queue age above a limit, 5xx rate, forecast error drift, simulator EC2 status.
- **X-Ray** on API Gateway and all Lambdas: one trace from API through SNS and SQS to DynamoDB, plus the service map.
- **Logs Insights** saved queries and a metric filter on `ERROR`.
- **Synthetics canary** on a health route (fallback: scheduled Lambda).
- **Load test** with k6 or the simulator's burst mode: show queue depth rise and drain while the API stays fast. That is the visual argument for decoupling.
- **Failure demo**: deploy a broken inventory Lambda, messages land in the DLQ, alarm fires, fix, redrive, stock becomes correct with no lost sales.

### 5.10 IaC and GitOps
- All resources in **Terraform**; remote state in S3 with native locking (Lab 5.2).
- Modules: `network_sim`, `api`, `messaging`, `consumers`, `data_store`, `data_lake`, `ml`, `frontend`, `observability`. A reusable `queue_consumer` module (SQS + DLQ + Lambda + alarms) instantiated three times with `for_each` is a good example of module design.
- Environments `dev` and `prod` from the same modules.
- **GitHub Actions**: on PR run `fmt -check`, `validate`, **Trivy**, `plan` as a PR comment, `pytest`; on merge apply (manual approval for prod) and deploy Lambda packages.
- Branch protection and required review.
- Rehearse a full `terraform destroy` and `apply`.

---

## 6. Example snippets

```python
# consumers/inventory/handler.py: idempotent, no overselling
table.meta.client.transact_write_items(TransactItems=[
  {"Put": {"TableName": T, "Item": {"pk": f"TX#{tx_id}", "sk": "TX"},
           "ConditionExpression": "attribute_not_exists(pk)"}},      # duplicate guard
  {"Update": {"TableName": T, "Key": {"pk": f"STORE#{s}", "sk": f"PRODUCT#{p}"},
              "UpdateExpression": "ADD stock :neg",
              "ConditionExpression": "stock >= :qty",                 # no negative stock
              "ExpressionAttributeValues": {":neg": -qty, ":qty": qty}}}])
```

```hcl
# infra/modules/queue_consumer/main.tf (core)
resource "aws_sqs_queue" "dlq"  { name = "${var.name}-dlq" }
resource "aws_sqs_queue" "main" {
  name           = var.name
  redrive_policy = jsonencode({ deadLetterTargetArn = aws_sqs_queue.dlq.arn, maxReceiveCount = 3 })
}
resource "aws_sns_topic_subscription" "sub" {
  topic_arn = var.topic_arn
  protocol  = "sqs"
  endpoint  = aws_sqs_queue.main.arn
  filter_policy = var.filter_policy
}
resource "aws_lambda_event_source_mapping" "esm" {
  event_source_arn        = aws_sqs_queue.main.arn
  function_name           = var.lambda_arn
  function_response_types = ["ReportBatchItemFailures"]
}
resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "${var.name}-dlq-not-empty"
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dlq.name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  alarm_actions       = [var.alerts_topic_arn]
}
```

```python
# restock recommendation from the forecast
lead_demand   = sum(p50[:lead_time_days])
safety_stock  = sum(p90[:lead_time_days]) - lead_demand
reorder_point = lead_demand + safety_stock
if stock <= reorder_point:
    order_qty = max(0, sum(p50[:review_days]) + safety_stock - stock)
```

---

## 7. Step-by-step implementation

Days assume MVP on 20 Nov.

**Phase 0: Foundations (day 1)**
1. Day-1 account setup: MFA, per-person logins, budget alerts, quota requests, GitHub OIDC role.
2. GitHub repo, branch protection, folder layout (`infra/`, `services/`, `simulator/`, `ml/`, `frontend/`, `.github/workflows/`).
3. Terraform state bucket and `dev` skeleton.
4. PR workflow: fmt, validate, Trivy, plan.
5. Agree the event schema (`transaction_id`, `store_id`, `product_id`, `qty`, `price`, `timestamp`, `type`). Everything depends on it.

**Phase 1: The proposal, built properly (days 2 to 4)**
6. DynamoDB tables and seed script for stores, products, starting stock.
7. `POST /sales`, validation Lambda, SNS topic.
8. `queue_consumer` module; three queues, DLQs and Lambdas with idempotency and conditional updates.
9. Shortage Lambda with fixed threshold and alert de-duplication; SNS email.
10. Read API and a minimal dashboard: stock table, alerts, task list, "mark restocked".
11. Simulator live mode on EC2; run the 100-purchase scenario end to end.

That is the MVP in your proposal. The rest raises the grade.

**Phase 2: Data and forecasting (days 5 to 6)**
12. Firehose subscription to S3; simulator backfill of history; Glue crawler; Athena queries.
13. Glue job building the daily demand table.
14. DeepAR (or XGBoost) training job; baseline comparison; batch transform to the `FORECAST` table.
15. Switch the shortage Lambda to forecast-based reorder points; add anomaly flag; show forecast and recommended quantity on the dashboard.

**Phase 3: Operations (day 7)**
16. CloudWatch dashboard, alarms, X-Ray, Logs Insights queries, canary.
17. Load test and DLQ failure drill; capture screenshots for the report.
18. Cognito roles on the dashboard and API.

**Phase 4: Boosters, in priority order (day 8)**
19. Step Functions restock approval workflow.
20. Forecast-error metric and retraining trigger; Model Registry.
21. `prod` environment and apply-on-merge.
22. Bedrock manager assistant with Guardrails.
23. SNS filter policies, DynamoDB Streams live updates, QuickSight.

Freeze features two days before the MVP date.

**Phase 5: Delivery (day 9 to presentation)**
24. Full destroy and apply rehearsal.
25. Backup demo video.
26. Cost: measured spend plus a projection (for example 500 stores, 1M sales per day) using the pricing calculator.
27. Report and slides; everyone rehearses the whole talk.

### Ownership

| Person | Stream | Backs up |
|---|---|---|
| A | Event core: API, SNS/SQS, consumers, DynamoDB design | Platform |
| B | Data and ML: simulator, lake, Glue, SageMaker, restock logic | Event core |
| C | Platform: Terraform modules, backend, GitHub Actions, Step Functions | Observability |
| D | Frontend and ops: dashboard, Cognito, CloudWatch, X-Ray, load and failure tests, Bedrock | Data and ML |

The presenter is chosen at random on the day. At the end of each phase the owner walks the others through their part, and each stream keeps a short "why X and not Y" note.

---

## 8. Demo script (about 6 of 15 minutes)

1. Manager logs in: stock levels, forecast chart, no alerts.
2. Simulator fires 100 purchases at one store. Stock drops live; CloudWatch shows queue depth rise and drain; open one X-Ray trace.
3. Anomaly flag and shortage alert appear; the email arrives once, not 100 times.
4. Manager sees "runs out in N days, order Q units" and approves; Step Functions graph advances.
5. Warehouse user logs in, sees the task, marks it received; stock goes up. Show the warehouse user getting a 403 on a manager route.
6. Failure drill: broken consumer, DLQ alarm, redrive, no lost sales.
7. Athena query on the lake and the model-versus-baseline chart.
8. A PR with a Terraform change showing Trivy and the plan comment.

---

## 9. Report outline (10 to 20 pages)

1. Problem and users (manager, warehouse employee).
2. Architecture and event flow.
3. Design decisions with alternatives: SNS+SQS vs Kinesis vs EventBridge; standard vs FIFO queues; DynamoDB vs RDS; Lambda vs containers; batch forecast vs real-time endpoint; DeepAR vs XGBoost; Terraform vs CloudFormation; CloudWatch vs Grafana stack.
4. Reliability: idempotency, conditional writes, DLQs, alert de-duplication, with the failure drill as evidence.
5. Data lake and forecasting: pipeline, metrics against baseline, restock formula.
6. Observability: what is measured and why.
7. IaC and GitOps workflow with a real PR, including OIDC deploy roles.
8. Security and cost: least-privilege roles per function, encryption, Cognito, measured spend by tag.
9. Challenges and solutions (keep a log from day 1).
10. Limitations: simulated data, single account and region, no supplier integration, forecast ignores external factors such as weather or holidays.

---

## 10. Risks

| Risk | Mitigation |
|---|---|
| SageMaker quota not approved in time | Request on day 1; XGBoost on a smaller instance or a moving-average Lambda as fallback |
| Forecast has nothing to learn from | Simulator with explicit seasonality, or replay a public dataset; backfill early |
| SageMaker work slips | Phase 1 already satisfies the proposal; a moving-average forecast in a Lambda is the emergency fallback |
| Unexpected bill | Budget alerts to all four, batch inference only, destroy `dev` when idle, weekly Cost Explorer check |
| Scope creep | Fixed booster order and a feature freeze |
| Random presenter weak on one layer | Phase walkthroughs and decision notes |
