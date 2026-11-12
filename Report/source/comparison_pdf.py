"""Builds Report/Project_Comparison_and_Plan.pdf.

    pip install reportlab
    python Report/source/comparison_pdf.py

Edit STATUS below as the work progresses, then run it again.
"""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

OUT = Path(__file__).resolve().parent.parent / "Project_Comparison_and_Plan.pdf"

BRANCH = "feature/login-approval-simulator"
DATE = "11 November 2026"

# Status of each feature in this round. Values: "Done, tested on AWS", "Done, unit-tested",
# "In progress", "Planned (later)".
STATUS = {
    "reset": "Done, unit-tested",
    "unusual": "Done, tested on AWS",
    "approval": "Done, tested on AWS",
    "login": "Done, tested on AWS",
    "apikey": "Done, tested on AWS",
    "hosted": "Done, tested on AWS",
    "ec2": "Done, tested on AWS",
    "throttle": "Done, tested on AWS",
    "gitops": "Planned (later)",
    "kaggle": "Planned (later)",
}

NAVY = colors.HexColor("#1E3A5F")
ACCENT = colors.HexColor("#C2410C")
MUTED = colors.HexColor("#5F6B7A")
ZEBRA = colors.HexColor("#F3F5F8")
LINE = colors.HexColor("#D5DBE3")
TINT = colors.HexColor("#FFF4EC")

base = getSampleStyleSheet()
S = {
    "title": ParagraphStyle("title", parent=base["Title"], fontName="Helvetica-Bold", fontSize=24,
                            leading=29, textColor=NAVY, alignment=TA_LEFT, spaceAfter=6),
    "sub": ParagraphStyle("sub", parent=base["Normal"], fontSize=12, leading=16, textColor=MUTED, spaceAfter=14),
    "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=16,
                         leading=20, textColor=NAVY, spaceBefore=16, spaceAfter=8),
    "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12.5,
                         leading=16, textColor=ACCENT, spaceBefore=12, spaceAfter=5),
    "p": ParagraphStyle("p", parent=base["Normal"], fontSize=10, leading=14.5, spaceAfter=7),
    "li": ParagraphStyle("li", parent=base["Normal"], fontSize=10, leading=14.5, leftIndent=14,
                         bulletIndent=3, spaceAfter=3),
    "cell": ParagraphStyle("cell", parent=base["Normal"], fontSize=8.8, leading=11.8),
    "head": ParagraphStyle("head", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.8,
                           leading=11.8, textColor=colors.white),
    "note": ParagraphStyle("note", parent=base["Normal"], fontSize=9.5, leading=13.5),
}
WIDTH = A4[0] - 4 * cm


def P(text):
    return Paragraph(text, S["p"])


def bullets(items):
    return [Paragraph(t, S["li"], bulletText="•") for t in items]


def table(header, rows, widths):
    total = sum(widths)
    cols = [WIDTH * w / total for w in widths]
    data = [[Paragraph(h, S["head"]) for h in header]]
    data += [[Paragraph(c, S["cell"]) for c in row] for row in rows]
    t = Table(data, colWidths=cols, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for i in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    t.setStyle(TableStyle(style))
    return t


def callout(title, lines):
    body = [Paragraph(f"<b><font color='#C2410C'>{title}</font></b>", S["note"])]
    body += [Paragraph(line, S["note"]) for line in lines]
    t = Table([[body]], colWidths=[WIDTH])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), TINT), ("BOX", (0, 0), (-1, -1), 0.8, ACCENT),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return t


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(2 * cm, 1.2 * cm, "Smart Retail Inventory & Demand Platform · Version comparison and implementation plan")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {doc.page}")
    canvas.restoreState()


