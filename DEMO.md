# Demo runbook

How to bring the system up, run the demo, and take it down again.
Run every command in your Mac's **Terminal** app, from the `smart-retail-inventory` folder.

Measured on 11 Nov 2026 with login and the EC2 simulator: deploy about 2 minutes,
teardown about 3 minutes (120 resources).

## 0. Once per Terminal window

Go to your copy of the repository and tell the tools which AWS sign-in to use. Replace
`<your-profile>` with the profile name you chose when you connected your laptop to the
AWS project (Ian's is `IANcli`):

```bash
cd path/to/smart-retail-inventory
export AWS_PROFILE=<your-profile>
```

If a command says your session expired, sign in again (a browser opens):

```bash
aws login --profile <your-profile>
```

### First time on this laptop

1. Install the tools: Terraform 1.10 or later, Python 3, git and the AWS CLI.
2. Set up Python: `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`
3. Point Terraform at the team's shared state. Create `infra/envs/dev/backend.hcl` by copying
   `backend.hcl.example` next to it, with the bucket set to `sri-tfstate-591697680238`. Then run
   `terraform -chdir=infra/envs/dev init -backend-config=backend.hcl`
4. Optional, for the alert emails: create `infra/envs/dev/terraform.tfvars` containing
   `alert_email = "you@example.com"`. Without it the system works but sends no emails.

Only one person deploys at a time, and there is only one system: if a teammate has already
deployed, skip step 1 below and just print the address and logins.

## 1. Bring it up (15 minutes before presenting)

Deploy everything (type `yes` when asked):

```bash
terraform -chdir=infra/envs/dev apply
```

Load the products and starting stock:

```bash
.venv/bin/python scripts/reset_demo.py
```

**Confirm the alert email.** Every new deploy sends a new "Subscription Confirmation"
email to the alert address. Click **Confirm subscription** in it, or no alert arrives.

Print the dashboard address and the two logins:

```bash
terraform -chdir=infra/envs/dev output -raw api_url
```

```bash
terraform -chdir=infra/envs/dev output -json demo_logins
```

Open the address in a browser. The dashboard is served by AWS at that address, so there
is nothing to paste. Sign in as `manager1`. The address and the passwords change on
every deploy.

Open these browser tabs before you start talking:

1. The dashboard, signed in as `manager1`
2. A second browser (or a private window) with the dashboard, signed in as `warehouse1`
3. The inbox of the alert email address
4. AWS console → CloudWatch → Dashboards → `sri-dev-overview`

## 2. The demo (about 6 minutes)

| Step | What you do | What you say |
|---|---|---|
| 1 | Show the dashboard as `manager1` | "Stock is healthy, nothing is waiting. Olive oil in store S01: 168 units, reorder point 42." |
| 2 | Run the burst command below | "The simulator, an EC2 instance inside AWS, now sends 150 purchases of olive oil to one store." |
| 3 | Watch the dashboard refresh | "Stock falls. Each sale is counted exactly once, and never below zero." |
| 4 | Show the inbox | "Two emails: one Low stock alert, not 150, and one Unusual demand alert." |
| 5 | Dashboard: "Waiting for manager approval" | "The manager sees the recommended quantity, can change it, and approves." Click **Approve**. |
| 6 | Switch to the `warehouse1` window | "The warehouse employee only sees approved tasks." Click **Mark delivered**. |
| 7 | Back to the `manager1` window | "Stock is back up and the alert is closed." |
| 8 | Optional: security | "Without a login the API answers 401; a warehouse user who tries to approve gets 403." |
| 9 | Show the CloudWatch tab | "The queues filled up and drained, with no failed messages." |

The burst, started on the EC2 simulator through Systems Manager:

```bash
scripts/run_demo.sh
```

Other store, product or size: `scripts/run_demo.sh S02 P001 80`.
If the EC2 route fails, send the same burst from your laptop:

```bash
MODE=local scripts/run_demo.sh
```

Both print how many requests were accepted (`202`). Refused requests (`503`) are retried
automatically. Stock can take up to a minute to settle.

To show step 8 from the Terminal (expect `401`):

```bash
curl -s -o /dev/null -w "%{http_code}\n" "$(terraform -chdir=infra/envs/dev output -raw api_url)/inventory"
```

## Optional: the nightly forecast (about 5 more minutes)

The forecast normally runs by itself at 20:00. To show it in a demo, start it by hand after the burst:

```bash
scripts/run_forecast.sh
```

While it runs, show these in the AWS console:

1. **Step Functions** → State machines → `sri-dev-nightly-forecast` → the running execution: three boxes turn green one by one.
2. **SageMaker** → Processing → Processing jobs: the job that retrains the model.
3. **EventBridge** → Scheduler → Schedules: `sri-dev-nightly-forecast`, every day at 20:00.

When it finishes, the dashboard's "Forecast / day", "Days of cover" and "High-demand risk" columns are filled in.
What to say: "Every evening the system adds the day's sales to its history, retrains the model and predicts tomorrow."

The history bucket must exist and hold the base history first; see "Nightly forecast" in the README.

## 3. Reset between rehearsals

One command restores all stock, deletes every task and clears today's sales counters:

```bash
.venv/bin/python scripts/reset_demo.py
```

## 4. Take it down (after presenting)

Type `yes` when asked. This deletes everything except the small Terraform state bucket.

```bash
terraform -chdir=infra/envs/dev destroy
```

## If something goes wrong

| Problem | Fix |
|---|---|
| Sign-in fails | The passwords change on every deploy: print them again with `terraform -chdir=infra/envs/dev output -json demo_logins` |
| Dashboard shows the sign-in form again | The session lasts one hour; sign in again |
| "your role may not do this" | You are signed in as the other user: managers approve, warehouse delivers |
| No alert email | The subscription was not confirmed after this deploy, or check spam |
| `ExpiredToken` / "session expired" in the Terminal | `aws login --profile <your-profile>` |
| `run_demo.sh` fails right after a deploy | The EC2 instance needs a minute or two to register with Systems Manager. Wait, or use `MODE=local scripts/run_demo.sh` |
| Python script: "Missing Dependency ... botocore[crt]" | `.venv/bin/pip install -r requirements-dev.txt` |
| Stock does not reach the expected number | Wait a minute; retries are still running |
| Network fails during the talk | Show the screenshots in the `Screenshots` folder |

## Working on the dashboard without deploying

Serve the page from your laptop and point it at a deployed API:

```bash
python3 -m http.server 8000 --bind 127.0.0.1 --directory frontend
```

Open <http://localhost:8000/index.html>, click **Set API URL** and paste the `api_url` output.
