"""Builds Report/Flow_Report.pdf: how the pieces connect during a real run.

    pip install reportlab
    python Report/source/flow_report_pdf.py
"""
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import (KeepTogether, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)

OUT = Path(__file__).resolve().parent.parent / "Flow_Report.pdf"

NAVY = colors.HexColor("#1E3A5F")
ACCENT = colors.HexColor("#C2410C")
MUTED = colors.HexColor("#5F6B7A")
ZEBRA = colors.HexColor("#F3F5F8")
LINE = colors.HexColor("#D5DBE3")
TINT = colors.HexColor("#FFF4EC")
BLUE_TINT = colors.HexColor("#EAF2FB")

base = getSampleStyleSheet()
S = {
    "title": ParagraphStyle("title", parent=base["Title"], fontName="Helvetica-Bold", fontSize=24,
                            leading=29, textColor=NAVY, alignment=TA_LEFT, spaceAfter=6),
    "sub": ParagraphStyle("sub", parent=base["Normal"], fontSize=12, leading=16, textColor=MUTED, spaceAfter=14),
    "h1": ParagraphStyle("h1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=16,
                         leading=20, textColor=NAVY, spaceBefore=16, spaceAfter=6),
    "h2": ParagraphStyle("h2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=12,
                         leading=15, textColor=ACCENT, spaceBefore=10, spaceAfter=4),
    "p": ParagraphStyle("p", parent=base["Normal"], fontSize=10, leading=14.5, spaceAfter=7),
    "li": ParagraphStyle("li", parent=base["Normal"], fontSize=10, leading=14.5, leftIndent=14,
                         bulletIndent=3, spaceAfter=3),
    "cell": ParagraphStyle("cell", parent=base["Normal"], fontSize=8.8, leading=11.8),
    "head": ParagraphStyle("head", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.8,
                           leading=11.8, textColor=colors.white),
    "note": ParagraphStyle("note", parent=base["Normal"], fontSize=9.5, leading=13.5),
    "chain": ParagraphStyle("chain", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9.5,
                            leading=14, textColor=NAVY),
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


def steps(rows):
    """A numbered flow: step, who acts, what happens, what is read or written."""
    numbered = [[str(i + 1), who, what, data] for i, (who, what, data) in enumerate(rows)]
    return table(["#", "Who acts", "What happens", "Data read or written"], numbered, [0.45, 1.6, 4.6, 2.6])


def box(title, lines, fill=TINT, border=ACCENT):
    body = [Paragraph(f"<b><font color='{border.hexval().replace('0x', '#')}'>{title}</font></b>", S["note"])]
    body += [Paragraph(line, S["note"]) for line in lines]
    t = Table([[body]], colWidths=[WIDTH])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), fill), ("BOX", (0, 0), (-1, -1), 0.8, border),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return t


def chain(text):
    """The path of one flow on a single line."""
    t = Table([[Paragraph(text, S["chain"])]], colWidths=[WIDTH])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), BLUE_TINT),
        ("LEFTPADDING", (0, 0), (-1, -1), 9), ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(2 * cm, 1.2 * cm, "Smart Retail Inventory & Demand Platform · Flow report: how the pieces connect")
    canvas.drawRightString(A4[0] - 2 * cm, 1.2 * cm, f"Page {doc.page}")
    canvas.restoreState()


story = []

