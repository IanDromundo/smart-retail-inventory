"""Forecast pipeline: pure logic, the history generator, and a full run with
the naive model against an in-memory AWS. The SageMaker calls themselves are
not exercised here; they need a real account."""
import argparse
import gzip
import json
import random
from datetime import date, timedelta

import boto3
import pytest
from moto import mock_aws

from conftest import ROOT, load

forecast = load("ml/forecast.py", "forecast")
simulate = load("simulator/simulate.py", "simulate_bf")
shortage = load("services/shortage/handler.py", "shortage_fc")

CATALOG = json.loads((ROOT / "data" / "catalog.json").read_text())


def test_build_series_fills_missing_days_with_zero():
    rows = [("S01", "P001", "2026-01-01", 3), ("S01", "P001", "2026-01-01", 2),
            ("S01", "P001", "2026-01-04", 7), ("S02", "P001", "2026-01-03", "4")]
    series = forecast.build_series(rows)
    assert series["S01#P001"] == {"start": "2026-01-01", "target": [5, 0, 0, 7]}
    assert series["S02#P001"] == {"start": "2026-01-03", "target": [4, 0]}
    assert forecast.build_series([]) == {}


def test_deepar_lines_round_trip_with_predictions():
    series = {"b": {"start": "2026-01-01", "target": [1, 2]}, "a": {"start": "2026-01-02", "target": [3]}}
    lines = forecast.to_deepar_lines(series).splitlines()
    assert json.loads(lines[0]) == {"start": "2026-01-02 00:00:00", "target": [3]}  # sorted: a first
    output = "\n".join(json.dumps({"quantiles": {"0.1": [i], "0.5": [i + 1], "0.9": [i + 2]}}) for i in range(2))
    parsed = forecast.parse_predictions(output, sorted(series))
    assert parsed["a"]["0.5"] == [1] and parsed["b"]["0.9"] == [3]
    with pytest.raises(ValueError):
        forecast.parse_predictions(output, ["only-one"])


def test_seasonal_naive_repeats_last_week():
    target = list(range(1, 15))  # two weeks: 1..14
    prediction = forecast.seasonal_naive(target, horizon=9)
    assert prediction["0.5"] == [8, 9, 10, 11, 12, 13, 14, 8, 9]
    assert all(lo <= mid <= hi for lo, mid, hi in
               zip(prediction["0.1"], prediction["0.5"], prediction["0.9"]))
    assert forecast.seasonal_naive([4, 6], horizon=2)["0.5"] == [5.0, 5.0]


def test_mean_absolute_error():
    predictions = {"a": {"0.5": [10, 10]}, "b": {"0.5": [0, 4]}}
    assert forecast.mean_absolute_error(predictions, {"a": [12, 9], "b": [0, 0]}) == 1.75


def test_inventory_policy():
    quantiles = {"0.1": [8] * 14, "0.5": [10] * 14, "0.9": [15] * 14}
    policy = forecast.inventory_policy(quantiles, lead_time=2, review=7)
    # lead demand 20, safety 10 -> reorder at 30; cycle demand 90 + safety 10 -> target 100
    assert policy == {"reorder_point": 30, "target_stock": 100, "forecast_daily": 10, "demand_p90": 15}
    assert policy["target_stock"] > policy["reorder_point"]


def test_anomaly_rule_and_days_of_cover():
    assert shortage.is_unusual_demand(31, 20, factor=1.5)
    assert not shortage.is_unusual_demand(30, 20, factor=1.5)
    assert not shortage.is_unusual_demand(50, 0) and not shortage.is_unusual_demand(0, 20)
    assert shortage.days_of_cover(25, 10) == 2.5
    assert shortage.days_of_cover(25, 0) is None


