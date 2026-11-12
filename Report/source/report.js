// Builds Report/Smart_Retail_Report.docx (beginner-friendly project report, version 2).
//
//   npm install docx
//   node Report/source/report.js
//
// Edit the text below and run it again; the Word file is overwritten.
const fs = require("fs");
const path = require("path");
const {
  Document, Packer, Paragraph, TextRun, HeadingLevel, AlignmentType, Table, TableRow, TableCell,
  WidthType, ShadingType, BorderStyle, ImageRun, Footer, Header, PageNumber, PageOrientation,
  TableOfContents, LevelFormat, VerticalAlign,
} = require("docx");

const REPO = path.resolve(__dirname, "..", "..");
const OUT = path.join(REPO, "Report", "Smart_Retail_Report.docx");
const DIAGRAM = path.join(REPO, "Report", "Architecture_Diagram.png");

const FONT = "Arial";
const INK = "1F2933";
const ACCENT = "C2410C";
const NAVY = "1E3A5F";
const MUTED = "5F6B7A";
const TINT = "FFF4EC";
const ZEBRA = "F3F5F8";
const CONTENT_W = 9026; // A4 portrait minus 1 inch margins, in DXA

// ---------- helpers ----------
function runs(text, base = {}) {
  const out = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(new TextRun({ text: text.slice(last, m.index), ...base }));
    const t = m[0];
    if (t.startsWith("**")) out.push(new TextRun({ text: t.slice(2, -2), bold: true, ...base }));
    else out.push(new TextRun({ text: t.slice(1, -1), font: "Courier New", size: 19, color: NAVY, ...base }));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(new TextRun({ text: text.slice(last), ...base }));
  return out;
}
const P = (text, opts = {}) => new Paragraph({ children: runs(text, opts.run || {}), spacing: { after: 140, line: 300 }, ...opts.para });
const todo = (text) => P(text, { run: { italics: true, color: MUTED } });
const H1 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)], pageBreakBefore: true });
const H1n = (t) => new Paragraph({ heading: HeadingLevel.HEADING_1, children: [new TextRun(t)], spacing: { before: 480, after: 200 } });
const H2 = (t) => new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun(t)] });
const bullet = (t) => new Paragraph({ children: runs(t), numbering: { reference: "bullets", level: 0 }, spacing: { after: 80, line: 290 } });
let listInstance = 0;
function numbered(items) {
  listInstance += 1;
  return items.map((t) => new Paragraph({ children: runs(t), numbering: { reference: "numbers", level: 0, instance: listInstance }, spacing: { after: 80, line: 290 } }));
}
function callout(title, text, fill = TINT, border = ACCENT) {
  const b = { style: BorderStyle.SINGLE, size: 4, color: border };
  return new Table({
    width: { size: CONTENT_W, type: WidthType.DXA },
    columnWidths: [CONTENT_W],
    rows: [new TableRow({ children: [new TableCell({
      width: { size: CONTENT_W, type: WidthType.DXA },
      shading: { fill, type: ShadingType.CLEAR, color: "auto" },
      borders: { top: b, bottom: b, left: b, right: b },
      margins: { top: 140, bottom: 140, left: 200, right: 200 },
      children: [
        new Paragraph({ children: [new TextRun({ text: title, bold: true, color: border })], spacing: { after: 80 } }),
        ...[].concat(text).map((t) => new Paragraph({ children: runs(t), spacing: { after: 60, line: 290 } })),
      ],
    })] })],
  });
}
const gap = () => new Paragraph({ children: [], spacing: { after: 120 } });
function table(header, rows, widths) {
  const total = widths.reduce((a, b) => a + b, 0);
  const w = widths.map((x) => Math.round(x * CONTENT_W / total));
  w[w.length - 1] += CONTENT_W - w.reduce((a, b) => a + b, 0);
  const border = { style: BorderStyle.SINGLE, size: 2, color: "D5DBE3" };
  const borders = { top: border, bottom: border, left: border, right: border };
  const cell = (text, i, isHead, zebra) => new TableCell({
    width: { size: w[i], type: WidthType.DXA },
    shading: isHead ? { fill: NAVY, type: ShadingType.CLEAR, color: "auto" } : zebra ? { fill: ZEBRA, type: ShadingType.CLEAR, color: "auto" } : undefined,
    borders,
    verticalAlign: VerticalAlign.TOP,
    margins: { top: 70, bottom: 70, left: 110, right: 110 },
    children: [new Paragraph({ children: runs(text, isHead ? { bold: true, color: "FFFFFF", size: 19 } : { size: 19 }), spacing: { after: 0, line: 270 } })],
  });
  return new Table({
    width: { size: CONTENT_W, type: WidthType.DXA },
    columnWidths: w,
    rows: [
      new TableRow({ tableHeader: true, children: header.map((h, i) => cell(h, i, true)) }),
      ...rows.map((r, ri) => new TableRow({ cantSplit: true, children: r.map((c, i) => cell(c, i, false, ri % 2 === 1)) })),
    ],
  });
}
const caption = (t) => new Paragraph({ children: [new TextRun({ text: t, italics: true, color: MUTED, size: 18 })], alignment: AlignmentType.CENTER, spacing: { before: 80, after: 0 } });

// ======================= PART 1 (portrait) =======================
const part1 = [];

