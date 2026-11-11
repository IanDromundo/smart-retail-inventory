"""Dashboard API: serve the dashboard page, read inventory, tasks and sales,
and move restock tasks through approve / reject / complete.

Task life cycle:  OPEN --approve--> APPROVED --complete--> DONE
                  OPEN --reject---> REJECTED (the product is snoozed for a while)

Who may do what (checked from the Cognito group in the request's token):
  managers   approve, reject, complete
  warehouse  complete
Reading is open to every signed-in user. API Gateway has already verified the
token before this function runs; here we only read the group it carries.
"""
import json
import os
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

resource = boto3.resource("dynamodb")
sns = boto3.client("sns")

inventory = resource.Table(os.environ.get("INVENTORY_TABLE", "inventory"))
tasks = resource.Table(os.environ.get("TASKS_TABLE", "tasks"))
sales = resource.Table(os.environ.get("SALES_TABLE", "sales"))
forecast = resource.Table(os.environ.get("FORECAST_TABLE", "forecast"))
TOPIC_ARN = os.environ.get("EVENTS_TOPIC_ARN", "")

# "true" once the API is behind the Cognito authorizer. Off for local tests.
AUTH_REQUIRED = os.environ.get("AUTH_REQUIRED", "false").lower() == "true"
COGNITO_REGION = os.environ.get("COGNITO_REGION", os.environ.get("AWS_REGION", ""))
USER_POOL_CLIENT_ID = os.environ.get("USER_POOL_CLIENT_ID", "")
SNOOZE_SECONDS = int(os.environ.get("SNOOZE_SECONDS", "3600"))

MANAGERS, WAREHOUSE = "managers", "warehouse"
INDEX_HTML = Path(__file__).with_name("index.html")


def to_json(value):
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    raise TypeError(type(value))


def response(status, payload):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload, default=to_json),
    }


# --- who is calling ---------------------------------------------------------

