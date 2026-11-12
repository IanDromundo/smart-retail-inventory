"""Architecture diagram for the Smart Retail Inventory & Demand Platform (version 2).

Regenerate after changing the architecture:

    pip install diagrams          # also needs Graphviz: brew install graphviz
    python Report/source/architecture_diagram.py

Writes Report/Architecture_Diagram.png.
Solid = built and tested on AWS. Dashed grey = switched off or not run yet.
Line colours: orange = sales and stock events, blue = dashboard and login,
green = data and forecast, red = alerts, grey = operations.
"""

from pathlib import Path

from diagrams import Cluster, Diagram, Edge
from diagrams.aws.analytics import Athena, GlueDataCatalog, KinesisDataFirehose
from diagrams.aws.compute import EC2, Lambda
from diagrams.aws.database import Dynamodb
from diagrams.aws.devtools import XRay
from diagrams.aws.integration import SNS, SQS
from diagrams.aws.management import Cloudwatch, SystemsManager
from diagrams.aws.ml import Sagemaker
from diagrams.aws.network import APIGateway
from diagrams.aws.security import Cognito
from diagrams.aws.storage import S3
from diagrams.onprem.ci import GithubActions
from diagrams.onprem.client import User, Users
from diagrams.onprem.iac import Terraform
from diagrams.onprem.vcs import Github

OUT = Path(__file__).resolve().parent.parent / "Architecture_Diagram"

EVENT = "#d4570b"
READ = "#1f6fb2"
DATA = "#2e7d32"
ALERT = "#b71c1c"
OPS = "#6d6d6d"
OFF = {"style": "dashed", "color": "#9e9e9e", "fontcolor": "#757575"}

GRAPH = {
    "fontsize": "30", "fontname": "Helvetica-Bold", "labelloc": "t", "pad": "0.5",
    "nodesep": "0.5", "ranksep": "1.15", "splines": "spline", "bgcolor": "white",
    "newrank": "true",
}
NODE = {"fontsize": "14", "fontname": "Helvetica"}
EDGE = {"fontsize": "13", "fontname": "Helvetica", "penwidth": "1.8"}


def box(fill, border):
    return {"bgcolor": fill, "pencolor": border, "fontsize": "17", "fontname": "Helvetica-Bold",
            "margin": "20", "style": "rounded"}


def e(color, label="", **extra):
    return Edge(color=color, fontcolor=color, label=label, **extra)


with Diagram(
    "Smart Retail Inventory & Demand Platform  ·  AWS architecture, version 2 (eu-north-1)",
    filename=str(OUT), outformat="png", show=False, direction="LR",
    graph_attr=GRAPH, node_attr=NODE, edge_attr=EDGE,
):
    with Cluster("People", graph_attr=box("#fafafa", "#bdbdbd")):
        manager = User("Manager\napproves or rejects")
        warehouse = User("Warehouse employee\nmarks delivered")
        inbox = Users("Alert email")

    with Cluster("Simulator (own VPC, no inbound ports)", graph_attr=box("#fff3e0", "#ffb74d")):
        ssm = SystemsManager("Systems Manager\nRun Command")
        ec2 = EC2("EC2 t3.micro\n`simulate burst`")

    with Cluster("1  Front door", graph_attr=box("#e3f2fd", "#64b5f6")):
        cognito = Cognito("Cognito user pool\nmanagers · warehouse")
        apigw = APIGateway("API Gateway (HTTPS)\nJWT authorizer")
        api_fn = Lambda("api\ndashboard page, reads,\napprove · reject · complete")
        ingest = Lambda("ingest\nAPI key + validation")

    with Cluster("2  Messaging: one event, three independent consumers", graph_attr=box("#fff8e1", "#ffd54f")):
        events = SNS("SNS topic `events`\nfilter policies")
        q_inv = SQS("inventory queue\n+ dead-letter queue")
        q_short = SQS("shortage queue\n+ dead-letter queue")
        q_hist = SQS("history queue\n+ dead-letter queue")
        inv_fn = Lambda("inventory\nexactly once,\nnever below zero")
        short_fn = Lambda("shortage\none alert per shortage,\nunusual demand")
        hist_fn = Lambda("history")

    with Cluster("3  Data", graph_attr=box("#ede7f6", "#9575cd")):
        ddb = Dynamodb("DynamoDB (6 tables)\ninventory · tasks · sales\nidempotency · demand · forecast")
        alerts = SNS("SNS topic `alerts`")

    with Cluster("4  Data lake and forecast", graph_attr=box("#e8f5e9", "#81c784")):
        firehose = KinesisDataFirehose("Data Firehose\n(off: Paid plan only)")
        lake = S3("S3 data lake\nraw/sales/dt=…")
        glue = GlueDataCatalog("Glue Data Catalog")
        athena = Athena("Athena SQL")
        sagemaker = Sagemaker("SageMaker DeepAR\nbatch forecast")

    with Cluster("5  Operations", graph_attr=box("#f5f5f5", "#9e9e9e")):
        cw = Cloudwatch("CloudWatch\ndashboard · 7 alarms · logs")
        xray = XRay("X-Ray traces")

    with Cluster("6  Infrastructure as Code", graph_attr=box("#eceff1", "#90a4ae")):
        github = Github("GitHub\npull requests")
        actions = GithubActions("GitHub Actions\ntests · validate · Trivy")
        tf = Terraform("Terraform\n120 resources\nstate in S3")

    # --- people and login ---------------------------------------------------
    manager >> e(READ, "sign in") >> cognito
    manager >> e(READ) >> apigw
    warehouse >> e(READ, "dashboard\n(HTTPS + token)") >> apigw
    cognito >> e(READ, "verifies token", style="dashed") >> apigw
    apigw >> e(READ) >> api_fn
    api_fn >> e(READ, "read / update tasks") >> ddb

    # --- sales path -----------------------------------------------------------
    ssm >> e(OPS, "start burst") >> ec2
    ec2 >> e(EVENT, "POST /sales + API key") >> apigw
    apigw >> e(EVENT) >> ingest
    ingest >> e(EVENT, "publish sale") >> events
    events >> e(EVENT, "sale, restock") >> q_inv >> e(EVENT) >> inv_fn
    events >> e(EVENT, "stock_updated") >> q_short >> e(EVENT) >> short_fn
    events >> e(EVENT, "sale, rejected") >> q_hist >> e(EVENT) >> hist_fn
    inv_fn >> e(EVENT, "stock") >> ddb
    hist_fn >> e(EVENT) >> ddb
    short_fn >> e(EVENT, "restock task") >> ddb
    inv_fn >> e(EVENT, "stock_updated", style="dashed", constraint="false") >> events
    api_fn >> e(EVENT, "restock (on delivery)", style="dashed", constraint="false") >> events

    # --- alerts ---------------------------------------------------------------
    short_fn >> e(ALERT, "low stock,\nunusual demand") >> alerts
    cw >> e(ALERT, "alarm", style="dashed", constraint="false") >> alerts
    alerts >> e(ALERT, "email", constraint="false") >> inbox

    # --- data lake and forecast ----------------------------------------------
    events >> Edge(**OFF) >> firehose >> Edge(**OFF) >> lake
    lake >> e(DATA) >> glue >> e(DATA) >> athena
    lake >> e(DATA, "history") >> sagemaker
    sagemaker >> e(DATA, "forecast,\nreorder points", constraint="false") >> ddb

    # --- operations and IaC ---------------------------------------------------
    ddb >> Edge(style="invis") >> cw
    cw >> Edge(style="invis") >> xray
    github >> e(OPS, "every push") >> actions
    github >> e(OPS, "terraform apply") >> tf
