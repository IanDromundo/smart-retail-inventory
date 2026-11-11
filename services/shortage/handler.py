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
# Without a forecast: unusual when more than this share of a full shelf
# (target_stock) is sold in one day. 0 switches the rule off.
SPIKE_SHARE = float(os.environ.get("SPIKE_SHARE", "0.5"))

OPEN_ALERT, CLEAR_ALERT, NO_ACTION = "open_alert", "clear_alert", "no_action"


def decide(stock, reorder_point, alert_state, snoozed=False):
    """Pure decision: what to do given the current level and alert state.

    A manager who rejects a restock task snoozes the product: no new alert is
    opened until the snooze ends or the stock recovers.
    """
    if stock <= reorder_point and alert_state != "LOW":
        return NO_ACTION if snoozed else OPEN_ALERT
    if stock > reorder_point and alert_state in ("LOW", "SNOOZED"):
        return CLEAR_ALERT
    return NO_ACTION


def is_snoozed(item, now=None):
    if item.get("alert_state", {}).get("S") != "SNOOZED":
        return False
    until = float(item.get("snooze_until", {}).get("N", "0"))
    return (time.time() if now is None else now) < until


def recommended_quantity(stock, target_stock):
    """Order-up-to rule. Replaced by the demand forecast in phase 2."""
    return max(0, target_stock - stock)


def is_unusual_demand(sold_today, demand_p90, factor=None):
    """True when today's sales are well above what the forecast expected."""
    factor = ANOMALY_FACTOR if factor is None else factor
    if not sold_today or not demand_p90 or demand_p90 <= 0:
        return False
    return sold_today > demand_p90 * factor


def unusual_threshold(item):
    """(units, basis): sales in one day above `units` count as unusual demand.

    With a forecast the basis is its 90th percentile; without one, a share of
    the full shelf, so the alert also works before any forecast has run.
    """
    p90 = float(item.get("demand_p90", {}).get("N", "0"))
    if p90 > 0:
        return p90 * ANOMALY_FACTOR, "forecast"
    target = float(item.get("target_stock", {}).get("N", "0"))
    if target > 0 and SPIKE_SHARE > 0:
        return target * SPIKE_SHARE, "shelf"
    return None, None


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
            UpdateExpression="SET alert_state = :ok REMOVE snooze_until",
            ConditionExpression="alert_state IN (:low, :snoozed)",
            ExpressionAttributeValues={":ok": {"S": "OK"}, ":low": {"S": "LOW"},
                                       ":snoozed": {"S": "SNOOZED"}},
        )
    except dynamodb.exceptions.ConditionalCheckFailedException:
        pass


def flag_unusual_demand(item, event, threshold, basis):
    """Raise one "unusual demand" alert per product per day."""
    store_id, product_id, date = event["store_id"], event["product_id"], event["date"]
    sold = int(event["sold_today"])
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
                 + unusual_reason(item, basis)),
    )
    emit_metric("DemandAnomalies", store_id)
    print(json.dumps({"level": "INFO", "msg": "unusual demand", "store_id": store_id,
                      "product_id": product_id, "sold_today": sold,
                      "threshold": threshold, "basis": basis}))


def unusual_reason(item, basis):
    if basis == "forecast":
        p90 = float(item["demand_p90"]["N"])
        return f"The forecast expected at most about {p90:.0f} (90th percentile)."
    target = int(float(item["target_stock"]["N"]))
    return (f"That is more than {SPIKE_SHARE:.0%} of a full shelf ({target} units) in one day. "
            "No forecast is available yet, so this simple rule applies.")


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
    action = decide(stock, int(item["reorder_point"]["N"]), item.get("alert_state", {}).get("S", "OK"),
                    snoozed=is_snoozed(item))
    if action == OPEN_ALERT:
        open_alert(item, store_id, product_id, stock)
    elif action == CLEAR_ALERT:
        clear_alert(store_id, product_id)

    if "sold_today" in event:
        threshold, basis = unusual_threshold(item)
        if threshold is not None and int(event["sold_today"]) > threshold:
            flag_unusual_demand(item, event, threshold, basis)


def handler(event, context):
    failures = []
    for record in event.get("Records", []):
        try:
            process(json.loads(record["body"]))
        except Exception as exc:
            print(json.dumps({"level": "ERROR", "msg": str(exc), "message_id": record["messageId"]}))
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
