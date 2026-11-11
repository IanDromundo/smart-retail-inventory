#!/usr/bin/env python3
"""Demand forecast pipeline.

  1. Read daily demand per store and product from the data lake (Athena, or
     straight from the raw S3 files).
  2. Train SageMaker DeepAR and forecast the next 14 days with P10/P50/P90
     (or use a seasonal-naive forecast with --model naive: no SageMaker needed).
  3. Score the model against the naive baseline on the last 14 days.
  4. Write forecasts to DynamoDB and set each product's reorder point and
     target stock from them. The shortage Lambda picks these up automatically.

  python3 ml/forecast.py --bucket sri-dev-lake-<ACCOUNT> --role-arn <sagemaker_role_arn>
  python3 ml/forecast.py --bucket sri-dev-lake-<ACCOUNT> --model naive --source s3
"""
import argparse
import csv
import gzip
import io
import json
import math
import statistics
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

HORIZON = 14          # days forecast
CONTEXT = 28          # days of history DeepAR looks at per prediction
LEAD_TIME_DAYS = 2    # days between ordering and receiving stock
REVIEW_DAYS = 7       # how often stock is reviewed
QUANTILES = ("0.1", "0.5", "0.9")

# DeepAR container per region (from sagemaker.image_uris.retrieve("forecasting-deepar", region)).
DEEPAR_IMAGES = {
    "eu-north-1": "669576153137.dkr.ecr.eu-north-1.amazonaws.com/forecasting-deepar:1",
}


# ---------------------------------------------------------------------------
# Pure logic (unit tested)
# ---------------------------------------------------------------------------

def build_series(rows, end=None):
    """rows: iterable of (store_id, product_id, 'YYYY-MM-DD', quantity).

    Returns {"S01#P001": {"start": "YYYY-MM-DD", "target": [..]}} with one value
    per day up to `end` (default: the last day seen). Days with no sales are 0.
    """
    daily = defaultdict(lambda: defaultdict(int))
    for store_id, product_id, day, quantity in rows:
        daily[f"{store_id}#{product_id}"][day] += int(quantity)
    if not daily:
        return {}
    last = end or max(max(days) for days in daily.values())
    last_date = date.fromisoformat(last)
    series = {}
    for key, days in sorted(daily.items()):
        first_date = date.fromisoformat(min(days))
        length = (last_date - first_date).days + 1
        if length < 1:
            continue
        target = [days.get((first_date + timedelta(d)).isoformat(), 0) for d in range(length)]
        series[key] = {"start": first_date.isoformat(), "target": target}
    return series


def truncate(series, days):
    """Drop the last `days` values of every series (the holdout window)."""
    return {k: {"start": v["start"], "target": v["target"][:-days]} for k, v in series.items()}


def to_deepar_lines(series):
    """JSON Lines in the format DeepAR expects, in a stable key order."""
    return "\n".join(
        json.dumps({"start": f'{v["start"]} 00:00:00', "target": v["target"]})
        for _, v in sorted(series.items())
    ) + "\n"


def parse_predictions(text, keys):
    """Batch transform output (one JSON object per line) -> {key: {quantile: [..]}}."""
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) != len(keys):
        raise ValueError(f"expected {len(keys)} predictions, got {len(lines)}")
    return {key: json.loads(line)["quantiles"] for key, line in zip(keys, lines)}


def seasonal_naive(target, horizon=HORIZON):
    """Baseline: each day repeats the same weekday of the last week.

    The spread comes from how much demand changed week over week in the past.
    """
    if len(target) < 7:
        level = statistics.fmean(target) if target else 0.0
        p50 = [level] * horizon
        spread = 0.0
    else:
        p50 = [float(target[-7 + (h % 7)]) for h in range(horizon)]
        diffs = [target[i] - target[i - 7] for i in range(7, len(target))]
        spread = statistics.pstdev(diffs) if len(diffs) > 1 else 0.0
    return {
        "0.1": [max(0.0, v - 1.28 * spread) for v in p50],
        "0.5": p50,
        "0.9": [v + 1.28 * spread for v in p50],
    }


