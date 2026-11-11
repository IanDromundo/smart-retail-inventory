"""Dashboard API: read inventory, tasks and sales; complete restock tasks."""
import json
import os
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

resource = boto3.resource("dynamodb")
sns = boto3.client("sns")

inventory = resource.Table(os.environ.get("INVENTORY_TABLE", "inventory"))
tasks = resource.Table(os.environ.get("TASKS_TABLE", "tasks"))
sales = resource.Table(os.environ.get("SALES_TABLE", "sales"))
forecast = resource.Table(os.environ.get("FORECAST_TABLE", "forecast"))
TOPIC_ARN = os.environ.get("EVENTS_TOPIC_ARN", "")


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


def restock_quantity(body, task):
    """Quantity received: the body overrides the recommendation."""
    quantity = body.get("quantity", task.get("recommended_qty"))
    if isinstance(quantity, Decimal):
        quantity = int(quantity)
    if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
        return None
    return quantity


def complete_task(task_id, body):
    task = tasks.get_item(Key={"task_id": task_id}).get("Item")
    if not task:
        return response(404, {"error": "task not found"})
    if task["status"] != "OPEN":
        return response(409, {"error": "task is already completed"})
    quantity = restock_quantity(body, task)
    if quantity is None:
        return response(400, {"error": "quantity must be a positive integer"})

    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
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
    tasks.update_item(
        Key={"task_id": task_id},
        UpdateExpression="SET #s = :done, completed_at = :now, received_qty = :q",
        ExpressionAttributeNames={"#s": "status"},
        ExpressionAttributeValues={":done": "DONE", ":now": now, ":q": quantity},
    )
    return response(200, {"task_id": task_id, "status": "DONE", "quantity": quantity})


def handler(event, context):
    route = event.get("routeKey", "")
    params = event.get("queryStringParameters") or {}
    try:
        if route == "GET /inventory":
            return get_inventory(params)
        if route == "GET /tasks":
            return get_tasks(params)
        if route == "GET /sales":
            return get_sales(params)
        if route == "GET /forecast":
            return get_forecast(params)
        if route == "POST /tasks/{task_id}/complete":
            try:
                body = json.loads(event.get("body") or "{}")
            except ValueError:
                return response(400, {"error": "body is not valid JSON"})
            if not isinstance(body, dict):
                return response(400, {"error": "body must be a JSON object"})
            return complete_task(event["pathParameters"]["task_id"], body)
        return response(404, {"error": "route not found"})
    except Exception as exc:
        print(json.dumps({"level": "ERROR", "msg": str(exc), "route": route}))
        return response(500, {"error": "internal error"})
