# Demo test and screenshot plan (version 2)

What we test, what should happen, and which screenshot proves it.
Screenshots are numbered from 01 in the order we take them; the numbers match Appendix B of the report.

**Screenshot rules**
- Only the AWS console, GitHub, the dashboard and email. No screenshots of the Claude app or its terminal.
- Version 2 screenshots go in `Project/SC_V2/`, named exactly as below. The numbering starts again at 01: the screenshots in `Project/SC_V1/` are from version 1 (before login) and are not reused.
- Never show a password or the sales key. Account ID and email addresses are fine.

## Before the test

| # | Step | Who | Expected |
|---|---|---|---|
| a | Sign in to AWS again: `aws login --profile IANcli` (the session from 11 Nov has expired) | You | Browser opens, "Updated profile IANcli" |
| b | Deploy: `terraform -chdir=infra/envs/dev apply` | Claude, after your go-ahead | `Apply complete! Resources: 121 added` (120 + the email subscription), about 2 minutes |
| c | Load the stock: `.venv/bin/python scripts/reset_demo.py` | Claude | `60 stock items restored` |
| d | Confirm the new "Subscription Confirmation" email | Inbox owner | "Subscription confirmed!" |
| e | Print the address and the two passwords | You, in your own Terminal | An `https://…execute-api…` address; `manager1` and `warehouse1` passwords |

## Test 1 — Sign-in and roles

| # | Do this | Expected | Screenshot |
|---|---|---|---|
| 1.1 | Open the address in a browser | Sign-in form, nothing else | `01_dashboard_sign_in.png` |
| 1.2 | Sign in with a wrong password | "Incorrect username or password." | |
| 1.3 | Sign in as `manager1` | Stock table with 60 rows, "manager1 (manager)" at the top, nothing waiting | `02_manager_view_initial.png` |
| 1.4 | In a private window, sign in as `warehouse1` | Only "Restock tasks to deliver"; no stock table, no Approve button | |
| 1.5 | In a new tab, open the address followed by `/inventory` | `{"message":"Unauthorized"}` | `03_api_401_without_login.png` |

## Test 2 — The demo scenario

| # | Do this | Expected | Screenshot |
|---|---|---|---|
| 2.1 | Run `scripts/run_demo.sh` | `Success  sent 150 sales …  {202: 150}` | |
| 2.2 | AWS console → Systems Manager → Run Command → Command history | The burst command, status Success | `04_ssm_run_command.png` |
| 2.3 | Manager dashboard | Olive oil S01 falls from 168 to 18 (may take a minute), row turns red, "unusual demand" flag, one task under "Waiting for manager approval" recommending about 127 units | `05_dashboard_stock_drop_pending_task.png` |
| 2.4 | Inbox | One "Low stock: Olive oil 1L at S01" email | `06_email_low_stock.png` |
| 2.5 | Inbox | One "Unusual demand: Olive oil 1L at S01" email | `07_email_unusual_demand.png` |
| 2.6 | Manager: change the quantity to 120, click **Approve** | Task moves to "Approved, waiting for delivery", approved by manager1; stock still 18 | `08_manager_approves.png` |
| 2.7 | Warehouse window | The approved task with **Mark delivered** | `09_warehouse_view_task.png` |
| 2.8 | Warehouse: click **Mark delivered** | Task disappears | |
| 2.9 | Manager dashboard | Olive oil S01 at 138, state OK, nothing waiting | `10_restock_done.png` |

## Test 3 — Reject and snooze

| # | Do this | Expected | Screenshot |
|---|---|---|---|
| 3.1 | Run `scripts/run_demo.sh S02 P011 75` | Laundry detergent S02 falls from 90 to 15, a task appears | |
| 3.2 | Manager: click **Reject** | Task disappears; the product shows "LOW · snoozed" | optional `11_rejected_snoozed.png` |
| 3.3 | Run `MODE=local scripts/run_demo.sh S02 P011 3` | Stock 12, still snoozed, **no** new task and no new email | |

## Test 4 — Resources in the AWS console

Region must say **Stockholm**. Take these any time while the system is up.

| # | Where | Expected | Screenshot |
|---|---|---|---|
| 4.1 | S3 → Buckets, then `sri-tfstate-…` → `dev/` | Two buckets; the file `terraform.tfstate` | `12_s3_buckets_and_state.png` |
| 4.2 | Lambda → Functions | 5 functions `sri-dev-…` | `13_lambda_functions.png` |
| 4.3 | SNS → Topics → `sri-dev-events` → Subscriptions | 3 SQS subscriptions | `14_sns_subscriptions_filters.png` |
| 4.4 | SQS → Queues | 6 queues (3 + 3 `-dlq`), all with 0 messages | `15_sqs_queues_dlqs.png` |
| 4.5 | DynamoDB → Tables | 6 tables `sri-dev-…` | `16_dynamodb_tables.png` |
| 4.6 | Cognito → User pools → `sri-dev-users` → Users, and Groups | `manager1`, `warehouse1`; groups `managers`, `warehouse` | `17_cognito_users_groups.png` |
| 4.7 | EC2 → Instances | `sri-dev-simulator`, running, t3.micro | `18_ec2_simulator_instance.png` |
| 4.8 | API Gateway → `sri-dev-api` → Routes | 10 routes; the dashboard routes show a JWT authorizer | `19_api_gateway_routes_authorizer.png` |

## Test 5 — Monitoring

| # | Where | Expected | Screenshot |
|---|---|---|---|
| 5.1 | CloudWatch → Dashboards → `sri-dev-overview`, range 1h | Spikes at the time of the burst | `20_cloudwatch_dashboard.png` |
| 5.2 | Same dashboard, queue charts | Queues fill and drain | `21_queue_depth_drain.png` |
| 5.3 | CloudWatch → Application Signals → Trace Map, range 1h | Connected map: API → functions → SNS/SQS → DynamoDB | `22_xray_trace_map.png` |
| 5.4 | CloudWatch → Alarms → All alarms | 7 alarms, all OK | `23_cloudwatch_alarms.png` |

## Test 6 — GitHub

| # | Where | Expected | Screenshot |
|---|---|---|---|
| 6.1 | Repository main page | Folder list, green check | `24_github_repo.png` |
| 6.2 | Pull request 1 → Checks | 2 checks passed | `25_pull_request_checks_green.png` |

## After the test

| # | Step | Expected |
|---|---|---|
| z1 | Reset if you want to rehearse again: `.venv/bin/python scripts/reset_demo.py` | Full stock, no tasks |
| z2 | Take it down: `terraform -chdir=infra/envs/dev destroy` | `Destroy complete!`, about 3 minutes |

## At the end of the session (not version-specific)

| # | Where | Expected | Screenshot |
|---|---|---|---|
| 7.1 | AWS Settings → project → Additional Info | Region eu-north-1 | `26_aws_project_region.png` |
| 7.2 | AWS Settings → Team | The four members | `27_aws_team_members.png` |

## Later (not part of this test)

`28_s3_lake_backfill.png`, `29_athena_query.png`, `30_sagemaker_training_job.png`,
`31_forecast_on_dashboard.png`, `32_cost_and_credits.png`

## Version 1 screenshots

Kept in `Project/SC_V1/` as a record of the first demo (11 Nov). One of them has no version 2
equivalent and is still cited in the report: `26_alarm_email_api_5xx.png`, the alarm email that
fired when 25 requests were refused.