story = []
story += [
    Paragraph("Two versions of the project: what differs, and how we close the gap", S["title"]),
    Paragraph(f"Smart Retail Inventory &amp; Demand Platform · Cloud Solutions, ESADE · {DATE}", S["sub"]),
    callout("In one paragraph", [
        "Our team has two versions of the same proposal. <b>Version A</b> (the GitHub repository, called “ours” here) is "
        "deployed and tested on the team’s AWS project, and is stronger on data, forecasting and operations. "
        "<b>Version B</b> (a teammate’s alternative) is stronger on the user-facing side of the proposal: login with roles, "
        "a manager approval step, a hosted dashboard and a simulator on EC2. "
        "This document lists the differences and describes how each missing feature is added to Version A, "
        f"on the Git branch <b>{BRANCH}</b>.",
    ]),
    Spacer(1, 8),
    callout("How this comparison was made", [
        "Version B was reviewed from its written implementation guide (311 lines). Its source code was not in the folder we "
        "received, so features are described as the guide states them, and the features below are written fresh for "
        "Version A rather than copied.",
    ]),
]

# 1 ---------------------------------------------------------------------------
story += [
    Paragraph("1. The two versions at a glance", S["h1"]),
    table(["", "Version A (ours, on GitHub)", "Version B (teammate’s guide)"], [
        ["Where it runs", "The team’s real AWS project, Region eu-north-1 (Stockholm), Free plan", "AWS Academy Learner Lab, Region us-east-1, credentials that expire every 4 hours"],
        ["State today", "Deployed, demonstrated and torn down again on 11 Nov; 34 automated tests", "Described in a guide; code not available to us"],
        ["Core flow", "API Gateway → Lambda → SNS → 3 SQS queues → 3 Lambdas → DynamoDB, dead-letter queues", "The same pattern"],
        ["Permissions", "One minimal IAM role per Lambda function", "One shared lab role (LabRole) for everything"],
        ["Users and login", "None: the API is open, protected only by throttling", "Cognito login, manager and warehouse roles, API key for the tills"],
        ["Restock process", "Alert → warehouse marks restocked", "Alert → manager approves or rejects → warehouse marks delivered"],
        ["Dashboard", "A page opened on the laptop; API address pasted by hand", "Hosted in AWS (S3 website), configured automatically"],
        ["Simulator", "Python script on a laptop", "EC2 instance in a VPC, started remotely"],
        ["Unusual demand", "Only after a forecast has run (sales above forecast P90)", "Fixed rule: 45 or more units in 5 minutes"],
        ["Data and ML", "S3 data lake, Glue catalog, Athena queries, SageMaker DeepAR forecast, forecast-based reorder points", "Not described"],
        ["Observability", "CloudWatch dashboard, 7 alarms, X-Ray tracing, custom metrics", "CloudWatch dashboard, alarms, saved log query, custom metrics"],
        ["CI/CD", "GitHub Actions: tests, format, validate, Trivy security scan", "GitHub Actions: tests, format, validate, plan on pull requests, apply on release, destroy button"],
        ["Size", "90 AWS resources", "About 115 AWS resources"],
    ], [1.5, 3.3, 3.3]),
]

