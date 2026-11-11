"""SQS consumer: store every sale (accepted or rejected) as a history record."""
import json
import os

import boto3

dynamodb = boto3.client("dynamodb")
SALES_TABLE = os.environ.get("SALES_TABLE", "")


def to_item(event):
    """Build the DynamoDB item. The key is derived from the event, so writing
    the same message twice produces the same item (idempotent)."""
    status = "REJECTED" if event["event_type"] == "sale_rejected" else "RECEIVED"
    return {
        "store_product": {"S": f'{event["store_id"]}#{event["product_id"]}'},
        "sort_key": {"S": f'{event["timestamp"]}#{event["transaction_id"]}#{status}'},
        "transaction_id": {"S": event["transaction_id"]},
        "store_id": {"S": event["store_id"]},
        "product_id": {"S": event["product_id"]},
        "quantity": {"N": str(int(event["quantity"]))},
        "unit_price": {"N": str(event.get("unit_price", 0))},
        "timestamp": {"S": event["timestamp"]},
        "status": {"S": status},
    }


def process(event):
    if event.get("event_type") not in ("sale", "sale_rejected"):
        return
    dynamodb.put_item(TableName=SALES_TABLE, Item=to_item(event))


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        try:
            process(json.loads(record["body"]))
        except Exception as exc:
            print(json.dumps({"level": "ERROR", "msg": str(exc), "message_id": record["messageId"]}))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