# ---------------------------------------------------------------------------
story += [
    Paragraph("Flow report: what happens, step by step, when the system runs", S["title"]),
    Paragraph("Smart Retail Inventory &amp; Demand Platform · version 2 · 12 November 2026", S["sub"]),
    box("What this document is", [
        "The project report explains <b>what</b> the system is made of. This document follows <b>one run</b> from "
        "start to finish: the system starts, a manager signs in, sales arrive, a shortage is detected, the manager "
        "decides, the warehouse delivers. At every step it says which piece acts, which piece it hands over to, "
        "and what data is read or written.",
        "Everything described here was observed on our AWS project on 11 and 12 November 2026. Section 9 shows the "
        "real timeline of the run of 12 November.",
    ]),
    Spacer(1, 8),
    Paragraph("The cast", S["h1"]),
    table(["Piece", "What it is", "Its job in a run"], [
        ["Dashboard", "A web page in the browser", "What the manager and the warehouse employee see and click"],
        ["Simulator", "A Python script on an EC2 server", "Plays the stores’ tills: sends the sales"],
        ["API Gateway", "The single HTTPS address of the system", "Receives every request and checks sign-in tokens"],
        ["Cognito", "The sign-in service", "Checks passwords and issues signed tokens"],
        ["5 Lambda functions", "Small programs that run only when called", "<b>ingest</b> accepts sales · <b>inventory</b> changes stock · <b>shortage</b> raises alerts · <b>history</b> records sales · <b>api</b> serves the dashboard"],
        ["SNS topic “events”", "A loudspeaker", "Announces every event to whoever subscribed"],
        ["3 SQS queues", "Waiting lines", "Hold the events for each consumer until it has processed them"],
        ["DynamoDB", "The database (6 tables)", "Holds stock, tasks, sales and counters"],
        ["SNS topic “alerts”", "A second loudspeaker", "Turns alerts into emails"],
        ["CloudWatch and X-Ray", "Monitoring", "Record logs, numbers and the path of each request"],
    ], [1.8, 2.6, 4.8]),
    Paragraph("Where the data lives", S["h1"]),
    table(["Data", "Stored in", "Written by", "Read by"], [
        ["Stock of each product in each store, its reorder point and alert state", "DynamoDB table <b>inventory</b> (60 rows: 5 stores × 12 products)", "inventory, shortage, api (on reject), reset script", "ingest, shortage, api"],
        ["Which sales were already processed", "DynamoDB table <b>idempotency</b> (entries expire after 7 days)", "inventory", "inventory"],
        ["Restock tasks and their state", "DynamoDB table <b>tasks</b>", "shortage (creates), api (approve, reject, complete)", "api"],
        ["Every sale, accepted or refused", "DynamoDB table <b>sales</b>", "history", "api"],
        ["Units sold per product per day", "DynamoDB table <b>demand</b>", "inventory", "inventory"],
        ["Demand forecast", "DynamoDB table <b>forecast</b> (empty until the forecast runs)", "forecast script", "api"],
        ["Users and their groups", "Cognito user pool", "Terraform", "Cognito, API Gateway"],
        ["The sales key", "Parameter Store (encrypted) and the ingest function’s settings", "Terraform", "simulator, ingest"],
        ["Logs, metrics, traces", "CloudWatch and X-Ray", "Every function, automatically", "The team"],
        ["The description of the whole system", "GitHub (code) and S3 (Terraform state)", "The team, Terraform", "Terraform"],
    ], [2.6, 2.6, 2.3, 1.7]),
]

# 1 -------------------------------------------------------------------------
story += [
    Paragraph("1. Before anyone uses it: the system starts", S["h1"]),
    P("Nothing exists in AWS between demos. The system is created from the code each time, in about two minutes."),
    chain("Team member → Terraform → AWS (120 resources) → reset script → DynamoDB"),
    Spacer(1, 6),
    steps([
        ["Team member", "Runs <b>terraform apply</b> on a laptop, signed in to the AWS project.", "Reads the code from the GitHub repository"],
        ["Terraform", "Compares the code with its record of what exists (the <b>state</b>). The record says “nothing”, so it plans to create 120 resources.", "Reads the state file in the S3 bucket <i>sri-tfstate-…</i> and locks it"],
        ["Terraform", "Creates everything in the right order: tables, topics, queues, the 5 functions (it zips each function’s code, and packs the dashboard page into the <b>api</b> function), the API with its routes, the Cognito user pool with two users, the EC2 server, alarms and the monitoring dashboard.", "Writes the new state to S3; generates two random passwords and the sales key"],
        ["EC2 server", "Starts, downloads the simulator from S3 and installs a <b>simulate</b> command that already knows the API address.", "Reads <i>simulator/</i> in the S3 lake bucket"],
        ["SNS", "Sends a “confirm subscription” email to the alert address. Alerts are only delivered after someone clicks it.", "—"],
        ["Team member", "Runs the <b>reset script</b>, which loads the products and their starting stock.", "Writes 60 rows to <b>inventory</b>; empties <b>tasks</b>"],
    ]),
    Spacer(1, 6),
    P("At this point the system is idle and costs almost nothing: no function runs until a request arrives."),
]