def mean_absolute_error(predictions, actuals):
    """Average |P50 - actual| over all series and days."""
    errors = [abs(p - a)
              for key, actual in actuals.items()
              for p, a in zip(predictions[key]["0.5"], actual)]
    return statistics.fmean(errors) if errors else float("nan")


def inventory_policy(quantiles, lead_time=LEAD_TIME_DAYS, review=REVIEW_DAYS):
    """Turn a forecast into stock levels.

    reorder point = P90 demand during the lead time (expected demand + safety stock)
    target stock  = expected demand over lead time + review period, plus safety stock
    """
    p50, p90 = quantiles["0.5"], quantiles["0.9"]
    lead_demand = sum(p50[:lead_time])
    safety_stock = max(0.0, sum(p90[:lead_time]) - lead_demand)
    cycle_demand = sum(p50[:lead_time + review])
    week = p50[:7]
    return {
        "reorder_point": max(1, math.ceil(lead_demand + safety_stock)),
        "target_stock": max(2, math.ceil(cycle_demand + safety_stock)),
        "forecast_daily": round(statistics.fmean(week), 2) if week else 0.0,
        "demand_p90": round(max(p90[:7]), 2) if p90 else 0.0,
    }


# ---------------------------------------------------------------------------
# AWS plumbing
# ---------------------------------------------------------------------------

def read_rows_from_s3(s3, bucket, prefix="raw/sales/"):
    """Read every raw sales file and yield (store, product, day, quantity)."""
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            body = s3.get_object(Bucket=bucket, Key=obj["Key"])["Body"].read()
            if obj["Key"].endswith(".gz"):
                body = gzip.decompress(body)
            for line in body.decode().splitlines():
                if not line.strip():
                    continue
                event = json.loads(line)
                if event.get("event_type") == "sale":
                    yield (event["store_id"], event["product_id"],
                           event["timestamp"][:10], event["quantity"])


def read_rows_from_athena(athena, s3, database, workgroup):
    """Let Athena aggregate the lake to daily demand."""
    query = ("SELECT store_id, product_id, substr(\"timestamp\", 1, 10) AS day, "
             "SUM(quantity) AS quantity FROM sales_raw WHERE event_type = 'sale' "
             "GROUP BY 1, 2, 3")
    qid = athena.start_query_execution(
        QueryString=query, QueryExecutionContext={"Database": database}, WorkGroup=workgroup,
    )["QueryExecutionId"]
    while True:
        execution = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        state = execution["Status"]["State"]
        if state == "SUCCEEDED":
            break
        if state in ("FAILED", "CANCELLED"):
            raise RuntimeError(f'Athena query {state}: {execution["Status"].get("StateChangeReason")}')
        time.sleep(2)
    bucket, key = execution["ResultConfiguration"]["OutputLocation"][5:].split("/", 1)
    text = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode()
    for row in csv.DictReader(io.StringIO(text)):
        yield row["store_id"], row["product_id"], row["day"], row["quantity"]


