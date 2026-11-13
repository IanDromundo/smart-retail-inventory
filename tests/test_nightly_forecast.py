"""Nightly forecast: the model script, the history builder and the Lambda steps."""
import json
import random
from datetime import date, timedelta

import boto3
import pandas as pd
import pytest
from moto import mock_aws

from conftest import load

train = load("ml/nightly_train.py", "nightly_train")
prepare = load("ml/prepare_history.py", "prepare_history")

REGION = "eu-north-1"
WEEKDAY_FACTOR = [0.8, 0.8, 0.9, 1.0, 1.2, 1.6, 1.1]  # Monday..Sunday


def make_history(days=120, end=date(2026, 11, 12), series=(("S01", "P001", 50), ("S01", "P005", 8), ("S02", "P001", 30))):
    rng = random.Random(7)
    rows = []
    for store_id, product_id, level in series:
        for offset in range(days):
            day = end - timedelta(days=days - 1 - offset)
            units = level * WEEKDAY_FACTOR[day.weekday()] * rng.uniform(0.9, 1.1)
            rows.append({"date": day, "store_id": store_id, "product_id": product_id, "units": round(units)})
    return pd.DataFrame(rows)


# --- the model -----------------------------------------------------------------

def test_model_predicts_every_series_with_sane_values():
    history = make_history()
    predictions, metrics = train.train_and_predict(history, date(2026, 11, 13))
    assert len(predictions) == 3 and metrics["series_predicted"] == 3
    for p in predictions:
        assert p["date"] == "2026-11-13"
        assert 0 <= p["p10"] <= p["units"] <= p["p90"]
        assert 0.0 <= p["high_demand_prob"] <= 1.0
    assert metrics["logistic_trained"] and metrics["history_last_day"] == "2026-11-12"


def test_model_learns_the_weekly_pattern():
    history = make_history()
    by_day = {}
    for target in (date(2026, 11, 14), date(2026, 11, 16)):  # a Saturday and a Monday
        predictions, _ = train.train_and_predict(history, target)
        by_day[target.weekday()] = {(p["store_id"], p["product_id"]): p for p in predictions}
    saturday, monday = by_day[5][("S01", "P001")], by_day[0][("S01", "P001")]
    assert saturday["units"] > monday["units"] * 1.4          # Saturdays sell about twice Mondays
    assert saturday["high_demand_prob"] > 0.5 > monday["high_demand_prob"]


def test_model_beats_the_naive_baseline_when_there_is_a_trend():
    history = make_history(days=200)
    # Sales grow steadily; "same weekday last week" always lags behind.
    first = min(history["date"])
    history["units"] = [u * (1 + 0.01 * (d - first).days) for u, d in zip(history["units"], history["date"])]
    _, metrics = train.train_and_predict(history, date(2026, 11, 13))
    assert metrics["evaluated_rows"] > 0
    assert metrics["mae_model"] < metrics["mae_baseline"]


def test_gaps_and_short_series_do_not_break_training():
    history = make_history()
    history = history[[d.day % 9 != 0 for d in history["date"]]]  # days when the system was off
    short = pd.DataFrame([{"date": date(2026, 11, 12) - timedelta(days=i), "store_id": "S05",
                           "product_id": "P012", "units": 5} for i in range(10)])
    predictions, _ = train.train_and_predict(pd.concat([history, short]), date(2026, 11, 13))
    assert {(p["store_id"], p["product_id"]) for p in predictions} == {("S01", "P001"), ("S01", "P005"), ("S02", "P001")}


def test_script_reads_all_files_and_writes_predictions(tmp_path):
    history = make_history()
    base, daily = tmp_path / "train" / "base.csv", tmp_path / "train" / "daily" / "dt=2026-11-12.csv"
    daily.parent.mkdir(parents=True)
    history[history["date"] < date(2026, 11, 12)].to_csv(base, index=False)
    # The daily file overrides the base file for the same day, and a re-run does not add it twice.
    pd.DataFrame([{"date": "2026-11-12", "store_id": "S01", "product_id": "P001", "units": 999}]).to_csv(daily, index=False)
    loaded = train.read_history(str(tmp_path / "train"))
    row = loaded[(loaded["date"] == date(2026, 11, 12)) & (loaded["product_id"] == "P001") & (loaded["store_id"] == "S01")]
    assert list(row["units"]) == [999.0]

    train.main(["--train", str(tmp_path / "train"), "--model-dir", str(tmp_path / "out"), "--target-date", "2026-11-13"])
    predictions = json.loads((tmp_path / "out" / "predictions.json").read_text())
    metrics = json.loads((tmp_path / "out" / "metrics.json").read_text())
    assert predictions and metrics["target_date"] == "2026-11-13"


