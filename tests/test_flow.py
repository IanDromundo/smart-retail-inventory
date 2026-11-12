"""End-to-end flow against an in-memory AWS (moto): no real account needed.

SNS -> SQS delivery is replaced by a small router that applies the same
filter rules as infra/envs/dev/messaging.tf.
"""
import json

import boto3
import pytest
from moto import mock_aws

from conftest import load

REGION = "eu-north-1"
ROUTES = {  # event_type -> consumers, mirrors the SNS filter policies
    "sale": ["inventory", "history"],
    "restock": ["inventory"],
    "stock_updated": ["shortage"],
    "sale_rejected": ["history"],
}


@pytest.fixture
def world(monkeypatch):
    with mock_aws():
        ddb = boto3.client("dynamodb", region_name=REGION)

        def table(name, keys, gsi=None):
            args = dict(
                TableName=name, BillingMode="PAY_PER_REQUEST",
                KeySchema=[{"AttributeName": k, "KeyType": t} for k, t in keys],
                AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k, _ in keys],
            )
            if gsi:
                args["AttributeDefinitions"] += [
                    {"AttributeName": "status", "AttributeType": "S"},
                    {"AttributeName": "created_at", "AttributeType": "S"}]
                args["GlobalSecondaryIndexes"] = [gsi]
            ddb.create_table(**args)

        table("inventory", [("store_id", "HASH"), ("product_id", "RANGE")])
        table("sales", [("store_product", "HASH"), ("sort_key", "RANGE")])
        table("idempotency", [("id", "HASH")])
        table("demand", [("store_product", "HASH"), ("date", "RANGE")])
        table("forecast", [("store_product", "HASH"), ("date", "RANGE")])
        table("tasks", [("task_id", "HASH")], gsi={
            "IndexName": "status-index", "Projection": {"ProjectionType": "ALL"},
            "KeySchema": [{"AttributeName": "status", "KeyType": "HASH"},
                          {"AttributeName": "created_at", "KeyType": "RANGE"}]})
        ddb.put_item(TableName="inventory", Item={
            "store_id": {"S": "S01"}, "product_id": {"S": "P001"}, "name": {"S": "Whole milk 1L"},
            "price": {"N": "1.15"}, "stock": {"N": "100"}, "reorder_point": {"N": "30"},
            "target_stock": {"N": "100"}, "alert_state": {"S": "OK"}})

        sns = boto3.client("sns", region_name=REGION)
        events_arn = sns.create_topic(Name="events")["TopicArn"]
        alerts_arn = sns.create_topic(Name="alerts")["TopicArn"]

        for key, value in {"INVENTORY_TABLE": "inventory", "SALES_TABLE": "sales",
                           "TASKS_TABLE": "tasks", "IDEMPOTENCY_TABLE": "idempotency",
                           "DEMAND_TABLE": "demand", "FORECAST_TABLE": "forecast",
                           "EVENTS_TOPIC_ARN": events_arn, "ALERTS_TOPIC_ARN": alerts_arn}.items():
            monkeypatch.setenv(key, value)

        mods = {name: load(f"services/{name}/handler.py", f"flow_{name}")
                for name in ("ingest", "inventory", "shortage", "history", "api")}

        published, alerts, pending = [], [], []

        def fake_publish(**kwargs):
            if kwargs["TopicArn"] == alerts_arn:
                alerts.append(kwargs)
            else:
                event = json.loads(kwargs["Message"])
                assert kwargs["MessageAttributes"]["event_type"]["StringValue"] == event["event_type"]
                published.append(event)
                pending.append(event)
            return {"MessageId": "m"}

        for mod in mods.values():
            if hasattr(mod, "sns"):
                monkeypatch.setattr(mod.sns, "publish", fake_publish)

        def drain(duplicate=False):
            """Deliver queued events to their consumers until nothing is left."""
            while pending:
                event = pending.pop(0)
                for consumer in ROUTES[event["event_type"]]:
                    record = {"messageId": "1", "body": json.dumps(event)}
                    for _ in range(2 if duplicate else 1):
                        result = mods[consumer].handler({"Records": [record]}, None)
                        assert result == {"batchItemFailures": []}, (consumer, event)

        def stock():
            item = ddb.get_item(TableName="inventory", Key={
                "store_id": {"S": "S01"}, "product_id": {"S": "P001"}}, ConsistentRead=True)["Item"]
            return int(item["stock"]["N"]), item["alert_state"]["S"]

        def sell(quantity, tx=None, store="S01"):
            body = {"store_id": store, "product_id": "P001", "quantity": quantity}
            if tx:
                body["transaction_id"] = tx
            return mods["ingest"].handler({"body": json.dumps(body)}, None)

        def call_api(route, **extra):
            result = mods["api"].handler({"routeKey": route, **extra}, None)
            return result["statusCode"], json.loads(result["body"])

        def task_action(task_id, action, **body):
            return call_api("POST /tasks/{task_id}/" + action,
                            pathParameters={"task_id": task_id}, body=json.dumps(body))

        def low_stock_alerts():
            return [a for a in alerts if a["Subject"].startswith("Low stock")]

        yield type("World", (), dict(sell=staticmethod(sell), drain=staticmethod(drain),
                                     stock=staticmethod(stock), api=staticmethod(call_api),
                                     task=staticmethod(task_action),
                                     low_stock_alerts=staticmethod(low_stock_alerts),
                                     alerts=alerts, published=published, ddb=ddb, mods=mods))