def run_deepar(sagemaker, s3, bucket, role_arn, image, train_series, predict_series,
               instance_type, run_id):
    """Train on train_series, then forecast every series in predict_series."""
    base = f"ml/{run_id}"
    s3.put_object(Bucket=bucket, Key=f"{base}/train/train.json",
                  Body=to_deepar_lines(train_series).encode())
    s3.put_object(Bucket=bucket, Key=f"{base}/input/series.json",
                  Body=to_deepar_lines(predict_series).encode())

    job = f"sri-deepar-{run_id}"
    print(f"training job {job} ...")
    sagemaker.create_training_job(
        TrainingJobName=job,
        AlgorithmSpecification={"TrainingImage": image, "TrainingInputMode": "File"},
        RoleArn=role_arn,
        InputDataConfig=[{
            "ChannelName": "train",
            "ContentType": "json",
            "DataSource": {"S3DataSource": {
                "S3DataType": "S3Prefix",
                "S3Uri": f"s3://{bucket}/{base}/train/",
                "S3DataDistributionType": "FullyReplicated"}},
        }],
        OutputDataConfig={"S3OutputPath": f"s3://{bucket}/{base}/model/"},
        ResourceConfig={"InstanceType": instance_type, "InstanceCount": 1, "VolumeSizeInGB": 5},
        StoppingCondition={"MaxRuntimeInSeconds": 3600},
        HyperParameters={
            "time_freq": "D",
            "context_length": str(CONTEXT),
            "prediction_length": str(HORIZON),
            "epochs": "60",
            "early_stopping_patience": "10",
            "likelihood": "negative-binomial",  # demand is a non-negative count
        },
    )
    sagemaker.get_waiter("training_job_completed_or_stopped").wait(
        TrainingJobName=job, WaiterConfig={"Delay": 30, "MaxAttempts": 120})
    description = sagemaker.describe_training_job(TrainingJobName=job)
    if description["TrainingJobStatus"] != "Completed":
        raise RuntimeError(f'training {description["TrainingJobStatus"]}: '
                           f'{description.get("FailureReason")}')

    sagemaker.create_model(
        ModelName=job, ExecutionRoleArn=role_arn,
        PrimaryContainer={"Image": image,
                          "ModelDataUrl": description["ModelArtifacts"]["S3ModelArtifacts"]},
    )
    print(f"batch transform {job} ...")
    sagemaker.create_transform_job(
        TransformJobName=job, ModelName=job, BatchStrategy="SingleRecord",
        Environment={"DEEPAR_INFERENCE_CONFIG": json.dumps({
            "num_samples": 100, "output_types": ["quantiles"], "quantiles": list(QUANTILES)})},
        TransformInput={
            "DataSource": {"S3DataSource": {
                "S3DataType": "S3Prefix", "S3Uri": f"s3://{bucket}/{base}/input/series.json"}},
            "ContentType": "application/jsonlines", "SplitType": "Line"},
        TransformOutput={"S3OutputPath": f"s3://{bucket}/{base}/output/",
                         "AssembleWith": "Line", "Accept": "application/jsonlines"},
        TransformResources={"InstanceType": instance_type, "InstanceCount": 1},
    )
    sagemaker.get_waiter("transform_job_completed_or_stopped").wait(
        TransformJobName=job, WaiterConfig={"Delay": 30, "MaxAttempts": 120})
    transform = sagemaker.describe_transform_job(TransformJobName=job)
    if transform["TransformJobStatus"] != "Completed":
        raise RuntimeError(f'transform {transform["TransformJobStatus"]}: '
                           f'{transform.get("FailureReason")}')
    output = s3.get_object(Bucket=bucket, Key=f"{base}/output/series.json.out")["Body"].read()
    return parse_predictions(output.decode(), sorted(predict_series))