# --- the history builder ---------------------------------------------------------

def test_history_keeps_weekdays_and_ends_on_the_requested_day():
    for end in (date(2026, 11, 12), date(2026, 11, 15), date(2027, 1, 1)):
        drop, shift = prepare.aligned_shift(date(2017, 8, 15), end)
        assert 0 <= drop < 7 and shift % 7 == 0
        assert date(2017, 8, 15) - timedelta(days=drop) + timedelta(days=shift) == end


def test_history_is_rescaled_to_the_catalogue_level(tmp_path):
    kaggle = tmp_path / "train.csv"
    lines = ["id,date,store_nbr,family,sales,onpromotion"]
    day = date(2017, 5, 1)
    while day <= date(2017, 8, 15):
        lines.append(f"0,{day},44,DAIRY,{2000 + 500 * (day.weekday() >= 5)},0")
        lines.append(f"0,{day},44,BOOKS,3,0")          # a group we do not use
        lines.append(f"0,{day},1,DAIRY,100,0")         # a store we do not use
        day += timedelta(days=1)
    kaggle.write_text("\n".join(lines) + "\n")

    catalog = {"stores": [{"store_id": "S01", "weight": 1.4}], "products": [{"product_id": "P001", "popularity": 10}]}
    rows = prepare.build_rows(prepare.read_kaggle(kaggle), catalog, end_date=date(2026, 11, 12), window=60)
    assert {(r[1], r[2]) for r in rows} == {("S01", "P001")}
    assert len(rows) == 60 and max(r[0] for r in rows) == date(2026, 11, 12)
    average = sum(r[3] for r in rows) / len(rows)
    assert abs(average - 10 * 1.4 * 6.0) < 1.0             # the simulator's daily level
    weekend = [r[3] for r in rows if r[0].weekday() >= 5]
    weekday = [r[3] for r in rows if r[0].weekday() < 5]
    assert min(weekend) > max(weekday)                      # the shape of the real data is kept
    assert prepare.to_csv(rows).splitlines()[0] == "date,store_id,product_id,units"


# --- the Lambda steps ------------------------------------------------------------

@pytest.fixture
def aws(monkeypatch):
    with mock_aws():
        ddb = boto3.client("dynamodb", region_name=REGION)

        def table(name, keys):
            ddb.create_table(
                TableName=name, BillingMode="PAY_PER_REQUEST",
                KeySchema=[{"AttributeName": k, "KeyType": t} for k, t in keys],
                AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k, _ in keys])

        table("demand", [("store_product", "HASH"), ("date", "RANGE")])
        table("forecast", [("store_product", "HASH"), ("date", "RANGE")])
        table("inventory", [("store_id", "HASH"), ("product_id", "RANGE")])
        s3 = boto3.client("s3", region_name=REGION)
        s3.create_bucket(Bucket="history", CreateBucketConfiguration={"LocationConstraint": REGION})
        for key, value in {"DEMAND_TABLE": "demand", "FORECAST_TABLE": "forecast", "INVENTORY_TABLE": "inventory",
                           "HISTORY_BUCKET": "history", "JOB_PREFIX": "sri-test-forecast"}.items():
            monkeypatch.setenv(key, value)
        handler = load("services/forecast/handler.py", "forecast_handler")
        yield type("Aws", (), dict(ddb=ddb, s3=s3, fn=handler))


def put_demand(ddb, key, day, quantity):
    ddb.put_item(TableName="demand", Item={"store_product": {"S": key}, "date": {"S": day}, "quantity": {"N": str(quantity)}})


