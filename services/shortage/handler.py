"""SQS consumer: detect shortages after each stock change.

Alerts fire on the transition into "LOW" only, so 100 sales below the reorder
point produce one alert and one restock task, not 100.
"""
import json
import os
import time
import uuid
from datetime import datetime, timezone

import boto3

dynamodb = boto3.client("dynamodb")
sns = boto3.client("sns")

INVENTORY_TABLE = os.environ.get("INVENTORY_TABLE", "")
TASKS_TABLE = os.environ.get("TASKS_TABLE", "")
ALERTS_TOPIC_ARN = os.environ.get("ALERTS_TOPIC_ARN", "")
# Demand is "unusual" when a day's sales exceed the forecast's 90th percentile
# by this factor. P90 alone would flag one normal day in ten.
ANOMALY_FACTOR = float(os.environ.get("ANOMALY_FACTOR", "1.5"))

OPEN_ALERT, CLEAR_ALERT, NO_ACTION = "open_alert", "clear_alert", "no_action"


def decide(stock, reorder_point, alert_state):
    """Pure decision: what to do given the current level and alert state."""
    if stock <= reorder_point and alert_state != "LOW":
        return OPEN_ALERT
    if stock > reorder_point and alert_state == "LOW":
        return CLEAR_ALERT
    return NO_ACTION


def recommended_quantity(stock, target_stock):
    """Order-up-to rule. Replaced by the demand forecast in phase 2."""
    return max(0, target_stock - stock)


def is_unusual_demand(sold_today, demand_p90, factor=None):
    """True when today's sales are well above what the forecast expected."""
    factor = ANOMALY_FACTOR if factor is None else factor
    if not sold_today or not demand_p90 or demand_p90 <= 0:
        return False
    return sold_today > demand_p90 * factor


def days_of_cover(stock, forecast_daily):
    """How many days the stock lasts at the forecast rate (None if unknown)."""
    if not forecast_daily or forecast_daily <= 0:
        return None
    return round(stock / forecast_daily, 1)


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


def open_alert(item, store_id, product_id, stock):
    task_id = str(uuid.uuid4())
    quantity = recommended_quantity(stock, int(item["target_stock"]["N"]))
    name = item.get("name", {}).get("S", product_id)
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        dynamodb.transact_write_items(TransactItems=[
            {"Update": {
                "TableName": INVENTORY_TABLE,
                "Key": {"store_id": {"S": store_id}, "product_id": {"S": product_id}},
                "UpdateExpression": "SET alert_state = :low",
                "ConditionExpression": "attribute_not_exists(alert_state) OR alert_state <> :low",
                "ExpressionAttributeValues": {":low": {"S": "LOW"}},
            }},
            {"Put": {
                "TableName": TASKS_TABLE,
                "Item": {
                    "task_id": {"S": task_id},
                    "status": {"S": "OPEN"},
                    "store_id": {"S": store_id},
                    "product_id": {"S": product_id},
                    "product_name": {"S": name},
                    "stock_at_alert": {"N": str(stock)},
                    "recommended_qty": {"N": str(quantity)},
                    "created_at": {"S": created_at},
                },
            }},
        ])
    except dynamodb.exceptions.TransactionCanceledException as exc:
        codes = [(r or {}).get("Code") for r in exc.response.get("CancellationReasons", [])]
        if codes and codes[0] == "ConditionalCheckFailed":
            return  # another invocation already opened the alert
        raise

    cover = days_of_cover(stock, float(item.get("forecast_daily", {}).get("N", "0")))
    cover_line = f"At the forecast demand this lasts about {cover} days.\n" if cover is not None else ""
    sns.publish(
        TopicArn=ALERTS_TOPIC_ARN,
        Subject=f"Low stock: {name} at {store_id}"[:100],
        Message=(f"{name} ({product_id}) at store {store_id} is down to {stock} units.\n"
                 f"{cover_line}Recommended restock: {quantity} units.\nTask: {task_id}"),
    )
    emit_metric("ShortageAlerts", store_id)
    print(json.dumps({"level": "INFO", "msg": "alert opened", "task_id": task_id,
                      "store_id": store_id, "product_id": product_id, "stock": stock}))


def clear_alert(store_id, product_id):
    try:
        dynamodb.update_item(
            TableName=INVENTORY_TABLE,
            Key={"store_id": {"S": store_id}, "product_id": {"S": product_id}},
            UpdateExpression="SET alert_state = :ok",
            ConditionExpression="alert_state = :low",
            ExpressionAttributeValues={":ok": {"S": "OK"}, ":low": {"S": "LOW"}},
        )
    except dynamodb.exceptions.ConditionalCheckFailedException:
        pass


def flag_unusual_demand(item, event):
    """Raise one "unusual demand" alert per product per day."""
    store_id, product_id, date = event["store_id"], event["product_id"], event["date"]
    sold = int(event["sold_today"])
    p90 = float(item["demand_p90"]["N"])
    try:
        dynamodb.update_item(
            TableName=INVENTORY_TABLE,
            Key={"store_id": {"S": store_id}, "product_id": {"S": product_id}},
            UpdateExpression="SET anomaly_date = :d, anomaly_sold = :s",
            ConditionExpression="attribute_not_exists(anomaly_date) OR anomaly_date <> :d",
            ExpressionAttributeValues={":d": {"S": date}, ":s": {"N": str(sold)}},
        )
    except dynamodb.exceptions.ConditionalCheckFailedException:
        return  # already flagged today
    name = item.get("name", {}).get("S", product_id)
    sns.publish(
        TopicArn=ALERTS_TOPIC_ARN,
        Subject=f"Unusual demand: {name} at {store_id}"[:100],
        Message=(f"{name} ({product_id}) at store {store_id} has sold {sold} units today.\n"
                 f"The forecast expected at most about {p90:.0f} (90th percentile)."),
    )
    emit_metric("DemandAnomalies", store_id)
    print(json.dumps({"level": "INFO", "msg": "unusual demand", "store_id": store_id,
                      "product_id": product_id, "sold_today": sold, "demand_p90": p90}))


def process(event):
    if event.get("event_type") != "stock_updated":
        return
    store_id, product_id = event["store_id"], event["product_id"]
    # Read the table instead of trusting the event: messages can arrive out of
    # order, the table always holds the latest level.
    item = dynamodb.get_item(
        TableName=INVENTORY_TABLE,
        Key={"store_id": {"S": store_id}, "product_id": {"S": product_id}},
        ConsistentRead=True,
    ).get("Item")
    if not item:
        return
    stock = int(item["stock"]["N"])
    action = decide(stock, int(item["reorder_point"]["N"]), item.get("alert_state", {}).get("S", "OK"))
    if action == OPEN_ALERT:
        open_alert(item, store_id, product_id, stock)
    elif action == CLEAR_ALERT:
        clear_alert(store_id, product_id)

    if "demand_p90" in item and "sold_today" in event and is_unusual_demand(
            int(event["sold_today"]), float(item["demand_p90"]["N"])):
        flag_unusual_demand(item, event)


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        try:
            process(json.loads(record["body"]))
        except Exception as exc:
            print(json.dumps({"level": "ERROR", "msg": str(exc), "message_id": record["messageId"]}))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