# 2 ---------------------------------------------------------------------------
story += [
    Paragraph("2. What each version has that the other lacks", S["h1"]),
    Paragraph("2.1 In Version B, missing from ours", S["h2"]),
    table(["Feature", "Why it matters", "Decision"], [
        ["Login with roles", "The proposal promises a “protected dashboard”. Today anyone with the address can call our API. It is our largest gap.", "Add now"],
        ["Manager approval step", "The proposal’s story is “manager sees recommended restocking → warehouse employee updates stock”. Ours skips the manager’s decision.", "Add now"],
        ["Dashboard hosted in AWS", "Opening the page as a file failed in our first demo (“Failed to fetch”), and the API address must be pasted after every deploy.", "Add now"],
        ["Simulator on EC2", "EC2 is in the proposal’s list of services, and the diagram shows it.", "Add now"],
        ["Unusual-demand alert without a forecast", "The proposal promises it; ours never fires until the forecast has run.", "Add now"],
        ["Reset script", "Our reset restores stock but leaves old tasks behind, which confuses rehearsals.", "Add now"],
        ["Key for the sales endpoint", "Stops strangers from posting fake sales.", "Add now"],
        ["Deploy from GitHub (plan on PR, apply on release)", "Completes the GitOps lecture. Needs a secure GitHub-to-AWS trust first.", "Later"],
        ["Baskets with several products; manager edits stock and thresholds", "Nice to have; not needed for the demo story.", "Not planned"],
        ["5-second delay before the shortage check", "Version B needs it so stock is updated first. Ours checks after each stock update, so it has no such race.", "Not needed"],
        ["Shared lab role, lab credential scripts", "Specific to the Learner Lab; our project uses real, per-function roles.", "Not applicable"],
    ], [2.1, 4.6, 1.2]),
    Paragraph("2.2 In ours, missing from Version B", S["h2"]),
    *bullets([
        "<b>Data lake and analytics:</b> raw sales in S3, Glue Data Catalog, Athena queries (lectures 10–11).",
        "<b>Demand forecast:</b> SageMaker DeepAR with a naive baseline, and reorder points derived from the forecast (lectures 12, 17).",
        "<b>Tracing and security scanning:</b> X-Ray on every function; Trivy scan of the Terraform code on every push.",
        "<b>Least privilege:</b> a separate role per function, limited to its own queue, table and topic.",
        "<b>Evidence:</b> it has run on real AWS; the tear-down and rebuild were timed (about 90 seconds to rebuild).",
    ]),
    P("Nothing has to be taken from Version B to keep these; they stay as they are."),
]

# 3 ---------------------------------------------------------------------------
story += [PageBreak(), Paragraph("3. How each missing feature is implemented", S["h1"]),
          P("All changes are made in the existing repository so that the 90 resources already defined, the tests and the "
            "demo keep working. Each feature below lists the design, the files it touches, and how it is tested.")]


def feature(key, title, why, how, files, test):
    block = [
        Paragraph(f"{title} <font size=9 color='#5F6B7A'>· status: {STATUS[key]}</font>", S["h2"]),
        P(why),
        *bullets(how),
        Paragraph(f"<b>Files:</b> {files}", S["li"]),
        Paragraph(f"<b>Test:</b> {test}", S["li"]),
    ]
    return [KeepTogether(block[:3])] + block[3:]


story += feature(
    "login", "3.1 Login with manager and warehouse roles",
    "Users sign in on the dashboard; the API accepts only signed-in users, and each action checks the user’s role.",
    ["<b>Amazon Cognito user pool</b> with two groups, <i>managers</i> and <i>warehouse</i>, and two demo users created by Terraform with random passwords.",
     "The dashboard sends the username and password to Cognito and receives a signed token valid for one hour.",
     "<b>API Gateway JWT authorizer</b> on every dashboard route: requests without a valid token get <b>401</b> before any code runs.",
     "The API function reads the user’s group from the token: approving and rejecting need <i>managers</i>; marking delivered needs <i>warehouse</i> or <i>managers</i>. The wrong role gets <b>403</b>.",
     "Cognito is included in the Free plan of our AWS project (checked against the AWS list of supported services)."],
    "infra/envs/dev/auth.tf (new), api.tf, services/api/handler.py, frontend/index.html",
    "Unit tests for the role rules; on AWS: call without a token (401), approve as warehouse (403), approve as manager (200).")

story += feature(
    "apikey", "3.2 A key for the sales endpoint",
    "The tills (our simulator) are machines, not people, so they authenticate with a shared key instead of a login.",
    ["Terraform generates a random key and gives it to the ingest function; requests to <b>POST /sales</b> must carry it in the <i>x-api-key</i> header, otherwise <b>401</b>.",
     "The simulator reads the key from an argument or an environment variable. On EC2 it is fetched from an encrypted SSM parameter."],
    "infra/envs/dev/functions.tf, services/ingest/handler.py, simulator/simulate.py",
    "Unit tests for missing, wrong and correct keys; on AWS: a sale without the key is refused.")