# 2 -------------------------------------------------------------------------
story += [
    Paragraph("2. A manager opens the dashboard and signs in", S["h1"]),
    chain("Browser → API Gateway → api function → (page) → Cognito → (token) → API Gateway → api function → DynamoDB"),
    Spacer(1, 6),
    steps([
        ["Manager", "Types the system’s address into the browser.", "—"],
        ["API Gateway", "Receives <b>GET /</b>. This route is public, so no token is needed. It calls the <b>api</b> function.", "—"],
        ["api function", "Returns the dashboard page, which was packed into the function at start-up.", "—"],
        ["Dashboard", "Asks <b>GET /config</b> (also public) to learn which Cognito user pool to sign in to, then shows the sign-in form.", "—"],
        ["Manager", "Enters <i>manager1</i> and the password.", "—"],
        ["Dashboard → Cognito", "Sends the username and password <b>directly to Cognito</b>, not to our code. Our functions never see a password.", "Cognito checks its user pool"],
        ["Cognito", "If the password is right, returns a signed <b>token</b>: a note saying “this is manager1, member of the group managers”, valid for one hour.", "—"],
        ["Dashboard", "Keeps the token for this browser tab and shows “manager1 (manager)”. From now on it attaches the token to every request.", "Token kept in the tab’s memory only"],
        ["Dashboard", "Every 3 seconds asks for three things: <b>GET /inventory</b>, <b>GET /tasks?status=OPEN</b> and <b>GET /tasks?status=APPROVED</b>.", "—"],
        ["API Gateway", "Before calling any code, its <b>authorizer</b> checks the token: is the signature Cognito’s, is it for this system, has it expired? If not: <b>401</b>, and our code never runs.", "—"],
        ["api function", "Reads the tables and returns the rows.", "Reads <b>inventory</b> and <b>tasks</b>"],
        ["Dashboard", "Draws the stock table and the two task lists. The warehouse employee goes through the same steps and sees only the approved tasks.", "—"],
    ]),
]

