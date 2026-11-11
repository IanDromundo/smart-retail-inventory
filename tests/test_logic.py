import json
import random
from decimal import Decimal

from conftest import ROOT, load

ingest = load("services/ingest/handler.py", "ingest_handler")
inventory = load("services/inventory/handler.py", "inventory_handler")
shortage = load("services/shortage/handler.py", "shortage_handler")
history = load("services/history/handler.py", "history_handler")
api = load("services/api/handler.py", "api_handler")
simulate = load("simulator/simulate.py", "simulate")
seed = load("scripts/seed.py", "seed")

CATALOG = json.loads((ROOT / "data" / "catalog.json").read_text())


# --- ingest validation ---------------------------------------------------

def test_valid_sale_gets_a_transaction_id():
    sale, error = ingest.validate_sale({"store_id": "S01", "product_id": "P001", "quantity": 2})
    assert error is None
    assert sale["event_type"] == "sale" and sale["quantity"] == 2
    assert len(sale["transaction_id"]) == 36


def test_client_transaction_id_is_kept():
    sale, _ = ingest.validate_sale(
        {"store_id": "S01", "product_id": "P001", "quantity": 1, "transaction_id": "abcdefgh-1"})
    assert sale["transaction_id"] == "abcdefgh-1"


def test_invalid_sales_are_rejected():
    bad = [
        [],
        {"product_id": "P001", "quantity": 1},
        {"store_id": "S01", "product_id": "P001"},
        {"store_id": "S01", "product_id": "P001", "quantity": 0},
        {"store_id": "S01", "product_id": "P001", "quantity": -3},
        {"store_id": "S01", "product_id": "P001", "quantity": 1.5},
        {"store_id": "S01", "product_id": "P001", "quantity": True},
        {"store_id": "S01", "product_id": "P001", "quantity": "2"},
        {"store_id": "S01", "product_id": "P001", "quantity": 100000},
        {"store_id": " ", "product_id": "P001", "quantity": 1},
        {"store_id": "S01", "product_id": "P001", "quantity": 1, "transaction_id": "x"},
    ]
    for body in bad:
        sale, error = ingest.validate_sale(body)
        assert sale is None and error, body


def test_ingest_handler_rejects_bad_json():
    assert ingest.handler({"body": "{not json"}, None)["statusCode"] == 400
    assert ingest.handler({}, None)["statusCode"] == 400


# --- inventory outcomes --------------------------------------------------

def test_duplicate_message_is_detected():
    reasons = [{"Code": "ConditionalCheckFailed"}, {"Code": "None"}]
    assert inventory.classify_cancellation(reasons) == inventory.DUPLICATE


def test_insufficient_stock_is_rejected():
    reasons = [{"Code": "None"}, {"Code": "ConditionalCheckFailed"}]
    assert inventory.classify_cancellation(reasons) == inventory.REJECTED


def test_duplicate_wins_when_both_conditions_fail():
    reasons = [{"Code": "ConditionalCheckFailed"}, {"Code": "ConditionalCheckFailed"}]
    assert inventory.classify_cancellation(reasons) == inventory.DUPLICATE


def test_transient_failures_are_retried():
    for reasons in ([{"Code": "None"}, {"Code": "TransactionConflict"}],
                    [{"Code": "ThrottlingError"}, {"Code": "None"}], []):
        assert inventory.classify_cancellation(reasons) is None


# --- shortage decision ---------------------------------------------------

def test_alert_opens_once_when_stock_reaches_reorder_point():
    assert shortage.decide(80, 80, "OK") == shortage.OPEN_ALERT
    assert shortage.decide(10, 80, "OK") == shortage.OPEN_ALERT
    assert shortage.decide(10, 80, "LOW") == shortage.NO_ACTION


def test_alert_clears_after_restock():
    assert shortage.decide(300, 80, "LOW") == shortage.CLEAR_ALERT
    assert shortage.decide(300, 80, "OK") == shortage.NO_ACTION


def test_recommended_quantity_fills_to_target():
    assert shortage.recommended_quantity(40, 300) == 260
    assert shortage.recommended_quantity(400, 300) == 0


# --- history -------------------------------------------------------------

def test_history_item_is_deterministic():
    event = {"event_type": "sale", "transaction_id": "tx-1", "store_id": "S01", "product_id": "P001",
             "quantity": 2, "unit_price": 1.15, "timestamp": "2026-11-11T10:00:00.000+00:00"}
    first, second = history.to_item(event), history.to_item(dict(event))
    assert first == second
    assert first["store_product"]["S"] == "S01#P001"
    assert first["status"]["S"] == "RECEIVED"
    rejected = history.to_item({**event, "event_type": "sale_rejected"})
    assert rejected["status"]["S"] == "REJECTED"
    assert rejected["sort_key"] != first["sort_key"]


# --- api -----------------------------------------------------------------

def test_restock_quantity_prefers_body_then_recommendation():
    task = {"recommended_qty": Decimal("120")}
    assert api.restock_quantity({"quantity": 50}, task) == 50
    assert api.restock_quantity({}, task) == 120
    for bad in (0, -1, 2.5, "10", True, None):
        assert api.restock_quantity({"quantity": bad}, task) is None


def test_api_serialises_decimals():
    body = json.loads(api.response(200, {"a": Decimal("3"), "b": Decimal("1.5")})["body"])
    assert body == {"a": 3, "b": 1.5}


def test_unknown_route_is_404():
    assert api.handler({"routeKey": "GET /nope"}, None)["statusCode"] == 404


# --- simulator and seed --------------------------------------------------

def test_simulator_only_picks_catalog_entries():
    rng = random.Random(1)
    stores = {s["store_id"] for s in CATALOG["stores"]}
    products = {p["product_id"] for p in CATALOG["products"]}
    for _ in range(200):
        sale = simulate.pick_sale(CATALOG, rng)
        assert sale["store_id"] in stores and sale["product_id"] in products
        assert ingest.validate_sale(sale)[1] is None


def test_seed_builds_one_item_per_store_and_product():
    items = seed.build_items(CATALOG)
    assert len(items) == len(CATALOG["stores"]) * len(CATALOG["products"])
    for item in items:
        assert 0 < item["reorder_point"] < item["stock"] <= item["target_stock"]
        assert item["alert_state"] == "OK"