def test_generated_history_has_weekly_pattern():
    rng = random.Random(7)
    store, product = CATALOG["stores"][0], CATALOG["products"][0]
    saturday, tuesday = date(2026, 6, 6), date(2026, 6, 2)
    assert saturday.weekday() == 5 and tuesday.weekday() == 1
    assert simulate.expected_demand(store, product, saturday) > 1.4 * simulate.expected_demand(store, product, tuesday)
    events = simulate.generate_day(CATALOG, saturday, rng)
    assert {e["event_type"] for e in events} == {"sale"}
    assert len({e["transaction_id"] for e in events}) == len(events)
    units = sum(e["quantity"] for e in events if e["store_id"] == "S01" and e["product_id"] == "P001")
    assert 0.7 < units / simulate.expected_demand(store, product, saturday) < 2.2  # promo days sell more


def test_full_run_with_naive_model(tmp_path):
    # 1. Generate 70 days of history exactly as the backfill command does.
    args = argparse.Namespace(days=70, end="2026-11-10", out=str(tmp_path), seed=1)
    simulate.run_backfill(args)
    files = sorted(tmp_path.rglob("*.jsonl.gz"))
    assert len(files) == 70
    first = json.loads(gzip.open(files[0], "rt").readline())
    assert first["timestamp"].startswith("2026-09-02")

    with mock_aws():
        s3 = boto3.client("s3", region_name="eu-north-1")
        s3.create_bucket(Bucket="lake", CreateBucketConfiguration={"LocationConstraint": "eu-north-1"})
        for path in files:
            s3.put_object(Bucket="lake", Key=str(path.relative_to(tmp_path)), Body=path.read_bytes())

        ddb = boto3.client("dynamodb", region_name="eu-north-1")
        for name, keys in (("inventory", ("store_id", "product_id")), ("forecast", ("store_product", "date"))):
            ddb.create_table(
                TableName=name, BillingMode="PAY_PER_REQUEST",
                KeySchema=[{"AttributeName": keys[0], "KeyType": "HASH"},
                           {"AttributeName": keys[1], "KeyType": "RANGE"}],
                AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in keys])
        for store in CATALOG["stores"]:
            for product in CATALOG["products"]:
                ddb.put_item(TableName="inventory", Item={
                    "store_id": {"S": store["store_id"]}, "product_id": {"S": product["product_id"]},
                    "stock": {"N": "100"}, "reorder_point": {"N": "1"}, "target_stock": {"N": "2"}})

        # 2. Run the pipeline end to end (naive model, reading S3 directly).
        run_args = argparse.Namespace(
            bucket="lake", model="naive", source="s3", run_id="test-run",
            inventory_table="inventory", forecast_table="forecast")
        metrics = forecast.run(run_args, {"s3": s3, "dynamodb": ddb})

        series_count = len(CATALOG["stores"]) * len(CATALOG["products"])
        assert metrics["series"] == series_count and metrics["inventory_items_updated"] == series_count
        assert metrics["baseline_mae"] > 0
        saved = json.loads(s3.get_object(Bucket="lake", Key="ml/test-run/metrics.json")["Body"].read())
        assert saved == metrics

        # 3. Forecast rows start the day after the history ends.
        rows = ddb.query(TableName="forecast", KeyConditionExpression="store_product = :k",
                         ExpressionAttributeValues={":k": {"S": "S01#P001"}})["Items"]
        assert [r["date"]["S"] for r in rows][0] == "2026-11-11" and len(rows) == forecast.HORIZON
        assert all(float(r["p10"]["N"]) <= float(r["p50"]["N"]) <= float(r["p90"]["N"]) for r in rows)

        # 4. Stock policy was derived from demand: the busy product in the big
        #    store gets a higher reorder point than the slow one in the small store.
        def policy(store_id, product_id):
            item = ddb.get_item(TableName="inventory", Key={
                "store_id": {"S": store_id}, "product_id": {"S": product_id}})["Item"]
            return {k: float(item[k]["N"]) for k in ("reorder_point", "target_stock", "forecast_daily", "demand_p90")}
        busy, slow = policy("S01", "P001"), policy("S05", "P011")
        assert busy["reorder_point"] > 5 * slow["reorder_point"]
        assert busy["target_stock"] > busy["reorder_point"]
        expected = 10 * 1.4 * 6  # popularity x store weight x scale
        assert 0.6 * expected < busy["forecast_daily"] < 1.6 * expected