part1.push(
  new Paragraph({ spacing: { before: 2200 }, children: [new TextRun({ text: "CLOUD SOLUTIONS · ESADE · 2026", color: ACCENT, bold: true, size: 22, characterSpacing: 40 })] }),
  new Paragraph({ spacing: { before: 200, after: 120 }, children: [new TextRun({ text: "Smart Retail Inventory & Demand Platform", bold: true, size: 60, color: NAVY })] }),
  new Paragraph({ spacing: { after: 600 }, children: [new TextRun({ text: "Project report: a beginner-friendly guide to what we built on AWS, how it works, and why", size: 28, color: MUTED })] }),
  P("**Team:** Ian Dromundo, Julian Harder, Justin Jelinek, Luuk van den Hoek"),
  P("**Course:** Cloud Solutions (Prof. René Serral Gracià)"),
  P("**AWS project:** Cloud_Solutions_2026_Project · Region eu-north-1 (Stockholm)"),
  P("**Code:** github.com/IanDromundo/smart-retail-inventory (private)"),
  P("**Version:** Draft 0.3, 12 November 2026. Describes version 2 of the system (login, manager approval, EC2 simulator), as tested on AWS on 11 and 12 November. Parts marked “To complete” are filled in when the data lake and the forecast have run."),
  gap(),
  callout("How to read this report", [
    "It is written so that someone new to cloud computing can follow it. Every AWS service is explained in plain words the first time it appears, and Appendix A is a glossary.",
    "Numbers in the report (requests accepted, stock levels, timings) were measured on our own AWS project on 11 and 12 November 2026. Screenshots are listed in Appendix B.",
  ]),
);

part1.push(
  new Paragraph({ pageBreakBefore: true, children: [new TextRun({ text: "Contents", bold: true, size: 36, color: NAVY })], spacing: { after: 200 } }),
  new TableOfContents("Contents", { hyperlink: true, headingStyleRange: "1-1" }),
  P("(If the table of contents is empty, right-click it in Word and choose Update Field.)", { run: { italics: true, color: MUTED, size: 18 } }),
);

// 1 Summary
part1.push(
  H1("1. Summary"),
  P("Retail stores lose money in two ways: products run out (lost sales, unhappy customers) or too much stock sits on shelves (tied-up cash). Our platform watches sales from several stores in real time, keeps stock levels up to date, raises **one** alert when a product is running low, flags unusual demand, recommends how much to reorder, lets a **manager approve** the restock, and lets **warehouse staff** record the delivery."),
  P("It is built entirely on Amazon Web Services (AWS) as an **event-driven, serverless** system: each part reacts to events (a sale, a stock change) and scales on its own. Around this core are the layers the course covers:"),
  bullet("**Users and security** (Cognito, API Gateway authorizer, IAM): people sign in, and each role may only do its own job."),
  bullet("**Data lake and analytics** (S3, Glue, Athena): every sale is kept as raw history that can be queried with SQL."),
  bullet("**Machine learning** (SageMaker DeepAR): a demand forecast per store and product that sets the reorder points."),
  bullet("**Operations** (Terraform, GitHub Actions, CloudWatch, X-Ray): the whole system is defined as code, tested automatically, and observable."),
  P("The demo follows our proposal: simulate 150 purchases in one store → stock falls → one shortage alert → the manager approves the recommended restock → a warehouse employee marks it delivered and stock goes back up."),
  callout("Status on 12 November 2026", [
    "**Built, deployed and tested on AWS:** the event flow, login with two roles, the approval step, the dashboard, the EC2 simulator, monitoring and alarms. The system was created and destroyed from code three times (120 resources, about 2 minutes to create).",
    "**Written but not yet run on AWS:** the data lake queries and the demand forecast (Section 5.6 and 5.7).",
    "**Automated checks:** 46 tests, Terraform validation and a security scan run on every pull request, and all pass.",
  ]),
);

// 2 Problem and users
part1.push(
  H1("2. The problem and the users"),
  H2("2.1 The business problem"),
  P("A chain with several stores needs to know, at any moment, how much of each product each store has, and to react before a product runs out. Doing this by hand (spreadsheets, end-of-day counts) is slow: by the time someone notices, the shelf is already empty. Data loses value over time; a shortage spotted now is actionable, one spotted next week is only history."),
  H2("2.2 Who uses it"),
  table(["User", "What they need", "What the platform gives them"], [
    ["Store manager", "See stock per store, spot problems early, decide what to reorder", "Dashboard with stock levels, tasks waiting for approval and a recommended quantity; **Approve** or **Reject**"],
    ["Warehouse employee", "Know what to send where, and record that it was done", "List of approved tasks; **Mark delivered** raises the stock"],
    ["Store tills (simulated)", "Report every sale instantly", "A simple HTTPS endpoint, `POST /sales`, protected by a key"],
    ["The team (operators)", "Know the system is healthy, fix it fast", "CloudWatch dashboard, alarms by email, traces, automated tests"],
  ], [2, 3, 4]),
  H2("2.3 The demo story"),
  ...numbered([
    "The manager signs in to the dashboard: stock is healthy, nothing is waiting.",
    "The simulator, running on an EC2 instance, sends 150 purchases of olive oil to store S01.",
    "Stock drops on the dashboard from 168 to 18. Each sale is processed exactly once.",
    "When stock crosses the reorder point (42), **one** “Low stock” email is sent, not 150, and a restock task appears. A second email reports unusual demand.",
    "The manager checks the recommended quantity and approves it.",
    "The warehouse employee signs in, sees the approved task and marks it delivered; stock goes back up and the alert closes.",
  ]),
);

