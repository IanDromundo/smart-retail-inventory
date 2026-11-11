"""SQS consumer: apply sales and restocks to stock levels.

Guarantees:
- A message delivered twice changes stock once (idempotency record in the same transaction).
- Stock never goes below zero (conditional update); such sales are rejected.
- After every change a `stock_updated` event is published for the shortage check.
"""
import json
import os
import time
from datetime import datetime, timezone

import boto3

dynamodb = boto3.client("dynamodb")
sns = boto3.client("sns")

INVENTORY_TABLE = os.environ.get("INVENTORY_TABLE", "")
IDEMPOTENCY_TABLE = os.environ.get("IDEMPOTENCY_TABLE", "")
DEMAND_TABLE = os.environ.get("DEMAND_TABLE", "")
TOPIC_ARN = os.environ.get("EVENTS_TOPIC_ARN", "")
IDEMPOTENCY_TTL_SECONDS = 7 * 24 * 3600

APPLIED, DUPLICATE, REJECTED = "applied", "duplicate", "rejected"


def classify_cancellation(reasons):
    """Map TransactWriteItems cancellation reasons to an outcome.

    reasons[0] belongs to the idempotency Put, reasons[1] to the stock Update.
    Returns DUPLICATE, REJECTED, or None when the failure should be retried.
    """
    codes = [(r or {}).get("Code", "None") for r in reasons]
    if len(codes) > 0 and codes[0] == "ConditionalCheckFailed":
        return DUPLICATE
    if len(codes) > 1 and codes[1] == "ConditionalCheckFailed":
        return REJECTED
    return None


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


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


def publish(event):
    sns.publish(
        TopicArn=TOPIC_ARN,
        Message=json.dumps(event) + "\n",
        MessageAttributes={
            "event_type": {"DataType": "String", "StringValue": event["event_type"]},
            "store_id": {"DataType": "String", "StringValue": event["store_id"]},
        },
    )


def idempotency_put(tx_id):
    return {
        "Put": {
            "TableName": IDEMPOTENCY_TABLE,
            "Item": {
                "id": {"S": f"inventory#{tx_id}"},
                "expires_at": {"N": str(int(time.time()) + IDEMPOTENCY_TTL_SECONDS)},
            },
            "ConditionExpression": "attribute_not_exists(id)",
        }
    }


def apply_change(event):
    """Apply one sale or restock. Returns APPLIED, DUPLICATE or REJECTED."""
    key = {"store_id": {"S": event["store_id"]}, "product_id": {"S": event["product_id"]}}
    qty = {":q": {"N": str(int(event["quantity"]))}}

    if event["event_type"] == "sale":
        update = {
            "TableName": INVENTORY_TABLE,
            "Key": key,
            "UpdateExpression": "SET stock = stock - :q",
            "ConditionExpression": "attribute_exists(stock) AND stock >= :q",
            "ExpressionAttributeValues": qty,
        }
    else:  # restock
        update = {
            "TableName": INVENTORY_TABLE,
            "Key": key,
            "UpdateExpression": "SET stock = stock + :q",
            "ConditionExpression": "attribute_exists(stock)",
            "ExpressionAttributeValues": qty,
        }

    items = [idempotency_put(event["transaction_id"]), {"Update": update}]
    if event["event_type"] == "sale":
        # Running total of units sold per product per day, used to spot
        # unusual demand. Same transaction, so it is counted exactly once.
        items.append({"Update": {
            "TableName": DEMAND_TABLE,
            "Key": demand_key(event),
            "UpdateExpression": "ADD quantity :q",
            "ExpressionAttributeValues": qty,
        }})

    try:
        dynamodb.transact_write_items(TransactItems=items)
        return APPLIED
    except dynamodb.exceptions.TransactionCanceledException as exc:
        outcome = classify_cancellation(exc.response.get("CancellationReasons", []))
        if outcome is None:
            raise
        return outcome


def demand_key(event):
    return {
        "store_product": {"S": f'{event["store_id"]}#{event["product_id"]}'},
        "date": {"S": event["timestamp"][:10]},
    }


def sold_today(event):
    item = dynamodb.get_item(
        TableName=DEMAND_TABLE, Key=demand_key(event), ConsistentRead=True
    ).get("Item")
    return int(item["quantity"]["N"]) if item else 0


def current_stock(event):
    item = dynamodb.get_item(
        TableName=INVENTORY_TABLE,
        Key={"store_id": {"S": event["store_id"]}, "product_id": {"S": event["product_id"]}},
        ConsistentRead=True,
        ProjectionExpression="stock",
    ).get("Item")
    return int(item["stock"]["N"]) if item else None


def process(event):
    if event.get("event_type") not in ("sale", "restock"):
        print(json.dumps({"level": "WARN", "msg": "ignored event type", "event": event}))
        return

    outcome = apply_change(event)
    log = {"level": "INFO", "outcome": outcome, "transaction_id": event["transaction_id"],
           "event_type": event["event_type"], "store_id": event["store_id"],
           "product_id": event["product_id"], "quantity": event["quantity"]}

    if outcome == REJECTED:
        # Not enough stock (or unknown product). Record it so the reject is not
        # re-evaluated on redelivery, then tell the history consumer.
        try:
            dynamodb.transact_write_items(TransactItems=[idempotency_put(event["transaction_id"])])
        except dynamodb.exceptions.TransactionCanceledException:
            pass
        publish({**event, "event_type": "sale_rejected", "reason": "insufficient_stock"})
        emit_metric("SalesRejected", event["store_id"])
        print(json.dumps(log))
        return

    # APPLIED, or DUPLICATE (re-publish in case the first attempt failed after
    # the write; stock_updated is a level, so repeating it is harmless).
    stock = current_stock(event)
    if stock is not None:
        update = {
            "event_type": "stock_updated",
            "store_id": event["store_id"],
            "product_id": event["product_id"],
            "stock": stock,
            "cause": event["event_type"],
            "transaction_id": event["transaction_id"],
            "timestamp": now_iso(),
        }
        if event["event_type"] == "sale":
            update["sold_today"] = sold_today(event)
            update["date"] = event["timestamp"][:10]
        publish(update)
    if outcome == APPLIED and event["event_type"] == "sale":
        emit_metric("SalesAccepted", event["store_id"])
    log["stock"] = stock
    print(json.dumps(log))


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        try:
            process(json.loads(record["body"]))
        except Exception as exc:  # report only this message as failed
            print(json.dumps({"level": "ERROR", "msg": str(exc), "message_id": record["messageId"]}))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