def test_collect_saves_only_todays_sales_and_prepares_the_job(aws):
    put_demand(aws.ddb, "S01#P005", "2026-11-13", 150)
    put_demand(aws.ddb, "S02#P011", "2026-11-13", 75)
    put_demand(aws.ddb, "S01#P005", "2026-11-12", 9)   # yesterday: not part of today's file
    aws.ddb.put_item(TableName="forecast", Item={"store_product": {"S": "S01#P005"}, "date": {"S": "2026-11-13"},
                                                 "p50": {"N": "30"}})

    result = aws.fn.handler({"action": "collect", "date": "2026-11-13"}, None)

    body = aws.s3.get_object(Bucket="history", Key="history/daily/dt=2026-11-13.csv")["Body"].read().decode()
    assert body.splitlines() == ["date,store_id,product_id,units", "2026-11-13,S01,P005,150", "2026-11-13,S02,P011,75"]
    assert result["target_date"] == "2026-11-14" and result["units_sold"] == 225
    assert result["live_forecast_error"] == 120.0       # forecast 30, sold 150; S02 had no forecast
    assert result["job_name"].startswith("sri-test-forecast-") and len(result["job_name"]) <= 63
    assert result["output_s3_uri"] == "s3://history/" + result["output_prefix"]
    assert result["container_arguments"][-2:] == ["--target-date", "2026-11-14"]

    # Running it again the same day replaces the file instead of adding the day twice.
    put_demand(aws.ddb, "S01#P005", "2026-11-13", 160)
    aws.fn.handler({"action": "collect", "date": "2026-11-13"}, None)
    files = aws.s3.list_objects_v2(Bucket="history", Prefix="history/daily/")["Contents"]
    assert len(files) == 1


def test_collect_on_a_day_without_sales_writes_no_file(aws):
    result = aws.fn.handler({"action": "collect", "date": "2026-11-13"}, None)
    assert result["products_with_sales"] == 0 and result["live_forecast_error"] is None
    assert "Contents" not in aws.s3.list_objects_v2(Bucket="history", Prefix="history/daily/")


def test_load_stores_the_forecast_and_updates_known_products(aws):
    aws.ddb.put_item(TableName="inventory", Item={
        "store_id": {"S": "S01"}, "product_id": {"S": "P005"}, "stock": {"N": "168"},
        "reorder_point": {"N": "42"}, "target_stock": {"N": "168"}})
    predictions = [
        {"store_id": "S01", "product_id": "P005", "date": "2026-11-14", "units": 31.5, "p10": 25.0, "p90": 38.0, "high_demand_prob": 0.62},
        {"store_id": "S09", "product_id": "P999", "date": "2026-11-14", "units": 4.0, "p10": 2.0, "p90": 6.0, "high_demand_prob": 0.1},
    ]
    metrics = {"evaluated_rows": 100, "mae_model": 3.9, "mae_baseline": 4.7, "target_date": "2026-11-14", "history_days": 729}
    prefix = "models/sri-test-forecast-20261113-190000"
    aws.s3.put_object(Bucket="history", Key=prefix + "/predictions.json", Body=json.dumps(predictions).encode())
    aws.s3.put_object(Bucket="history", Key=prefix + "/metrics.json", Body=json.dumps(metrics).encode())

    result = aws.fn.handler({"action": "load", "output_prefix": prefix}, None)

    assert result["forecasts_stored"] == 2 and result["products_updated"] == 1
    stored = aws.ddb.get_item(TableName="forecast", Key={"store_product": {"S": "S01#P005"}, "date": {"S": "2026-11-14"}})["Item"]
    assert stored["p50"]["N"] == "31.5" and stored["high_demand_prob"]["N"] == "0.62"
    product = aws.ddb.get_item(TableName="inventory", Key={"store_id": {"S": "S01"}, "product_id": {"S": "P005"}})["Item"]
    assert product["forecast_daily"]["N"] == "31.5" and product["high_demand_prob"]["N"] == "0.62"
    # The forecast is shown; the stock rules are not changed by it.
    assert product["reorder_point"]["N"] == "42" and product["target_stock"]["N"] == "168"
    # A series that is not in the catalogue does not create a product.
    assert "Item" not in aws.ddb.get_item(TableName="inventory", Key={"store_id": {"S": "S09"}, "product_id": {"S": "P999"}})


def test_unknown_action_is_an_error(aws):
    with pytest.raises(ValueError):
        aws.fn.handler({"action": "nope"}, None)