// 3 Cloud basics
part1.push(
  H1("3. Cloud basics you need for this report"),
  P("This section is for readers new to AWS. Skip it if you already know the services."),
  H2("3.1 Key ideas"),
  bullet("**Cloud / AWS:** instead of buying servers, we rent ready-made building blocks (storage, databases, compute) and pay only for what we use."),
  bullet("**Region:** AWS runs data centres in many places. Our project is fixed to **eu-north-1 (Stockholm)**; every resource lives there."),
  bullet("**Serverless:** we upload code (a function) and AWS runs it when needed. No machines to patch; cost is near zero when idle."),
  bullet("**Event-driven:** parts of the system do not call each other directly. One part announces “a sale happened”, and every part interested in that event reacts on its own. If one part is slow or broken, the others keep working."),
  bullet("**Authentication and authorization:** proving who you are (signing in) and checking what you are allowed to do (your role)."),
  bullet("**Infrastructure as Code (IaC):** the whole setup is described in text files (Terraform). We can create, change or delete everything with one command, and never rely on clicking in the console (“ClickOps”)."),
  H2("3.2 The AWS services we use, in plain words"),
  table(["Service", "In plain words", "Our use"], [
    ["API Gateway", "The front door: a web address that receives requests", "One HTTPS address for the dashboard page, the dashboard’s data and `POST /sales`"],
    ["Lambda", "Small pieces of code that run on demand", "5 functions: ingest, inventory, shortage, history, api"],
    ["Cognito", "A sign-in service: stores users and issues signed tokens", "User pool with two groups, managers and warehouse"],
    ["SNS", "A loudspeaker: publish once, many listeners receive it", "Topic `events` fans out sales; topic `alerts` sends emails"],
    ["SQS", "A waiting line that holds messages until they are processed", "One queue per consumer, each with a dead-letter queue"],
    ["DynamoDB", "A fast key-value database, pay per request", "Stock, tasks, sales, processed-sale ids, daily demand, forecasts"],
    ["EC2 and VPC", "A rented virtual server, inside a private network", "The sales simulator"],
    ["Systems Manager", "Run commands on a server without logging in to it", "Starts the simulator’s burst (no SSH, no open ports)"],
    ["S3", "Unlimited file storage", "Data lake (raw sales history), Terraform state"],
    ["Glue and Athena", "A catalogue of the files in S3, and SQL directly on them", "Table `sales_raw`; daily-demand and lost-sales queries"],
    ["SageMaker", "AWS’s machine-learning platform", "DeepAR training and batch forecast"],
    ["CloudWatch and X-Ray", "Logs, metrics, dashboards and alarms; the path of one request", "Dashboard `sri-dev-overview`, 7 alarms, traces"],
    ["IAM", "Who (or which service) is allowed to do what", "One least-privilege role per function"],
  ], [1.9, 3.5, 3.6]),
);

// 4 Architecture (text before the landscape figure)
part1.push(
  H1n("4. Architecture overview"),
  P("Figure 1 (next page) shows the whole system. Read it from left to right: people and the simulator on the left, the front door, the messaging core in the middle, and data on the right. Line colours show the kind of flow: orange for sales and stock events, blue for the dashboard and login, green for data and the forecast, red for alerts, grey for operations. Dashed grey parts are switched off."),
  H2("4.1 The journey of one sale"),
  ...numbered([
    "The simulator sends the sale to **API Gateway** at `POST /sales`, with the sales key in a header.",
    "The **ingest** function checks the key and the sale (store and product exist, quantity is positive), gives it a unique `transaction_id`, and publishes it to the SNS topic **events**.",
    "SNS copies the event to every queue that subscribed to that kind of event (**fan-out** with **filter policies**).",
    "The **inventory** function lowers the stock in DynamoDB, but only if this sale was not seen before and only if enough stock exists. It then publishes `stock_updated`.",
    "The **shortage** function receives `stock_updated`. On the first crossing of the reorder point it creates a restock task and sends **one** email. If the day’s sales are unusually high, it sends a second email.",
    "The **history** function stores the sale for the dashboard.",
  ]),
  H2("4.2 The journey of one restock"),
  ...numbered([
    "The manager signs in. **Cognito** checks the password and returns a signed token, valid for one hour.",
    "The dashboard sends the token with every request. **API Gateway** verifies it before any of our code runs; without a valid token the answer is 401.",
    "The manager approves the task (`POST /tasks/{id}/approve`). The **api** function checks that the token belongs to the managers group; a warehouse user gets 403.",
    "The warehouse employee marks it delivered (`POST /tasks/{id}/complete`). The api function publishes a `restock` event, and the same inventory function that processed the sales adds the units back.",
  ]),
);

// ======================= PART 2 (landscape figure) =======================
const part2 = [];
if (fs.existsSync(DIAGRAM)) {
  const pxW = 3280, pxH = 2210;
  const h = 560, w = Math.round(h * pxW / pxH);
  part2.push(new Paragraph({ alignment: AlignmentType.CENTER, children: [new ImageRun({ type: "png", data: fs.readFileSync(DIAGRAM), transformation: { width: w, height: h }, altText: { title: "Architecture", description: "AWS architecture diagram of the Smart Retail platform, version 2", name: "architecture" } })] }));
  part2.push(caption("Figure 1. AWS architecture, version 2. Source: Report/Architecture_Diagram.png, generated from Report/source/architecture_diagram.py"));
}

// ======================= PART 3 (portrait) =======================
const body = [];

body.push(
  new Paragraph({ heading: HeadingLevel.HEADING_2, children: [new TextRun("4.3 Why this shape")], spacing: { before: 0, after: 120 } }),
  P("Each consumer has its own queue, so a slow or failing consumer never blocks the others, and messages are never lost: after 3 failed attempts they move to a **dead-letter queue (DLQ)**, where an alarm fires. Adding a new consumer (for example the data lake) means adding one subscription, without touching existing code. Login is checked at the front door, so no request reaches our code without a valid token."),
);

