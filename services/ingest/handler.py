"""POST /sales: validate a sale and publish it to the events topic."""
import hmac
import json
import os
import time
import uuid
from datetime import datetime, timezone

import boto3

sns = boto3.client("sns")
dynamodb = boto3.client("dynamodb")

TOPIC_ARN = os.environ.get("EVENTS_TOPIC_ARN", "")
INVENTORY_TABLE = os.environ.get("INVENTORY_TABLE", "")
MAX_QUANTITY = 1000
# Shared key for the tills (the simulator). Empty = no check, for local tests.
SALES_API_KEY = os.environ.get("SALES_API_KEY", "")


def authorised(event):
    """True when the request carries the sales API key (or no key is configured)."""
    if not SALES_API_KEY:
        return True
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    return hmac.compare_digest(str(headers.get("x-api-key", "")), SALES_API_KEY)


def validate_sale(body):
    """Return (sale, None) for a valid body or (None, error message)."""
    if not isinstance(body, dict):
        return None, "body must be a JSON object"
    for field in ("store_id", "product_id"):
        value = body.get(field)
        if not isinstance(value, str) or not value.strip():
            return None, f"{field} is required"
    quantity = body.get("quantity")
    if isinstance(quantity, bool) or not isinstance(quantity, int):
        return None, "quantity must be an integer"
    if quantity < 1 or quantity > MAX_QUANTITY:
        return None, f"quantity must be between 1 and {MAX_QUANTITY}"
    tx_id = body.get("transaction_id")
    if tx_id is not None and (not isinstance(tx_id, str) or not 8 <= len(tx_id) <= 64):
        return None, "transaction_id must be a string of 8 to 64 characters"
    return {
        "event_type": "sale",
        "transaction_id": tx_id or str(uuid.uuid4()),
        "store_id": body["store_id"].strip(),
        "product_id": body["product_id"].strip(),
        "quantity": quantity,
    }, None


def response(status, payload):
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload),
    }


def emit_metric(name, store_id):
    print(json.dumps({
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": "SmartRetail",
                "Dimensions": [["StoreId"]],
                "Metrics": [{"Name": name, "Unit": "Count"}],
            }],
        },
        "StoreId": store_id,
        name: 1,
    }))


def handler(event, context):
    if not authorised(event):
        return response(401, {"error": "missing or invalid x-api-key"})
    try:
        body = json.loads(event.get("body") or "")
    except (TypeError, ValueError):
        return response(400, {"error": "body is not valid JSON"})

    sale, error = validate_sale(body)
    if error:
        return response(400, {"error": error})

    item = dynamodb.get_item(
        TableName=INVENTORY_TABLE,
        Key={"store_id": {"S": sale["store_id"]}, "product_id": {"S": sale["product_id"]}},
        ProjectionExpression="price",
    ).get("Item")
    if not item:
        return response(404, {"error": "unknown store or product"})

    sale["unit_price"] = float(item.get("price", {}).get("N", "0"))
    sale["timestamp"] = datetime.now(timezone.utc).isoformat(timespec="milliseconds")

    sns.publish(
        TopicArn=TOPIC_ARN,
        Message=json.dumps(sale) + "\n",  # newline: Firehose writes JSON lines
        MessageAttributes={
            "event_type": {"DataType": "String", "StringValue": "sale"},
            "store_id": {"DataType": "String", "StringValue": sale["store_id"]},
        },
    )
    emit_metric("SalesReceived", sale["store_id"])
    return response(202, {"transaction_id": sale["transaction_id"], "status": "accepted"})