def test_sale_reduces_stock_and_is_recorded(world):
    assert world.sell(5)["statusCode"] == 202
    world.drain()
    assert world.stock() == (95, "OK")
    status, body = world.api("GET /sales", queryStringParameters={"store_id": "S01", "product_id": "P001"})
    assert status == 200 and len(body["items"]) == 1 and body["items"][0]["quantity"] == 5


def test_unknown_product_is_refused_at_the_api(world):
    assert world.sell(1, store="S99")["statusCode"] == 404
    world.drain()
    assert world.stock() == (100, "OK")


def test_duplicate_delivery_changes_stock_once(world):
    world.sell(10, tx="tx-duplicate-1")
    world.drain(duplicate=True)
    assert world.stock() == (90, "OK")
    _, body = world.api("GET /sales", queryStringParameters={"store_id": "S01", "product_id": "P001"})
    assert len(body["items"]) == 1


def test_hundred_purchases_raise_exactly_one_alert(world):
    for _ in range(100):
        world.sell(1)
        world.drain()
    assert world.stock() == (0, "LOW")
    assert len(world.low_stock_alerts()) == 1
    # Selling a whole shelf in a day is also flagged as unusual demand, once.
    assert len([a for a in world.alerts if a["Subject"].startswith("Unusual demand")]) == 1
    status, body = world.api("GET /tasks", queryStringParameters={"status": "OPEN"})
    assert status == 200 and len(body["items"]) == 1
    task = body["items"][0]
    assert task["stock_at_alert"] == 30 and task["recommended_qty"] == 70


def test_stock_never_goes_negative(world):
    world.sell(100)
    world.sell(1)
    world.drain()
    assert world.stock()[0] == 0
    rejected = [e for e in world.published if e["event_type"] == "sale_rejected"]
    assert len(rejected) == 1
    _, body = world.api("GET /sales", queryStringParameters={"store_id": "S01", "product_id": "P001"})
    assert sorted(i["status"] for i in body["items"]) == ["RECEIVED", "RECEIVED", "REJECTED"]


def test_approval_then_delivery_closes_the_loop(world):
    world.sell(80)
    world.drain()
    assert world.stock() == (20, "LOW")
    _, body = world.api("GET /tasks", queryStringParameters={"status": "OPEN"})
    task_id = body["items"][0]["task_id"]

    # The warehouse cannot deliver before the manager has approved.
    early, error = world.task(task_id, "complete")
    assert early == 409 and "not been approved" in error["error"]
    assert world.stock() == (20, "LOW")

    status, approved = world.task(task_id, "approve")
    assert status == 200 and approved["status"] == "APPROVED" and approved["quantity"] == 80
    assert world.task(task_id, "approve")[0] == 409  # only once
    waiting = world.api("GET /tasks", queryStringParameters={"status": "APPROVED"})[1]["items"]
    assert len(waiting) == 1 and waiting[0]["approved_qty"] == 80
    assert world.stock() == (20, "LOW")  # approving alone moves no stock

    status, done = world.task(task_id, "complete")
    assert status == 200 and done["quantity"] == 80
    world.drain(duplicate=True)  # redelivered restock must not add stock twice
    assert world.stock() == (100, "OK")

    assert world.api("GET /tasks", queryStringParameters={"status": "OPEN"})[1]["items"] == []
    assert world.api("GET /tasks", queryStringParameters={"status": "APPROVED"})[1]["items"] == []
    assert world.task(task_id, "complete")[0] == 409

    # A new shortage after the restock raises a fresh alert.
    world.sell(75)
    world.drain()
    assert world.stock() == (25, "LOW") and len(world.low_stock_alerts()) == 2


def test_manager_can_change_the_quantity_and_warehouse_the_amount_received(world):
    world.sell(80)
    world.drain()
    task_id = world.api("GET /tasks")[1]["items"][0]["task_id"]
    assert world.task(task_id, "approve", quantity=0)[0] == 400
    assert world.task(task_id, "approve", quantity=50)[1]["quantity"] == 50
    assert world.task(task_id, "complete")[1]["quantity"] == 50  # default: what was approved
    world.drain()
    assert world.stock() == (70, "OK")