// 5 Components
body.push(
  H1n("5. The main parts in detail"),
  H2("5.1 Front door: API, login and the sales key"),
  P("One HTTP API in API Gateway serves three kinds of request:"),
  table(["Routes", "Who may call", "How it is checked"], [
    ["`GET /` and `GET /config`", "Anyone", "Public: the dashboard page and the settings it needs to sign in"],
    ["`POST /sales`", "The tills (simulator)", "A shared key in the `x-api-key` header, checked by the ingest function"],
    ["`GET /inventory`, `/tasks`, `/sales`, `/forecast`", "Any signed-in user", "API Gateway **JWT authorizer** verifies the Cognito token"],
    ["`POST /tasks/{id}/approve` and `/reject`", "Managers", "Token, then the api function checks the group"],
    ["`POST /tasks/{id}/complete`", "Warehouse or managers", "Token, then the api function checks the group"],
  ], [3.2, 2, 3.8]),
  P("Users live in a **Cognito user pool** with two groups. Nobody can register themselves; accounts are created by Terraform. Two demo users exist, `manager1` and `warehouse1`, with random passwords generated at each deployment."),
  H2("5.2 Messaging: SNS fan-out to SQS"),
  table(["Queue", "Receives (filter policy)", "Consumer", "Safety"], [
    ["inventory", "sale, restock", "inventory function", "DLQ after 3 tries, backlog-age alarm"],
    ["shortage", "stock_updated", "shortage function", "DLQ after 3 tries, backlog-age alarm"],
    ["history", "sale, sale_rejected", "history function", "DLQ after 3 tries, backlog-age alarm"],
    ["data lake (optional)", "sale, sale_rejected, restock", "Data Firehose → S3", "Paid plan only; off by default"],
  ], [2, 2.6, 2.2, 3]),
  P("Consumers use **partial batch responses**: if one message in a batch fails, only that one is retried. Each consumer is capped at 2 parallel copies, for the reason explained in Section 7.2."),
  H2("5.3 Data model (DynamoDB)"),
  table(["Table", "Holds", "Written by"], [
    ["`sri-dev-inventory`", "Stock, reorder point, target stock, alert state (OK, LOW or SNOOZED)", "inventory, shortage, api, reset script, forecast"],
    ["`sri-dev-idempotency`", "Ids of sales already processed (the duplicate guard); entries expire automatically", "inventory"],
    ["`sri-dev-tasks`", "Restock tasks and their state: OPEN → APPROVED → DONE, or REJECTED", "shortage, api"],
    ["`sri-dev-sales`", "Sales history for the dashboard, accepted and rejected sales", "history"],
    ["`sri-dev-demand`", "Units sold per product per day", "inventory"],
    ["`sri-dev-forecast`", "P10 / P50 / P90 demand forecast per day", "forecast script"],
  ], [2.4, 4.4, 2.6]),
  P("All tables are on-demand (pay per request), so they cost nothing while idle."),
  H2("5.4 Dashboard"),
  P("A single web page, served by the api function at the API’s own HTTPS address. Because the page and the data come from the same address, there is nothing to install or configure: open the address and sign in. What you see depends on your role."),
  bullet("**Manager:** tasks waiting for approval (with Approve and Reject, and an editable quantity), approved tasks waiting for delivery, and all stock levels with their state."),
  bullet("**Warehouse:** only the approved tasks, each with a “Mark delivered” button and an editable received quantity."),
  P("Rejecting a task snoozes that product for one hour, so the next sale does not raise the same alert again at once."),
  H2("5.5 Simulator on EC2"),
  P("The proposal lists EC2 for the sales simulator. One small instance (t3.micro, Amazon Linux) runs in its own VPC. Nothing can connect to it from outside: it has no inbound rules and no SSH key. We start a burst with **Systems Manager Run Command** (`scripts/run_demo.sh`), and the instance reads the sales key from an encrypted parameter each time. The same simulator also runs from a laptop, which is our fallback in the presentation."),
  H2("5.6 Data lake and analytics"),
  P("Raw sales events are kept unchanged in S3 under `raw/sales/dt=YYYY-MM-DD/` (one folder per day, called a partition). This is the course’s **landing zone**: immutable, timestamped raw data. The **Glue Data Catalog** describes the files as a table, so **Athena** can query them with plain SQL (**schema-on-read**). Two saved queries compute daily demand and lost sales (rejected orders)."),
  P("On the Free plan we cannot use Data Firehose, so history reaches the lake through the simulator’s backfill. Firehose can be switched on with one variable after an upgrade."),
  todo("To complete: load the history and run the Athena queries on AWS (screenshots 28 and 29)."),
  H2("5.7 Demand forecast (machine learning)"),
  P("`ml/forecast.py` reads the history from the lake, trains Amazon SageMaker’s built-in **DeepAR** algorithm (one model for all store-product series) and runs a **batch transform** that produces 14 days of P10/P50/P90 forecasts. P50 is the expected demand; P90 is a “busy day” level that is only exceeded 10% of the time. The forecast is compared with a **naive baseline** (“same weekday last week”); the model is only useful if it beats it."),
  callout("How the forecast turns into decisions", [
    "**Reorder point** = P90 demand over the 2-day lead time. **Target stock** = expected demand over lead time + 7-day review period, plus safety stock.",
    "**Restock quantity** = target stock − current stock. **Days of cover** = stock ÷ expected daily demand.",
    "**Unusual demand:** a day’s sales above 1.5 × the forecast’s P90. Before any forecast exists, a simple rule applies instead: more than half of a full shelf sold in one day.",
  ]),
  P("We use batch forecasting (no always-on endpoint) because forecasts are only needed daily and an endpoint would cost money every hour. We plan to train on real supermarket sales (the Kaggle “Store Sales” dataset from Corporación Favorita) instead of simulated history."),
  todo("To complete: run the forecast on AWS and report the model’s error against the baseline (screenshots 30 and 31)."),
  H2("5.8 Observability"),
  P("Following the lecture’s distinction, **monitoring** watches known problems (alarms), while **observability** lets us explain any behaviour from metrics, logs and traces."),
  bullet("**Metrics and dashboard:** API traffic, latency and errors (the **Four Golden Signals**: latency, traffic, errors, saturation); queue depth and age of the oldest message; function errors and duration; business metrics (shortage alerts, unusual demand)."),
  bullet("**Alarms (7):** any message in a dead-letter queue, a queue backlog that is too old, and API server errors. All notify the alerts topic by email."),
  bullet("**Traces:** X-Ray active tracing on every function shows one sale’s path."),
  bullet("**Logs:** structured JSON logs, searchable with Logs Insights."),
  H2("5.9 Security"),
  bullet("**Sign-in and roles:** Cognito tokens verified at the front door; managers and warehouse staff can only perform their own actions."),
  bullet("**Machines:** the tills use a key; the EC2 instance has no inbound access, uses IMDSv2 only and has an encrypted disk."),
  bullet("**Least privilege:** each function has its own IAM role, allowed only its own queue, table and topic."),
  bullet("**Encryption:** S3 buckets, the Terraform state and the events topic are encrypted; public access to buckets is blocked."),
  bullet("**Human access to AWS:** team members sign in with their own identity through the AWS project; there are no shared passwords or long-lived access keys."),
  bullet("**Security scan:** Trivy checks the Terraform code on every push. Five findings are accepted, each with a written reason next to the code (Section 7.2)."),
  H2("5.10 Infrastructure as Code and GitOps"),
  P("Every AWS resource, 120 in total, is defined in **Terraform** (declarative: we describe the end state; Terraform works out the steps). Reusable **modules** (`lambda_function`, `queue_consumer`) are used several times. Terraform’s **state** lives in a versioned, encrypted S3 bucket with native locking, so the four of us can deploy without overwriting each other (Lab 5.2)."),
  P("The code is in one private **GitHub** repository. Changes arrive as pull requests, and every pull request runs **GitHub Actions**: 46 tests, `terraform fmt` and `validate`, and the Trivy scan. This is Continuous Integration; deploying from GitHub (Continuous Delivery) is planned."),
);

