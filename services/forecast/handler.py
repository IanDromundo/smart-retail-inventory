"""Nightly forecast job: the two steps that run around the SageMaker job.

A Step Functions workflow, started every evening by EventBridge, calls this
function twice:

  action "collect"  before training: saves today's sales to the history in S3,
                    measures how good yesterday's forecast was, and prepares the
                    SageMaker job's name and arguments.
  action "load"     after training: reads the predictions the job wrote to S3
                    and stores them where the dashboard can read them.

The model itself is trained by ml/nightly_train.py inside SageMaker.
"""
import json
import os
import time
from datetime import date, datetime, timedelta, timezone

import boto3

dynamodb = boto3.client("dynamodb")
s3 = boto3.client("s3")

DEMAND_TABLE = os.environ.get("DEMAND_TABLE", "demand")
FORECAST_TABLE = os.environ.get("FORECAST_TABLE", "forecast")
INVENTORY_TABLE = os.environ.get("INVENTORY_TABLE", "inventory")
HISTORY_BUCKET = os.environ.get("HISTORY_BUCKET", "")
JOB_PREFIX = os.environ.get("JOB_PREFIX", "sri-dev-forecast")

TRAIN_DIR = "/opt/ml/processing/input/train"
OUTPUT_DIR = "/opt/ml/processing/output"


def emit_metrics(values):
    """CloudWatch metrics through the log line (embedded metric format)."""
    print(json.dumps({
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": "SmartRetail",
                "Dimensions": [[]],
                "Metrics": [{"Name": name, "Unit": "Count"} for name in values],
            }],
        },
        **values,
    }))


def todays_sales(day):
    """[(store_id, product_id, units)] sold on `day`, from the demand counters."""
    rows, kwargs = [], {}
    while True:
        page = dynamodb.scan(
            TableName=DEMAND_TABLE,
            FilterExpression="#d = :day",
            ExpressionAttributeNames={"#d": "date"},
            ExpressionAttributeValues={":day": {"S": day}},
            **kwargs,
        )
        for item in page["Items"]:
            store_id, product_id = item["store_product"]["S"].split("#", 1)
            rows.append((store_id, product_id, int(float(item["quantity"]["N"]))))
        if "LastEvaluatedKey" not in page:
            break
        kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return sorted(rows)


def forecast_error(day, sales):
    """Average absolute error of the forecast made yesterday for today, over the
    products that have both a forecast and sales. None when there is nothing to compare."""
    errors = []
    for store_id, product_id, units in sales:
        item = dynamodb.get_item(
            TableName=FORECAST_TABLE,
            Key={"store_product": {"S": f"{store_id}#{product_id}"}, "date": {"S": day}},
        ).get("Item")
        if item and "p50" in item:
            errors.append(abs(units - float(item["p50"]["N"])))
    return round(sum(errors) / len(errors), 2) if errors else None


def collect(event):
    now = datetime.now(timezone.utc)
    day = event.get("date") or now.date().isoformat()
    target = (date.fromisoformat(day) + timedelta(days=1)).isoformat()

    sales = todays_sales(day)
    if sales:
        # One file per day: running the job twice on a day replaces the file,
        # it does not add the day twice.
        body = "date,store_id,product_id,units\n" + "".join(
            f"{day},{store_id},{product_id},{units}\n" for store_id, product_id, units in sales)
        s3.put_object(Bucket=HISTORY_BUCKET, Key=f"history/daily/dt={day}.csv",
                      Body=body.encode(), ContentType="text/csv")

    live_error = forecast_error(day, sales)
    if live_error is not None:
        emit_metrics({"LiveForecastMAE": live_error})

    job_name = f"{JOB_PREFIX}-{now.strftime('%Y%m%d-%H%M%S')}"
    result = {
        "date": day,
        "target_date": target,
        "products_with_sales": len(sales),
        "units_sold": sum(units for _, _, units in sales),
        "live_forecast_error": live_error,
        "job_name": job_name,
        "output_prefix": f"models/{job_name}",
        "output_s3_uri": f"s3://{HISTORY_BUCKET}/models/{job_name}",
        "container_arguments": ["--train", TRAIN_DIR, "--model-dir", OUTPUT_DIR, "--target-date", target],
    }
    print(json.dumps({"level": "INFO", "msg": "collected", **result}))
    return result


def read_json(key):
    return json.loads(s3.get_object(Bucket=HISTORY_BUCKET, Key=key)["Body"].read())


def load(event):
    prefix = event["output_prefix"]
    predictions = read_json(f"{prefix}/predictions.json")
    metrics = read_json(f"{prefix}/metrics.json")
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    stored = updated = 0
    for p in predictions:
        key = f'{p["store_id"]}#{p["product_id"]}'
        dynamodb.put_item(TableName=FORECAST_TABLE, Item={
            "store_product": {"S": key},
            "date": {"S": p["date"]},
            "p10": {"N": str(p["p10"])},
            "p50": {"N": str(p["units"])},
            "p90": {"N": str(p["p90"])},
            "high_demand_prob": {"N": str(p["high_demand_prob"])},
            "model": {"S": "linear + logistic regression"},
            "run_id": {"S": prefix.rsplit("/", 1)[-1]},
        })
        stored += 1
        try:
            # Only the forecast fields: reorder points and target stock stay as they are.
            dynamodb.update_item(
                TableName=INVENTORY_TABLE,
                Key={"store_id": {"S": p["store_id"]}, "product_id": {"S": p["product_id"]}},
                UpdateExpression=("SET forecast_daily = :fd, demand_p90 = :p90, high_demand_prob = :h, "
                                  "forecast_date = :d, forecast_updated_at = :now"),
                ConditionExpression="attribute_exists(stock)",
                ExpressionAttributeValues={
                    ":fd": {"N": str(p["units"])},
                    ":p90": {"N": str(p["p90"])},
                    ":h": {"N": str(p["high_demand_prob"])},
                    ":d": {"S": p["date"]},
                    ":now": {"S": now},
                },
            )
            updated += 1
        except dynamodb.exceptions.ConditionalCheckFailedException:
            pass  # a series in the history that is not in today's catalogue

    if metrics.get("evaluated_rows"):
        emit_metrics({"ForecastMAE": round(metrics["mae_model"], 3),
                      "BaselineMAE": round(metrics["mae_baseline"], 3)})
    result = {
        "target_date": metrics.get("target_date"),
        "forecasts_stored": stored,
        "products_updated": updated,
        "mae_model": metrics.get("mae_model"),
        "mae_baseline": metrics.get("mae_baseline"),
        "history_days": metrics.get("history_days"),
    }
    print(json.dumps({"level": "INFO", "msg": "forecast loaded", **result}))
    return result


def handler(event, context):
    action = (event or {}).get("action")
    if action == "collect":
        return collect(event)
    if action == "load":
        return load(event)
    raise ValueError(f"unknown action: {action!r}")