# 3 -------------------------------------------------------------------------
story += [
    Paragraph("3. One sale, from the till to the database", S["h1"]),
    P("This is the heart of the system. Notice step 6: the till gets its answer before the stock has changed. "
      "Everything after that happens in the background, which is why the API stays fast under load."),
    chain("Simulator → API Gateway → ingest → SNS events → SQS queues → inventory / history → DynamoDB → SNS events → shortage"),
    Spacer(1, 6),
    steps([
        ["Team member", "Runs <b>scripts/run_demo.sh</b>. Systems Manager passes the command to the EC2 server; nobody logs in to it.", "—"],
        ["Simulator (EC2)", "Fetches the sales key, then sends each sale as <b>POST /sales</b> with the key in a header: store S01, product P005, quantity 1, and a unique transaction number. It sends 4 at a time.", "Reads the key from Parameter Store"],
        ["API Gateway", "Receives the request and calls the <b>ingest</b> function. (This route uses the key, not a sign-in token: tills are machines.)", "—"],
        ["ingest function", "Checks the key (wrong or missing: <b>401</b>). Checks the sale (missing field or bad quantity: <b>400</b>). Looks the product up (unknown: <b>404</b>).", "Reads the price from <b>inventory</b>"],
        ["ingest function", "Adds the price and the time, and <b>publishes</b> the sale to the SNS topic <b>events</b>, labelled <i>event_type = sale</i>.", "—"],
        ["ingest function", "Answers the till: <b>202 Accepted</b>. The till is done, a fraction of a second after it asked.", "—"],
        ["SNS topic events", "Looks at the label and copies the event into every queue that asked for that label: the <b>inventory</b> queue and the <b>history</b> queue. The shortage queue did not ask for “sale”, so it gets nothing yet.", "Message stored in 2 queues"],
        ["Lambda service", "Notices messages in the inventory queue, collects up to 10 and calls the <b>inventory</b> function with them (at most 2 copies of the function at once).", "—"],
        ["inventory function", "In <b>one all-or-nothing database operation</b>: records the transaction number (fails if it is already there: a duplicate), subtracts the quantity from the stock (fails if stock would go below zero), and adds the quantity to today’s sales counter.", "Writes <b>idempotency</b>, <b>inventory</b>, <b>demand</b>"],
        ["inventory function", "Publishes a new event to the same topic: <b>stock_updated</b>, with the new stock and today’s total. If there was not enough stock, it publishes <b>sale_rejected</b> instead.", "—"],
        ["history function", "In parallel, takes the sale from its own queue and stores it. A refused sale is stored too, marked REJECTED.", "Writes <b>sales</b>"],
        ["SNS topic events", "Copies <b>stock_updated</b> into the <b>shortage</b> queue, the only one that asked for it.", "Message stored in 1 queue"],
        ["shortage function", "Reads the product’s current stock from the table (not from the message, which may be out of date) and compares it with the reorder point. Usually: nothing to do.", "Reads <b>inventory</b>"],
        ["SQS", "Each function’s messages are deleted from its queue once processed.", "Queues empty again"],
    ]),
    Spacer(1, 6),
    box("Why three queues instead of one function doing everything", [
        "Each consumer works at its own pace. If the history function is slow or broken, stock is still updated and "
        "alerts are still raised; its messages simply wait in its queue. Adding a fourth consumer means adding one "
        "queue, without touching the other three.",
    ], fill=BLUE_TINT, border=NAVY),
]

# 4 -------------------------------------------------------------------------
story += [
    Paragraph("4. A shortage is detected", S["h1"]),
    P("During the burst of 150 sales, one of the stock updates takes olive oil in store S01 below its reorder point of 42. "
      "This is what happens on that one update."),
    chain("shortage function → DynamoDB (alert state + task) → SNS alerts → email · dashboard shows the task"),
    Spacer(1, 6),
    steps([
        ["shortage function", "Reads the stock: 40. Reorder point: 42. Alert state: OK. Stock is low and no alert is open, so it decides to <b>open an alert</b>.", "Reads <b>inventory</b>"],
        ["shortage function", "In <b>one all-or-nothing operation</b>: sets the product’s alert state to LOW (only if it is not LOW already) and creates a restock task with the recommended quantity (target stock minus current stock: 128).", "Writes <b>inventory</b> and <b>tasks</b> (state OPEN)"],
        ["shortage function", "Publishes “Low stock: Olive oil 1L at S01” to the SNS topic <b>alerts</b>.", "—"],
        ["SNS topic alerts", "Sends the email to every confirmed address.", "—"],
        ["shortage function", "The remaining stock updates of the burst, about twenty of them, also arrive here. Each time it reads: stock low, alert state already LOW. <b>Nothing to do.</b> That is why there is one email, not twenty.", "Reads <b>inventory</b>"],
        ["shortage function", "Separately checks today’s total. When it passes half a full shelf (84 of 168), it marks the product and sends one “Unusual demand” email, at most once a day per product.", "Writes the flag to <b>inventory</b>"],
        ["Dashboard", "On its next refresh (within 3 seconds), the manager sees the row turn red and a task under “Waiting for manager approval”.", "Reads <b>inventory</b>, <b>tasks</b>"],
    ]),
]