// 6 Design decisions
body.push(
  H1n("6. Design decisions and alternatives"),
  table(["Decision", "We chose", "Alternative", "Why"], [
    ["Event distribution", "SNS → SQS fan-out", "Kinesis, EventBridge", "Simple, cheap at our volume, one queue and DLQ per consumer, filter policies built in"],
    ["Queue type", "SQS standard + idempotency", "SQS FIFO", "Higher throughput; duplicates and ordering are handled by idempotent, atomic updates"],
    ["Database", "DynamoDB on-demand", "RDS (PostgreSQL)", "No server, pay per request, conditional writes give “never below zero”"],
    ["Compute", "Lambda", "Containers, EC2", "Short event handlers, scale to zero, no patching"],
    ["Sign-in", "Cognito + JWT authorizer", "Our own user table and passwords", "Never store passwords ourselves; the token is checked before our code runs"],
    ["Dashboard hosting", "Served by the api function", "S3 static website", "HTTPS without extra services, no public bucket, and no cross-origin problems"],
    ["Access to the simulator", "Systems Manager", "SSH with a key pair", "No open port, no key to lose, every command is logged"],
    ["Analytics store", "S3 data lake + Athena", "Query DynamoDB directly", "DynamoDB is for lookups; S3 + Athena is cheap for scans and ML training"],
    ["Forecast serving", "Batch transform", "Real-time endpoint", "Daily forecasts are enough; no hourly endpoint cost"],
    ["IaC tool", "Terraform", "CloudFormation", "Taught in class, readable plans, native S3 locking"],
  ], [1.9, 2.2, 2.1, 3.8]),
);

// 7 Challenges
body.push(
  H1("7. Challenges and how we solved them"),
  P("The brief asks for “a clear understanding of the challenges”. We group them by where they came from."),
  H2("7.1 Challenges we designed for"),
  table(["Challenge", "What could go wrong", "Our solution"], [
    ["Duplicate messages", "SQS delivers at least once; a retried message would lower stock twice", "Idempotency table: a conditional write on `transaction_id`; duplicates are ignored"],
    ["Overselling", "Two sales at the same moment push stock below zero", "DynamoDB conditional update (`stock >= qty`); the rest become rejected sales"],
    ["Out-of-order events", "A restock processed before an earlier sale", "Atomic add and subtract, so the final stock is right whatever the order"],
    ["Alert storm", "150 sales below the threshold = 150 emails", "Alert state per product; alert only on the change to LOW"],
    ["Poison messages", "One bad message blocks a whole batch", "Partial batch responses, 3 retries, then DLQ + alarm"],
    ["Who may do what", "A warehouse user approving their own restock", "Role read from the signed token; 403 for the wrong role"],
  ], [2.1, 3.3, 4.6]),
  H2("7.2 Problems we only found by running it on real AWS"),
  P("Our tests run against a simulated AWS on a laptop. These problems did not show there; they appeared in the first real demo on 11 November."),
  table(["Problem", "What happened", "What we did"], [
    ["Requests refused during the burst", "25 of 150 sales got error 503. A new AWS account runs at most 10 Lambda functions at once, and the three consumers competed with the function that receives sales", "Capped each consumer at 2 parallel copies and made the simulator retry refused requests. Result: 150 of 150 accepted"],
    ["Colliding database writes", "27 accepted sales were delayed by about a minute: many writers updating the same product cancelled each other’s transactions", "The queue retried them automatically and none was lost. The consumer cap also reduces collisions"],
    ["“Failed to fetch” on the dashboard", "Opened as a file from disk, the page was blocked by the browser’s cross-origin rule", "The dashboard is now served by the API itself, at the same address"],
    ["Security scan findings", "Trivy reported 5 high or critical findings: encryption with our own keys (×3), an unencrypted alerts topic, and outbound traffic from the simulator", "Assessed each one, accepted them for a course project, and wrote the reason next to the code. The scan passes"],
    ["Broken build check", "The scan step failed because the version of the Trivy action we used had been removed", "Updated to the current version"],
    ["Leftover tasks between rehearsals", "Reloading the stock did not remove old restock tasks", "A reset script restores stock and clears tasks and counters"],
    ["Network dropout during deployment", "The first deployment stopped at 84 of 89 resources", "Ran the same command again; Terraform created only the missing five"],
  ], [2.1, 3.9, 4]),
  H2("7.3 Challenges in the setup"),
  P("Before any feature worked, getting four people onto one Terraform project took several hours. Each piece is simple on its own; the difficulty was finding out how GitHub, AWS access and Terraform’s shared state fit together."),
  table(["Challenge", "What happened", "Solution"], [
    ["Working together on one Terraform project", "It took us several hours to work out how four people share one codebase and one AWS project: who has access to what, where the code lives, and how to stop two laptops from building two different copies of the system", "One private GitHub repository for the code; each member invited to the AWS project and signing in with their own identity; one shared Terraform state in S3, with each laptop pointing to it through a small local file (`backend.hcl`); changes proposed as pull requests and checked automatically"],
    ["Region fixed by the AWS project", "Our project is locked to eu-north-1; a teammate signing in through Frankfurt got a 403", "All code defaults to eu-north-1; everyone connects through the project’s own setup prompt"],
    ["Service not on the Free plan", "Amazon Data Firehose is Paid-plan only, so a full deployment would fail", "Made Firehose optional (off by default); backfill feeds the lake instead"],
    ["Team access without IAM users", "Attaching an IAM policy to the project role failed", "The AWS project manages people itself: members are invited by email"],
    ["Shared Terraform state", "Four people deploying from four laptops can corrupt state", "Remote state in S3 with locking; one deployment at a time"],
  ], [2.2, 3.8, 4]),
);

