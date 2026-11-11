# Demo runbook

How to bring the system up, run the demo, and take it down again.
Run every command in your Mac's **Terminal** app, from the `smart-retail-inventory` folder.

Measured on 11 Nov 2026 (before login and the EC2 simulator were added): deploy about
1.5 minutes, teardown about 4 minutes. Expect a little longer now.

## 0. Once per Terminal window

```bash
cd "$HOME/Desktop/ESADE/7th_semester/Cloud Solutions/2/Project/smart-retail-inventory"
export AWS_PROFILE=IANcli
```

If a command says your session expired, sign in again (a browser opens):

```bash
aws login --profile IANcli
```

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
| `ExpiredToken` / "session expired" in the Terminal | `aws login --profile IANcli` |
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