# 5 -------------------------------------------------------------------------
story += [
    Paragraph("5. The manager decides", S["h1"]),
    chain("Manager → dashboard → API Gateway (token) → api function (role) → DynamoDB"),
    Spacer(1, 6),
    steps([
        ["Manager", "Checks the recommended quantity, changes it if needed, and clicks <b>Approve</b>.", "—"],
        ["Dashboard", "Sends <b>POST /tasks/{id}/approve</b> with the quantity and the token.", "—"],
        ["API Gateway", "Verifies the token (as in section 2). No valid token: 401.", "—"],
        ["api function", "Reads the group from the token. Approving needs <b>managers</b>; a warehouse user gets <b>403</b> here.", "—"],
        ["api function", "Changes the task from OPEN to APPROVED, only if it is still OPEN (so two managers cannot both decide), and records the quantity, the time and who approved.", "Writes <b>tasks</b>"],
        ["Dashboards", "Within 3 seconds the task moves to “Approved, waiting for delivery” on the manager’s screen and appears on the warehouse employee’s screen. No stock has moved yet.", "Read <b>tasks</b>"],
    ]),
    Spacer(1, 6),
    box("If the manager clicks Reject instead", [
        "The api function sets the task to REJECTED and marks the product as <b>snoozed</b> for one hour. While snoozed, "
        "the shortage function sees low stock but does nothing, so the next sale does not raise the same alert again. "
        "After the hour, or when stock recovers, alerts work normally.",
    ]),
]

# 6 -------------------------------------------------------------------------
story += [
    Paragraph("6. The warehouse delivers", S["h1"]),
    P("The delivery re-uses the path of a sale. The stock is raised by the same function that lowered it, "
      "so there is only one place in the system that ever changes stock."),
    chain("Warehouse → dashboard → API Gateway → api → SNS events → inventory queue → inventory → DynamoDB → shortage (clears the alert)"),
    Spacer(1, 6),
    steps([
        ["Warehouse employee", "Sees the approved task, adjusts the received quantity if needed, clicks <b>Mark delivered</b>.", "—"],
        ["API Gateway, api function", "Token check, then role check (<b>warehouse</b> or <b>managers</b>). The task must be APPROVED; if the manager has not approved yet, the answer is 409.", "Reads <b>tasks</b>"],
        ["api function", "Publishes a <b>restock</b> event to the topic <b>events</b>, with a transaction number built from the task number. Then marks the task DONE.", "Writes <b>tasks</b>"],
        ["SNS topic events", "Copies the event into the <b>inventory</b> queue (which asked for “sale” and “restock”).", "—"],
        ["inventory function", "Adds the quantity to the stock, with the same duplicate guard as for a sale: clicking twice cannot restock twice. Publishes <b>stock_updated</b>.", "Writes <b>idempotency</b>, <b>inventory</b>"],
        ["shortage function", "Receives the update, reads the stock: 146, above the reorder point, alert state LOW. It <b>clears the alert</b>: state back to OK.", "Writes <b>inventory</b>"],
        ["Dashboards", "Within 3 seconds: the task disappears, the row is no longer red, stock shows 146.", "Read <b>inventory</b>, <b>tasks</b>"],
    ]),
]