def caller(event):
    """(groups, username) from the verified token, or (set(), "") without one."""
    claims = (((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt") or {}).get("claims") or {}
    raw = claims.get("cognito:groups", "")
    if isinstance(raw, (list, tuple)):
        groups = set(raw)
    else:  # API Gateway passes list claims as the text "[a b]"
        groups = set(str(raw).strip("[]").replace(",", " ").split())
    return groups, str(claims.get("cognito:username") or claims.get("username") or "")


def allowed(event, *roles):
    if not AUTH_REQUIRED:
        return True
    groups, _ = caller(event)
    return bool(groups & set(roles))


# --- public pages -------------------------------------------------------------

def get_index():
    try:
        html = INDEX_HTML.read_text(encoding="utf-8")
    except OSError:
        return response(404, {"error": "dashboard page is not packaged with this function"})
    return {
        "statusCode": 200,
        "headers": {"content-type": "text/html; charset=utf-8", "cache-control": "no-store"},
        "body": html,
    }


def get_config():
    """What the dashboard needs to sign users in. Nothing here is secret."""
    return response(200, {
        "authRequired": AUTH_REQUIRED,
        "region": COGNITO_REGION,
        "userPoolClientId": USER_POOL_CLIENT_ID,
    })


# --- reads ------------------------------------------------------------------

def get_inventory(params):
    store_id = params.get("store_id")
    if store_id:
        items = inventory.query(KeyConditionExpression=Key("store_id").eq(store_id))["Items"]
    else:
        items, kwargs = [], {}
        while True:  # small table; a scan is acceptable here
            page = inventory.scan(**kwargs)
            items += page["Items"]
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    items.sort(key=lambda i: (i["store_id"], i["product_id"]))
    return response(200, {"items": items})


def get_tasks(params):
    status = (params.get("status") or "OPEN").upper()
    items = tasks.query(
        IndexName="status-index",
        KeyConditionExpression=Key("status").eq(status),
        ScanIndexForward=False,
        Limit=100,
    )["Items"]
    return response(200, {"items": items})


def get_sales(params):
    store_id, product_id = params.get("store_id"), params.get("product_id")
    if not store_id or not product_id:
        return response(400, {"error": "store_id and product_id are required"})
    items = sales.query(
        KeyConditionExpression=Key("store_product").eq(f"{store_id}#{product_id}"),
        ScanIndexForward=False,
        Limit=50,
    )["Items"]
    return response(200, {"items": items})


def get_forecast(params):
    store_id, product_id = params.get("store_id"), params.get("product_id")
    if not store_id or not product_id:
        return response(400, {"error": "store_id and product_id are required"})
    today = datetime.now(timezone.utc).date().isoformat()
    items = forecast.query(
        KeyConditionExpression=Key("store_product").eq(f"{store_id}#{product_id}") & Key("date").gte(today),
        Limit=30,
    )["Items"]
    return response(200, {"items": items})


# --- task actions -----------------------------------------------------------

def restock_quantity(body, task):
    """Quantity for this step: the body overrides the approved quantity,
    which overrides the recommendation."""
    quantity = body.get("quantity", task.get("approved_qty", task.get("recommended_qty")))
    if isinstance(quantity, Decimal):
        quantity = int(quantity)
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
        return None
    return quantity


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def move_task(task_id, from_status, to_status, extra):
    """Change a task's status only if it is still in `from_status`.
    Returns False when someone else changed it first."""
    names = {"#s": "status"}
    values = {":from": from_status, ":to": to_status}
    sets = ["#s = :to"]
    for i, (field, value) in enumerate(extra.items()):
        names[f"#f{i}"] = field
        values[f":v{i}"] = value
        sets.append(f"#f{i} = :v{i}")
    try:
        tasks.update_item(
            Key={"task_id": task_id},
            UpdateExpression="SET " + ", ".join(sets),
            ConditionExpression="#s = :from",
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )
        return True
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
            return False
        raise


def approve_task(task_id, body, user):
    task = tasks.get_item(Key={"task_id": task_id}).get("Item")
    if not task:
        return response(404, {"error": "task not found"})
    if task["status"] != "OPEN":
        return response(409, {"error": "task is not waiting for approval"})
    quantity = restock_quantity(body, task)
    if quantity is None:
        return response(400, {"error": "quantity must be a positive integer"})
    if not move_task(task_id, "OPEN", "APPROVED",
                     {"approved_qty": quantity, "approved_at": now_iso(), "approved_by": user}):
        return response(409, {"error": "task is not waiting for approval"})
    return response(200, {"task_id": task_id, "status": "APPROVED", "quantity": quantity})


def reject_task(task_id, body, user):
    task = tasks.get_item(Key={"task_id": task_id}).get("Item")
    if not task:
        return response(404, {"error": "task not found"})
    if task["status"] != "OPEN":
        return response(409, {"error": "task is not waiting for approval"})
    reason = str(body.get("reason") or "")[:200]
    if not move_task(task_id, "OPEN", "REJECTED",
                     {"rejected_at": now_iso(), "rejected_by": user, "reject_reason": reason}):
        return response(409, {"error": "task is not waiting for approval"})
    # Snooze the product so the next sale does not raise the same alert again.
    try:
        inventory.update_item(
            Key={"store_id": task["store_id"], "product_id": task["product_id"]},
            UpdateExpression="SET alert_state = :snoozed, snooze_until = :until",
            ConditionExpression="alert_state = :low",
            ExpressionAttributeValues={":snoozed": "SNOOZED", ":low": "LOW",
                                       ":until": int(time.time()) + SNOOZE_SECONDS},
        )
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    return response(200, {"task_id": task_id, "status": "REJECTED", "snooze_seconds": SNOOZE_SECONDS})


def complete_task(task_id, body, user=""):
    task = tasks.get_item(Key={"task_id": task_id}).get("Item")
    if not task:
        return response(404, {"error": "task not found"})
    if task["status"] == "OPEN":
        return response(409, {"error": "task has not been approved by a manager yet"})
    if task["status"] != "APPROVED":
        return response(409, {"error": "task is already closed"})
    quantity = restock_quantity(body, task)
    if quantity is None:
        return response(400, {"error": "quantity must be a positive integer"})

    now = now_iso()
    # Publish first. The transaction id is derived from the task, so a retry
    # after a failure below cannot restock twice.
    restock = {
        "event_type": "restock",
        "transaction_id": f"restock-{task_id}",
        "store_id": task["store_id"],
        "product_id": task["product_id"],
        "quantity": quantity,
        "task_id": task_id,
        "timestamp": now,
    }
    sns.publish(
        TopicArn=TOPIC_ARN,
        Message=json.dumps(restock) + "\n",
        MessageAttributes={
            "event_type": {"DataType": "String", "StringValue": "restock"},
            "store_id": {"DataType": "String", "StringValue": task["store_id"]},
        },
    )
    move_task(task_id, "APPROVED", "DONE",
              {"completed_at": now, "received_qty": quantity, "completed_by": user})
    return response(200, {"task_id": task_id, "status": "DONE", "quantity": quantity})


TASK_ACTIONS = {
    "POST /tasks/{task_id}/approve": (approve_task, (MANAGERS,)),
    "POST /tasks/{task_id}/reject": (reject_task, (MANAGERS,)),
    "POST /tasks/{task_id}/complete": (complete_task, (WAREHOUSE, MANAGERS)),
}


def handler(event, context):
    route = event.get("routeKey", "")
    params = event.get("queryStringParameters") or {}
    try:
        if route == "GET /":
            return get_index()
        if route == "GET /config":
            return get_config()
        if route == "GET /inventory":
            return get_inventory(params)
        if route == "GET /tasks":
            return get_tasks(params)
        if route == "GET /sales":
            return get_sales(params)
        if route == "GET /forecast":
            return get_forecast(params)
        if route in TASK_ACTIONS:
            action, roles = TASK_ACTIONS[route]
            if not allowed(event, *roles):
                return response(403, {"error": "your role may not do this: needs " + " or ".join(roles)})
            try:
                body = json.loads(event.get("body") or "{}")
            except ValueError:
                return response(400, {"error": "body is not valid JSON"})
            if not isinstance(body, dict):
                return response(400, {"error": "body must be a JSON object"})
            return action(event["pathParameters"]["task_id"], body, caller(event)[1])
        return response(404, {"error": "route not found"})
    except Exception as exc:
        print(json.dumps({"level": "ERROR", "msg": str(exc), "route": route}))
        return response(500, {"error": "internal error"})