story += feature(
    "approval", "3.3 Manager approval step",
    "A shortage creates a task that waits for the manager, as in the proposal.",
    ["Task states: <b>OPEN</b> (waiting for approval) → <b>APPROVED</b> (manager confirms or changes the quantity) → <b>DONE</b> (warehouse marks it delivered, stock goes up).",
     "The manager can <b>reject</b> a task. The product is then snoozed for one hour so the same alert is not raised again at once; a later sale after the hour raises a new one.",
     "New routes: POST /tasks/{id}/approve and POST /tasks/{id}/reject. The existing “complete” route now requires an approved task.",
     "Dashboard: the manager sees pending tasks with Approve and Reject buttons; the warehouse user sees approved tasks with Mark delivered."],
    "services/api/handler.py, services/shortage/handler.py, frontend/index.html, infra/envs/dev/api.tf and functions.tf",
    "Unit and flow tests: approve then complete raises stock; complete before approval is refused; reject snoozes the alert.")

story += feature(
    "hosted", "3.4 Dashboard hosted in AWS",
    "The dashboard is served by the system itself, over HTTPS, at the API’s own address.",
    ["The API function returns the dashboard page at the root address (<b>GET /</b>). Page and API share one address, so the browser’s cross-origin rule that caused “Failed to fetch” no longer applies and nothing has to be pasted.",
     "A small public route (<b>GET /config</b>) tells the page which Cognito pool to sign in to.",
     "Chosen instead of Version B’s S3 website because an S3 website has no HTTPS, and it needs a public bucket; serving from the API needs neither.",
     "The page still works from a laptop for development (http://localhost:8000 with “Set API URL”)."],
    "infra/modules/lambda_function/main.tf (package extra files), functions.tf, api.tf, services/api/handler.py, frontend/index.html",
    "On AWS: open the API address in a browser, sign in, see the stock table.")

story += feature(
    "ec2", "3.5 Simulator on EC2",
    "The sales generator runs inside AWS, as the proposal describes.",
    ["A small VPC with one public subnet, and one <b>t3.micro</b> Amazon Linux instance with no inbound ports open.",
     "At start-up the instance downloads the simulator from S3 and installs a <i>simulate</i> command that already knows the API address and the key.",
     "We start bursts remotely with <b>AWS Systems Manager Run Command</b> (no SSH keys, no open port 22): <i>scripts/run_demo.sh</i>.",
     "It can be switched off with one variable (<i>enable_simulator = false</i>); the laptop simulator keeps working either way.",
     "Hardening required by the security scan: IMDSv2 only, encrypted disk."],
    "infra/envs/dev/simulator.tf (new), scripts/run_demo.sh (new), variables.tf, outputs.tf",
    "On AWS: run the burst through Systems Manager and watch stock fall on the dashboard.")

story += feature(
    "unusual", "3.6 Unusual-demand alert without a forecast",
    "The second alert promised in the proposal now works from the first day.",
    ["With a forecast, the rule stays as it is: today’s sales above 1.5 × the forecast’s 90th percentile.",
     "Without a forecast, a simple rule applies: more than half of a product’s full shelf sold in one day (configurable).",
     "One “Unusual demand” email per product per day, plus a flag on the dashboard."],
    "services/shortage/handler.py, tests",
    "Unit tests for both rules; in the demo burst, two emails arrive: Low stock and Unusual demand.")

story += feature(
    "reset", "3.7 Reset script for rehearsals",
    "One command puts the system back to its starting point.",
    ["Restores every stock level and alert state, deletes all restock tasks and clears today’s sales counters."],
    "scripts/reset_demo.py (new)",
    "Run after a demo; the dashboard shows full stock and no tasks.")