def write_results(dynamodb, inventory_table, forecast_table, forecasts, series, run_id):
    """Store the forecast and update each product's stock policy."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    updated = 0
    for key, quantiles in forecasts.items():
        store_id, product_id = key.split("#")
        first_day = date.fromisoformat(series[key]["start"]) + timedelta(len(series[key]["target"]))
        for offset in range(len(quantiles["0.5"])):
            dynamodb.put_item(TableName=forecast_table, Item={
                "store_product": {"S": key},
                "date": {"S": (first_day + timedelta(offset)).isoformat()},
                "p10": {"N": str(round(quantiles["0.1"][offset], 2))},
                "p50": {"N": str(round(quantiles["0.5"][offset], 2))},
                "p90": {"N": str(round(quantiles["0.9"][offset], 2))},
                "run_id": {"S": run_id},
            })
        policy = inventory_policy(quantiles)
        try:
            dynamodb.update_item(
                TableName=inventory_table,
                Key={"store_id": {"S": store_id}, "product_id": {"S": product_id}},
                UpdateExpression=("SET reorder_point = :rp, target_stock = :ts, "
                                  "forecast_daily = :fd, demand_p90 = :p90, forecast_updated_at = :now"),
                ConditionExpression="attribute_exists(stock)",
                ExpressionAttributeValues={
                    ":rp": {"N": str(policy["reorder_point"])},
                    ":ts": {"N": str(policy["target_stock"])},
                    ":fd": {"N": str(policy["forecast_daily"])},
                    ":p90": {"N": str(policy["demand_p90"])},
                    ":now": {"S": now},
                },
            )
            updated += 1
        except dynamodb.exceptions.ConditionalCheckFailedException:
            print(f"  skipped {key}: not in the inventory table")
    return updated


def run(args, clients):
    """clients: dict with s3, dynamodb, and (when needed) athena, sagemaker, cloudwatch."""
    run_id = args.run_id or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    if args.source == "athena":
        rows = read_rows_from_athena(clients["athena"], clients["s3"], args.database, args.workgroup)
    else:
        rows = read_rows_from_s3(clients["s3"], args.bucket)
    series = {k: v for k, v in build_series(rows).items() if len(v["target"]) >= CONTEXT + 2 * HORIZON}
    if not series:
        raise SystemExit(f"no series with at least {CONTEXT + 2 * HORIZON} days of history; run the backfill first")
    print(f"{len(series)} series, {min(len(v['target']) for v in series.values())}+ days each")

    holdout = truncate(series, HORIZON)
    actuals = {k: v["target"][-HORIZON:] for k, v in series.items()}
    naive_holdout = {k: seasonal_naive(v["target"]) for k, v in holdout.items()}
    baseline_mae = mean_absolute_error(naive_holdout, actuals)

    if args.model == "naive":
        model_mae = baseline_mae
        forecasts = {k: seasonal_naive(v["target"]) for k, v in series.items()}
    else:
        # One transform job scores the holdout and produces the live forecast:
        # "<key>|holdout" lines end 14 days early, "<key>|live" lines use everything.
        combined = {f"{k}|holdout": v for k, v in holdout.items()}
        combined.update({f"{k}|live": v for k, v in series.items()})
        predictions = run_deepar(clients["sagemaker"], clients["s3"], args.bucket, args.role_arn,
                                 args.image, holdout, combined, args.instance_type, run_id)
        model_mae = mean_absolute_error(
            {k: predictions[f"{k}|holdout"] for k in series}, actuals)
        forecasts = {k: predictions[f"{k}|live"] for k in series}

    updated = write_results(clients["dynamodb"], args.inventory_table, args.forecast_table,
                            forecasts, series, run_id)
    metrics = {"run_id": run_id, "model": args.model, "series": len(series),
               "model_mae": round(model_mae, 3), "baseline_mae": round(baseline_mae, 3),
               "improvement_pct": round(100 * (1 - model_mae / baseline_mae), 1) if baseline_mae else 0.0,
               "inventory_items_updated": updated}
    clients["s3"].put_object(Bucket=args.bucket, Key=f"ml/{run_id}/metrics.json",
                             Body=json.dumps(metrics, indent=2).encode())
    if clients.get("cloudwatch"):
        clients["cloudwatch"].put_metric_data(Namespace="SmartRetail", MetricData=[
            {"MetricName": "ForecastMAE", "Value": model_mae, "Unit": "Count"},
            {"MetricName": "BaselineMAE", "Value": baseline_mae, "Unit": "Count"},
        ])
    print(json.dumps(metrics, indent=2))
    return metrics


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bucket", required=True, help="data lake bucket")
    parser.add_argument("--region", default="eu-north-1")
    parser.add_argument("--model", choices=["deepar", "naive"], default="deepar")
    parser.add_argument("--source", choices=["athena", "s3"], default="athena")
    parser.add_argument("--role-arn", help="SageMaker execution role (terraform output sagemaker_role_arn)")
    parser.add_argument("--image", help="DeepAR container image; default depends on the region")
    parser.add_argument("--instance-type", default="ml.m5.large")
    parser.add_argument("--database", default="sri_dev_lake")
    parser.add_argument("--workgroup", default="sri-dev")
    parser.add_argument("--inventory-table", default="sri-dev-inventory")
    parser.add_argument("--forecast-table", default="sri-dev-forecast")
    parser.add_argument("--run-id")
    args = parser.parse_args(argv)

    if args.model == "deepar":
        args.image = args.image or DEEPAR_IMAGES.get(args.region)
        if not args.role_arn or not args.image:
            parser.error("--model deepar needs --role-arn (and --image outside eu-north-1)")

    import boto3
    session = boto3.Session(region_name=args.region)
    clients = {name: session.client(name)
               for name in ("s3", "dynamodb", "athena", "sagemaker", "cloudwatch")}
    run(args, clients)


if __name__ == "__main__":
    main()
