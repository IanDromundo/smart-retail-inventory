"""scripts/reset_demo.py against an in-memory DynamoDB."""
import boto3
from moto import mock_aws

from conftest import load

reset_demo = load("scripts/reset_demo.py", "reset_demo_script")
REGION = "eu-north-1"


def make_table(client, name, keys):
    client.create_table(
        TableName=name, BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": k, "KeyType": t} for k, t in keys],
        AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k, _ in keys])


def test_reset_restores_stock_and_clears_tasks_and_todays_counters():
    with mock_aws():
        client = boto3.client("dynamodb", region_name=REGION)
        make_table(client, "t-inventory", [("store_id", "HASH"), ("product_id", "RANGE")])
        make_table(client, "t-tasks", [("task_id", "HASH")])
        make_table(client, "t-demand", [("store_product", "HASH"), ("date", "RANGE")])
        ddb = boto3.resource("dynamodb", region_name=REGION)
        ddb.Table("t-inventory").put_item(Item={
            "store_id": "S01", "product_id": "P005", "stock": 3, "alert_state": "SNOOZED",
            "snooze_until": 99999999999, "anomaly_date": "2026-11-11"})
        for i in range(30):
            ddb.Table("t-tasks").put_item(Item={"task_id": f"task-{i}", "status": "OPEN"})
        ddb.Table("t-demand").put_item(Item={"store_product": "S01#P005", "date": "2026-11-11", "quantity": 150})
        ddb.Table("t-demand").put_item(Item={"store_product": "S01#P005", "date": "2026-11-10", "quantity": 12})

        result = reset_demo.reset(ddb, "t", today="2026-11-11")

        assert result == {"inventory_items": 60, "tasks_deleted": 30, "counters_cleared": 1}
        oil = ddb.Table("t-inventory").get_item(Key={"store_id": "S01", "product_id": "P005"})["Item"]
        assert oil["stock"] == 168 and oil["alert_state"] == "OK"
        assert "snooze_until" not in oil and "anomaly_date" not in oil
        assert ddb.Table("t-tasks").scan()["Items"] == []
        kept = ddb.Table("t-demand").scan()["Items"]
        assert len(kept) == 1 and kept[0]["date"] == "2026-11-10"  # history is kept
