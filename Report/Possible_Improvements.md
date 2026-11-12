# Possible improvement: live demo day, end-of-day report and coupons

Status: **idea, not built.** Assessed on 12 November 2026. Everything below fits the Free plan of
our AWS project (services checked against AWS's list of supported services).

## The idea

1. **A 5-minute "demo day".** The simulator sends dozens of sales at random moments for five
   minutes: mostly normal purchases, plus a few unusual spikes. During that time we show the
   dashboard, alerts, approval and delivery.
2. **An end-of-day report.** When the demo ends, AWS produces a report with the history of the
   day's sales, which products are likely to become more popular, and whether the starting stock
   of each product should be raised or lowered. Based on the Kaggle "Store Sales" dataset
   (Corporación Favorita), already downloaded to `store-sales-time-series-forecasting/`.
3. **The report arrives by email.**
4. **Coupons.** Customers who buy a lot of one product get a coupon by email for a similar product.

## Verdict

| Part | Viable? | Effort | Main catch |
|---|---|---|---|
| 5-minute simulation | Yes | about half a day | Must start from one command (EC2 + Systems Manager), so any teammate can run it |
| End-of-day report from the Kaggle data | Yes | about a day | The dataset is per product group (33 groups), not per item |
| Report by email | Yes | small | Pick the right email service (below) |
| Coupons by email | Yes | about half a day | Each customer address must be verified once |

Total: about two to two and a half days.

## How each part would be built

### 1. Demo day
- A new simulator mode next to `live` and `burst`: background traffic of 2 to 3 sales per second
  across all stores, plus scripted spikes at random times.
- A `--seed` option so a rehearsal and the real demo behave the same.
- Started on the EC2 simulator with a script, like `scripts/run_demo.sh` today.
- Limit: a new account runs 10 Lambda functions at once, so the pace must stay modest.

### 2. End-of-day report
- A new Lambda function reads today's sales (DynamoDB) and a baseline computed from the Kaggle
  history (expected daily demand and trend per product group).
- Contents: totals per store and product, revenue, top sellers, refused sales, alerts, restocks
  approved and rejected; "rising" products (today above the baseline, and groups growing in the
  history); stock advice (raise where a product ran low or would last less than the delivery time,
  lower where little sold and stock would last for weeks).
- Triggered by a "Close the day" button for the manager and by a script; later on a nightly schedule.
- Each of our 12 products would stand for one Kaggle product group.
- The report must say that five minutes of simulated sales stand in for one day.
- Optional: let an AI model (Amazon Bedrock) write the explanation text. Bedrock is on the Free
  plan, but which models can be called from Stockholm was not confirmed. Build with plain rules
  first.

### 3. Email
| | SNS (used for alerts today) | SES (Simple Email Service) |
|---|---|---|
| Meant for | Internal alerts to the team | Emails to individual people |
| Format | Plain text | Formatted (HTML) |
| Recipients | Everyone subscribed to a topic | Any single address |
| Restriction | Each address confirms once per deploy | Sandbox: only verified addresses, 200 emails a day |

- The report can go through SNS on a new "reports" topic (plain text), or through SES (formatted).
- Leaving the SES sandbox needs a request to AWS (up to four days). Not needed for a demo.

### 4. Coupons
- A fourth consumer on the existing SNS `events` topic, with its own queue and function: a good
  demonstration that a feature can be added without touching the others.
- The simulator attaches one of a few simulated customers to each sale.
- Rule: a customer who buys more than a set amount of one product in a day gets a coupon code for
  a random product of the same category, at most one per day.
- Sent with SES to the customer's address. In the sandbox, the two or three demo "customers" must
  be addresses the team controls and has verified.

## Needed before building
- Two or three email addresses to act as customers.
- Agreement on which Kaggle product group each of our 12 products stands for.
- Decision on trying the Bedrock-written explanation.

## Suggested order
Simulation, then the report with the Kaggle baseline, then coupons. Each step leaves a working demo.