# 7 -------------------------------------------------------------------------
story += [
    Paragraph("7. When something goes wrong", S["h1"]),
    table(["What goes wrong", "Where it is caught", "What happens"], [
        ["Someone calls the API without signing in", "API Gateway authorizer", "401. Our code never runs."],
        ["A warehouse user tries to approve", "api function (role check)", "403."],
        ["A sale arrives without the key", "ingest function", "401. Nothing is published."],
        ["A sale is malformed or names an unknown product", "ingest function", "400 or 404. Nothing is published."],
        ["More units are sold than are in stock", "inventory function (the stock condition fails)", "Stock stays at zero or above. A <b>sale_rejected</b> event is recorded in the sales history as a lost sale."],
        ["The same message is delivered twice (SQS may do this)", "inventory function (the transaction number is already recorded)", "The second copy changes nothing."],
        ["Too many requests at once (the account runs 10 functions at a time)", "API Gateway answers 503", "The simulator waits a moment and sends the same sale again, with the same transaction number."],
        ["Two updates of the same product collide in the database", "inventory function fails on that message", "The message returns to the queue and is tried again after 60 seconds. On 11 November, 27 sales were delayed this way and none was lost."],
        ["A message fails 3 times", "SQS", "It is moved to that queue’s <b>dead-letter queue</b> and kept for 14 days. An alarm fires and emails the team."],
        ["The API returns server errors", "CloudWatch alarm", "An email within about a minute. This happened for real during the first burst on 11 November."],
    ], [2.6, 2.4, 4.2]),
]

# 8 -------------------------------------------------------------------------
story += [
    Paragraph("8. What is recorded while all this happens", S["h1"]),
    *bullets([
        "<b>Logs:</b> every function writes one line per event (what it received, what it decided) to CloudWatch Logs.",
        "<b>Metrics:</b> the functions count sales received, accepted and refused, shortage alerts and unusual-demand flags. "
        "AWS itself counts requests, errors, response times and queue lengths. The CloudWatch dashboard draws them.",
        "<b>Traces:</b> X-Ray records the path of each request across the functions, and draws the map of who called whom.",
        "<b>Alarms:</b> seven of them watch the dead-letter queues, the age of waiting messages and API errors, and email the team.",
    ]),
    Paragraph("9. A real run: 12 November 2026", S["h1"]),
    table(["Time (CET)", "What happened", "Where it shows"], [
        ["13:20", "System created from code: 121 resources in 92 seconds", "Terraform output"],
        ["13:28", "manager1 signs in on the dashboard; 60 products, nothing waiting", "Screenshots 01, 02"],
        ["13:29", "A request without a token is refused: “Unauthorized”", "Screenshot 03"],
        ["13:30:03", "Burst started on the EC2 server: 150 sales of olive oil in S01, all accepted in 3.1 seconds", "Screenshot 04"],
        ["13:30:14", "Stock crosses 42: alert opened at 40 units, task for 128 units created", "Screenshot 05"],
        ["13:30", "“Low stock” and “Unusual demand” emails arrive", "Screenshot 06–07"],
        ["13:31", "Stock settles at 18 after the last retried sales (168 − 150)", "Database"],
        ["13:34:22", "manager1 approves 128 units", "Screenshot 08"],
        ["13:34", "warehouse1 sees the task", "Screenshot 09"],
        ["a few minutes later", "warehouse1 marks it delivered; stock 146, alert cleared", "Screenshot 10"],
        ["13:55", "Second burst (detergent, S02); manager1 rejects the task; product snoozed, no new alert", "Screenshot 11"],
        ["about 14:10", "System destroyed: 121 resources in 176 seconds", "Terraform output"],
    ], [1.3, 5.4, 2.5]),
    Paragraph("10. The system stops", S["h1"]),
    P("<b>terraform destroy</b> removes every resource in about three minutes. What remains: the code on GitHub and the small "
      "state bucket in S3. The next <b>terraform apply</b> rebuilds the same system, with a new address, new passwords and "
      "an empty database, and the run can start again from section 1."),
]

doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                        topMargin=1.8 * cm, bottomMargin=2 * cm,
                        title="Flow report: how the pieces connect", author="Smart Retail team")
doc.build(story, onFirstPage=footer, onLaterPages=footer)
print("wrote", OUT)