// 8 Results
body.push(
  H1("8. Results and evidence"),
  P("All numbers were measured on our AWS project. The tables show the test of 11 November, run through the API. On 12 November we repeated the whole scenario by hand through the dashboard, signed in as the manager and the warehouse employee, with the same outcome: 150 of 150 sales accepted, stock 168 → 18, one “Low stock” and one “Unusual demand” email, approval of 128 units, delivery, and stock back at 146 (screenshots 01 to 10)."),
  H2("8.1 Infrastructure as Code"),
  table(["Test", "Result"], [
    ["Create version 1 from code", "90 resources in 93 seconds"],
    ["Destroy version 1", "90 resources in about 3 minutes; nothing left but the state bucket"],
    ["Create version 2 (with login and EC2)", "120 resources in 125 seconds, no errors"],
    ["Destroy version 2", "120 resources in 177 seconds"],
  ], [4, 5]),
  H2("8.2 The demo scenario"),
  table(["Step", "Result"], [
    ["Burst of 150 purchases of olive oil in store S01, from the EC2 simulator", "150 of 150 accepted in 3.4 seconds (before the fix: 125 of 150)"],
    ["Stock", "168 → 18: exactly 150 less, nothing lost or double-counted"],
    ["Shortage", "One alert and one restock task, recommending 127 units"],
    ["Unusual demand", "Flagged once, when the day’s sales passed half a shelf (84 units)"],
    ["Manager approves 120 units, warehouse marks delivered", "Stock 18 → 138, alert closed"],
    ["Manager rejects another task", "Product snoozed; three more sales raised no new alert"],
    ["Five products pushed below their reorder point (243 sales)", "Five alerts, one per product"],
    ["Messages in dead-letter queues", "None"],
  ], [5, 4]),
  H2("8.3 Security checks"),
  table(["Request", "Answer"], [
    ["Any dashboard route without a login", "401 Unauthorized"],
    ["Sign in with a wrong password", "Refused by Cognito"],
    ["Warehouse user tries to approve or reject", "403 Forbidden"],
    ["Warehouse user marks delivered before approval", "409: “task has not been approved by a manager yet”"],
    ["`POST /sales` without the key, or with a wrong one", "401 Unauthorized"],
  ], [5, 4]),
  H2("8.4 Monitoring"),
  P("During the first burst on 11 November the API alarm (`sri-dev-api-5xx`) fired on its own and emailed us within a minute. After the fix, the CloudWatch dashboard of 12 November shows the burst as a spike of 165 requests per minute with no server errors and empty dead-letter queues (screenshot 20), the X-Ray trace map shows both the sales path and the dashboard path (screenshot 22), and all seven alarms are OK (screenshot 23)."),
  todo("To complete: the Athena query and the forecast results."),
);

// 9 Course coverage
body.push(
  H1n("9. How the project covers the course"),
  table(["Lecture", "Shown in our project", "Gap / future work"], [
    ["01–06 Foundations: networking, security, authentication, cloud services", "A VPC with subnet, internet gateway and security group for the simulator; IAM least privilege; authentication and authorization with Cognito tokens and roles; EC2, Lambda, API Gateway, DynamoDB, S3", "Single availability zone for the simulator; no multi-factor sign-in"],
    ["10 Data processing intro", "Pipeline: ingestion → storage → processing → analysis; immutable raw data; near-real-time (actionable) value", "Prescriptive step is a recommendation a person approves"],
    ["11 Data architectures", "Data lake on S3, schema-on-read, Glue Data Catalog, Athena, partitions; batch vs streaming", "Only a landing zone; JSON, not Parquet; not yet run on AWS"],
    ["12 ML use case", "Business goal framed as supervised time-series forecasting", "Not yet run on AWS; no retraining loop"],
    ["14 Observability", "Metrics, logs, traces; Four Golden Signals; alarms that fired for real; X-Ray", "No synthetic canary, no real-user monitoring"],
    ["15 IaC + Lab 5.1", "Declarative Terraform, variables, outputs, modules, count and for_each; create and destroy measured", "Only a `dev` environment"],
    ["Lab 5.2 Backends", "Remote state in S3, versioned and encrypted, native S3 locking, separate bootstrap", "—"],
    ["16 GitOps", "Git as single source of truth, pull requests, CI on every pull request: tests, fmt, validate, Trivy", "No plan on pull requests, no apply on release"],
    ["17 SageMaker", "Built-in DeepAR, training job, batch inference (justified against an endpoint)", "Not yet run on AWS; no Model Monitor"],
    ["18 GenAI", "Deliberate choice of classic ML: structured numeric data, cost fits the problem", "Optional Bedrock assistant with Guardrails"],
  ], [2.4, 4.4, 3.2]),
);