story += feature(
    "throttle", "3.8 Fix for refused requests during a burst (found in our own demo)",
    "In the first real demo, 25 of 150 requests were refused: a new AWS account runs at most 10 Lambda functions at once, and the three processing functions competed with the one that receives sales.",
    ["Each queue’s processing function is capped at 2 parallel copies, leaving room for the receiving function. Fewer parallel writers also means fewer colliding database writes.",
     "The simulator retries a refused sale (HTTP 429 or 503) a few times with a short pause, as a real till would."],
    "infra/modules/queue_consumer/main.tf, simulator/simulate.py",
    "On AWS: a 150-sale burst is fully accepted.")

# 4 ---------------------------------------------------------------------------
story += [
    Paragraph("4. Left for a later round", S["h1"]),
    table(["Item", "Plan", "Status"], [
        ["Deploy from GitHub", "Terraform plan posted on pull requests and apply on release, using a GitHub-to-AWS trust (OIDC) so that no AWS keys are stored in GitHub. Version B stores lab keys as secrets, which we avoid.", STATUS["gitops"]],
        ["Real sales data for the forecast", "Use the Kaggle “Store Sales” dataset (Corporación Favorita: 54 stores, 33 product groups, 2013–2017), already downloaded. Select 5 stores and 12 groups, convert to our event format, load into the data lake, rescale stock levels, train and compare with the baseline.", STATUS["kaggle"]],
        ["Report and slides", "Update the architecture diagram, the report and the presentation once these features are merged and the demo is rehearsed.", "Planned (later)"],
    ], [1.8, 5.2, 1.2]),
]

# 5 ---------------------------------------------------------------------------
story += [
    Paragraph("5. How the work is delivered and checked", S["h1"]),
    *bullets([
        f"<b>Separate branch:</b> all changes go to <b>{BRANCH}</b>; the main branch stays as it was demonstrated.",
        "<b>Automated checks before pushing:</b> unit tests (pytest), Terraform format and validate, Trivy security scan.",
        "<b>Checked so far:</b> 46 unit and flow tests pass (34 before), the Terraform plan against our AWS project shows 120 resources to create (90 before), and the security scan is clean.",
        "<b>Real test (11 Nov):</b> the branch was deployed to the AWS project (120 resources in about 2 minutes) and taken down again. Results: the dashboard page is served over HTTPS; every dashboard route answers 401 without a login; both demo users can sign in; a warehouse user gets 403 on approve and reject; sales without the key get 401; the EC2 simulator, started through Systems Manager, had 150 of 150 sales accepted (25 were refused before the fix); approve then deliver raised stock from 18 to 138; reject snoozed the alert; no message reached a dead-letter queue.",
        "<b>Manual test (12 Nov):</b> the same scenario was repeated by hand through the dashboard, signed in as manager1 and warehouse1, with both alert emails received. The test plan and screenshot list are in proof/README.md.",
        "<b>Merge:</b> the team reviews the branch on GitHub and merges it into main when everyone has tried the new demo.",
    ]),
    Paragraph("6. What changes in the demo", S["h1"]),
    table(["Step", "Before", "After"], [
        ["Open the dashboard", "Start a local web server, paste the API address", "Open one HTTPS address and sign in as manager1"],
        ["Send the burst", "Run the simulator on the laptop", "Start it on the EC2 instance with one command (laptop still possible)"],
        ["Alerts", "One “Low stock” email", "“Low stock” and “Unusual demand” emails"],
        ["Restock", "Warehouse marks restocked", "Manager approves the quantity; warehouse1 signs in and marks it delivered"],
        ["Security moment", "None", "Show a 401 without login and a 403 when the warehouse user tries to approve"],
        ["Reset", "Reseed, close tasks by hand", "One reset command"],
    ], [1.6, 3.2, 3.6]),
]

doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                        topMargin=1.8 * cm, bottomMargin=2 * cm,
                        title="Version comparison and implementation plan", author="Smart Retail team")
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("wrote", OUT)