def test_rejected_task_snoozes_the_alert(world):
    world.sell(80)
    world.drain()
    task_id = world.api("GET /tasks")[1]["items"][0]["task_id"]

    status, body = world.task(task_id, "reject", reason="supplier delivers tomorrow")
    assert status == 200 and body["status"] == "REJECTED"
    assert world.stock() == (20, "SNOOZED")
    assert world.task(task_id, "complete")[0] == 409  # a rejected task cannot be delivered

    # More sales while snoozed: no new alert, no new task.
    world.sell(5)
    world.drain()
    assert world.stock() == (15, "SNOOZED") and len(world.low_stock_alerts()) == 1
    assert world.api("GET /tasks")[1]["items"] == []

    # When the snooze has run out, the next sale raises a new alert.
    world.ddb.update_item(
        TableName="inventory", Key={"store_id": {"S": "S01"}, "product_id": {"S": "P001"}},
        UpdateExpression="SET snooze_until = :past", ExpressionAttributeValues={":past": {"N": "1"}})
    world.sell(1)
    world.drain()
    assert world.stock() == (14, "LOW") and len(world.low_stock_alerts()) == 2
    assert len(world.api("GET /tasks")[1]["items"]) == 1


def test_unusual_demand_without_a_forecast_uses_the_shelf_rule(world):
    # No forecast: unusual when more than half a full shelf (100) sells in a day.
    world.ddb.update_item(
        TableName="inventory", Key={"store_id": {"S": "S01"}, "product_id": {"S": "P001"}},
        UpdateExpression="SET reorder_point = :r", ExpressionAttributeValues={":r": {"N": "5"}})
    for _ in range(5):
        world.sell(10)
        world.drain()
    assert world.alerts == []  # exactly half is not "more than half"
    world.sell(1)
    world.sell(1)
    world.drain()
    unusual = [a for a in world.alerts if a["Subject"].startswith("Unusual demand")]
    assert len(unusual) == 1 and "sold 51 units" in unusual[0]["Message"]
    assert "No forecast" in unusual[0]["Message"]


def test_sales_need_the_api_key_when_one_is_configured(world, monkeypatch):
    ingest = world.mods["ingest"]
    monkeypatch.setattr(ingest, "SALES_API_KEY", "secret-key-for-tests")
    body = json.dumps({"store_id": "S01", "product_id": "P001", "quantity": 1})
    assert ingest.handler({"body": body}, None)["statusCode"] == 401
    assert ingest.handler({"body": body, "headers": {"x-api-key": "wrong"}}, None)["statusCode"] == 401
    assert ingest.handler({"body": body, "headers": {"X-Api-Key": "secret-key-for-tests"}}, None)["statusCode"] == 202
    world.drain()
    assert world.stock() == (99, "OK")


def test_role_rules_apply_when_login_is_on(world, monkeypatch):
    api = world.mods["api"]
    monkeypatch.setattr(api, "AUTH_REQUIRED", True)
    world.sell(80)
    world.drain()
    task_id = world.api("GET /tasks")[1]["items"][0]["task_id"]

    def as_user(group, action):
        claims = {"cognito:groups": f"[{group}]", "cognito:username": f"{group}-user"}
        return world.api("POST /tasks/{task_id}/" + action, pathParameters={"task_id": task_id},
                         body="{}", requestContext={"authorizer": {"jwt": {"claims": claims}}})

    assert as_user("warehouse", "approve")[0] == 403
    assert as_user("warehouse", "reject")[0] == 403
    assert world.task(task_id, "approve")[0] == 403  # no token at all
    status, body = as_user("managers", "approve")
    assert status == 200
    approved = world.api("GET /tasks", queryStringParameters={"status": "APPROVED"})[1]["items"][0]
    assert approved["approved_by"] == "managers-user"
    assert as_user("warehouse", "complete")[0] == 200
    world.drain()
    assert world.stock() == (100, "OK")


def test_inventory_listing(world):
    status, body = world.api("GET /inventory", queryStringParameters={"store_id": "S01"})
    assert status == 200 and body["items"][0]["stock"] == 100
    status, body = world.api("GET /inventory")
    assert status == 200 and len(body["items"]) == 1


def test_unusual_demand_is_flagged_once_per_day(world):
    # The forecast says a busy day is about 20 units (P90). Flag at 1.5x = 30.
    world.ddb.update_item(
        TableName="inventory", Key={"store_id": {"S": "S01"}, "product_id": {"S": "P001"}},
        UpdateExpression="SET demand_p90 = :p, forecast_daily = :f, reorder_point = :r",
        ExpressionAttributeValues={":p": {"N": "20"}, ":f": {"N": "12.5"}, ":r": {"N": "5"}})
    for _ in range(30):
        world.sell(1)
        world.drain()
    assert world.alerts == []  # 30 units is not above the threshold
    for _ in range(10):
        world.sell(1)
        world.drain(duplicate=True)
    unusual = [a for a in world.alerts if a["Subject"].startswith("Unusual demand")]
    assert len(unusual) == 1 and "sold 31 units" in unusual[0]["Message"]
    demand = world.ddb.scan(TableName="demand")["Items"]
    assert len(demand) == 1 and demand[0]["quantity"]["N"] == "40"  # duplicates not double counted


def test_low_stock_alert_mentions_days_of_cover(world):
    world.ddb.update_item(
        TableName="inventory", Key={"store_id": {"S": "S01"}, "product_id": {"S": "P001"}},
        UpdateExpression="SET forecast_daily = :f",
        ExpressionAttributeValues={":f": {"N": "10"}})
    world.sell(75)
    world.drain()
    assert "lasts about 2.5 days" in world.alerts[0]["Message"]