// 10 Cost
body.push(
  H1n("10. Cost"),
  P("The AWS project is on the **Free plan**, paid from credits (USD 140 at the last check). The design keeps cost close to zero:"),
  bullet("Lambda, API Gateway, SNS, SQS, Cognito and on-demand DynamoDB charge per use; at demo volumes this is cents."),
  bullet("The only server is the simulator (about USD 0.01 per hour), and it exists only while the system is deployed."),
  bullet("No always-on SageMaker endpoint, no notebook instances, no NAT gateway."),
  bullet("We destroy everything when nobody is working; rebuilding takes two minutes."),
  P("On 11 November, after a day of deploying and testing, the billing data still showed USD 0 (billing can lag by some hours)."),
  todo("To complete: measured spend after the full test (screenshot 32) and a projection for a larger chain using the AWS Pricing Calculator."),
);

// 11 Limitations
body.push(
  H1n("11. Missing parts and limitations"),
  bullet("**The forecast and the data lake queries have not run on AWS yet.** The code and its tests exist; the dashboard’s forecast columns stay empty until it runs."),
  bullet("**Simulated data.** Until we train on the Kaggle dataset, the forecast would learn the simulator’s own patterns. It also ignores holidays, promotions and weather."),
  bullet("**Demo-grade sign-in.** Two demo accounts with generated passwords kept in the Terraform state; one shared key for all tills; no multi-factor sign-in. A production system would use real accounts and a secrets service."),
  bullet("**Small account limits.** A new account runs 10 functions at once; bursts rely on retries and a cap rather than on capacity."),
  bullet("**Unusual demand before a forecast** uses a simple rule (half a shelf in a day), which can misfire under long, steady traffic."),
  bullet("**Firehose off on the Free plan,** so the lake is filled by backfill, not live streaming; the lake has only a raw zone, in JSON."),
  bullet("**One environment, one Region, one simulator instance;** no production copy and no multi-Region resilience."),
  bullet("**No supplier integration:** an approved restock is not sent to a supplier."),
  bullet("**Alert emails must be re-confirmed after each deployment,** because the topic is recreated."),
);

// 12 Next steps
body.push(
  H1n("12. Plan and next steps"),
  table(["Date (2026)", "Milestone", "Status"], [
    ["Oct", "Project idea drafted and follow-up meeting", "Done"],
    ["11 Nov", "AWS project, team access, GitHub, first deployment and demo; version 2 built and tested", "Done"],
    ["12–14 Nov", "Rehearse the version 2 demo; take the screenshots; merge the pull request", "Next"],
    ["15–17 Nov", "Kaggle data into the lake, Athena queries, forecast against the baseline", "Planned"],
    ["18–19 Nov", "If time: deploy from GitHub, failure drill, cost projection", "Planned"],
    ["20 Nov", "MVP ready; feature freeze", "Deadline"],
    ["27 Nov – 1 Dec", "Presentation (15 min + 2 min questions, presenter chosen at random)", "Deadline"],
  ], [2, 5.5, 1.5]),
);

// Appendix A glossary
const glossary = [
  ["Event-driven architecture", "Services react to events (like a sale) instead of calling each other directly."],
  ["Fan-out", "One message is copied to several queues so each consumer gets its own copy."],
  ["Dead-letter queue (DLQ)", "Where a message goes after failing several times, so it is not lost."],
  ["Idempotency", "Processing the same message twice has the same effect as processing it once."],
  ["Authentication / authorization", "Proving who you are / checking what you may do."],
  ["JWT (token)", "A signed note from the sign-in service saying who you are and which groups you belong to."],
  ["401 / 403", "Not signed in / signed in but not allowed."],
  ["VPC, subnet, security group", "A private network in AWS, a part of it, and its firewall rules."],
  ["Batch vs streaming", "Processing data in scheduled chunks vs continuously as it arrives."],
  ["Data lake", "Cheap central storage (S3) for raw data in any format."],
  ["Schema-on-read", "The structure is applied when you query the data, not when you store it."],
  ["Data catalog", "An index describing tables and columns in the lake; prevents a “data swamp”."],
  ["P10 / P50 / P90", "Forecast levels: 10%, 50% and 90% chance that demand is below this value."],
  ["Monitoring vs observability", "Watching known metrics vs being able to explain any behaviour from telemetry."],
  ["Metrics, logs, traces", "Numbers over time; timestamped events; the path of one request across services."],
  ["Four Golden Signals", "Latency, traffic, errors, saturation."],
  ["Infrastructure as Code (IaC)", "Cloud resources defined in versioned code instead of console clicks (ClickOps)."],
  ["Terraform state / remote backend", "Terraform’s record of what exists, stored in S3 with a lock so a team can share it."],
  ["Terraform module", "A reusable package of resources with inputs and outputs."],
  ["GitOps", "Git is the single source of truth; changes flow through reviewed, automated pipelines."],
  ["CI / CD", "Continuous Integration tests every change; Continuous Delivery releases it."],
  ["SAST (Trivy)", "Static security scan of code and infrastructure files before deploying."],
  ["Least privilege", "Each component gets only the permissions it needs."],
];
body.push(H1("Appendix A. Glossary"), table(["Term", "Meaning"], glossary, [3, 7]));

// Appendix B screenshots (version 2 plan; see proof/README.md)
const shots = [
  ["01", "Dashboard sign-in page", "Taken"],
  ["02", "Manager view before the demo", "Taken"],
  ["03", "401 without a login", "Taken"],
  ["04", "Systems Manager: burst command succeeded", "Taken"],
  ["05", "Stock dropped, task waiting for approval", "Taken"],
  ["06", "“Low stock” email", "Taken"],
  ["07", "“Unusual demand” email", "Taken"],
  ["08", "Task approved by the manager", "Taken"],
  ["09", "Warehouse view with the approved task", "Taken"],
  ["10", "Stock restored, nothing waiting", "Taken"],
  ["11", "Rejected task, product snoozed (optional)", "Taken (the email; the dashboard view was skipped)"],
  ["12", "S3 buckets and the Terraform state file", "Taken"],
  ["13", "The 5 Lambda functions", "Taken"],
  ["14", "SNS subscriptions with filter policies", "Taken"],
  ["15", "SQS queues and dead-letter queues", "Taken"],
  ["16", "DynamoDB tables", "Taken"],
  ["17", "Cognito users and groups", "Taken"],
  ["18", "EC2 simulator instance", "Taken"],
  ["19", "API Gateway routes and authorizer", "Taken"],
  ["20", "CloudWatch dashboard", "Taken"],
  ["21", "Queues filling and draining", "Covered by 20"],
  ["22", "X-Ray trace map", "Taken"],
  ["23", "CloudWatch alarms", "Taken"],
  ["24", "GitHub repository", "Taken"],
  ["25", "Pull request with green checks", "To take"],
  ["26", "AWS project Region (eu-north-1)", "To take"],
  ["27", "Team members in AWS Settings", "Taken"],
  ["28–31", "Data lake, Athena query, SageMaker job, forecast on the dashboard", "Later"],
  ["32", "Cost and remaining credits", "Later"],
];
body.push(
  H1("Appendix B. Screenshot index"),
  P("Screenshots are taken only from the AWS console, GitHub, the dashboard and email, and are numbered in the order of the test session (folder `SC_V2`). The first demo’s screenshots, from version 1 before login, are kept separately in `SC_V1`; one of them, the alarm email of Section 8.4, has no version 2 equivalent."),
  table(["#", "Shows", "Status"], shots, [1, 6.4, 2.6]),
);

// Appendix C how to run
body.push(
  H1n("Appendix C. How to run it"),
  P("The full procedure, with what to say at each step of the demo, is in `DEMO.md` in the repository. In short, with `export AWS_PROFILE=<your profile>` set:"),
  ...numbered([
    "Deploy: `terraform -chdir=infra/envs/dev apply`",
    "Load the stock: `.venv/bin/python scripts/reset_demo.py`",
    "Get the address and logins: `terraform -chdir=infra/envs/dev output -raw api_url` and `... output -json demo_logins`",
    "Open the address in a browser and sign in as `manager1`.",
    "Send the burst: `scripts/run_demo.sh`",
    "Take it down: `terraform -chdir=infra/envs/dev destroy`",
  ]),
);

// ---------- document ----------
const header = () => new Header({ children: [new Paragraph({ alignment: AlignmentType.RIGHT, children: [new TextRun({ text: "Smart Retail Inventory & Demand Platform · Project report", color: MUTED, size: 16 })] })] });
const footer = () => new Footer({ children: [new Paragraph({ alignment: AlignmentType.CENTER, children: [new TextRun({ children: ["Page ", PageNumber.CURRENT, " of ", PageNumber.TOTAL_PAGES], color: MUTED, size: 16 })] })] });
const portrait = { page: { size: { width: 11906, height: 16838 }, margin: { top: 1440, bottom: 1440, left: 1440, right: 1440 } } };
const landscape = { page: { size: { width: 11906, height: 16838, orientation: PageOrientation.LANDSCAPE }, margin: { top: 1000, bottom: 900, left: 1000, right: 1000 } } };
const section = (properties, children) => ({ properties, headers: { default: header() }, footers: { default: footer() }, children });

const doc = new Document({
  creator: "Smart Retail team",
  title: "Smart Retail Inventory & Demand Platform: Project report",
  features: { updateFields: true },
  styles: {
    default: { document: { run: { font: FONT, size: 21, color: INK } } },
    paragraphStyles: [
      { id: "Heading1", name: "Heading 1", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 34, bold: true, color: NAVY }, paragraph: { spacing: { before: 120, after: 200 }, keepNext: true, outlineLevel: 0 } },
      { id: "Heading2", name: "Heading 2", basedOn: "Normal", next: "Normal", quickFormat: true,
        run: { font: FONT, size: 26, bold: true, color: ACCENT }, paragraph: { spacing: { before: 280, after: 120 }, keepNext: true, outlineLevel: 1 } },
    ],
  },
  numbering: {
    config: [
      { reference: "bullets", levels: [
        { level: 0, format: LevelFormat.BULLET, text: "•", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 270 } } } },
      ] },
      { reference: "numbers", levels: [
        { level: 0, format: LevelFormat.DECIMAL, text: "%1.", alignment: AlignmentType.LEFT, style: { paragraph: { indent: { left: 540, hanging: 360 } } } },
      ] },
    ],
  },
  sections: [section(portrait, part1), section(landscape, part2), section(portrait, body)],
});

Packer.toBuffer(doc).then((buf) => { fs.writeFileSync(OUT, buf); console.log("wrote", OUT); });
