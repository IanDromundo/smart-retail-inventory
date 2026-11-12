#!/usr/bin/env python3
"""Put the demo back to its starting point.

  python3 scripts/reset_demo.py --prefix sri-dev --region eu-north-1

Restores every stock level and alert state (like seed.py), deletes all restock
tasks and clears today's sales counters, so the next rehearsal starts clean.
Forecast-based reorder points are reset too; run ml/forecast.py again if you
use them.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_seed():
    import importlib.util
    spec = importlib.util.spec_from_file_location("seed", ROOT / "scripts" / "seed.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def delete_all(table, key_names, keep=lambda item: False):
    """Delete every item of a small table (optionally only those `keep` rejects)."""
    deleted, kwargs = 0, {}
    with table.batch_writer() as batch:
        while True:
            page = table.scan(**kwargs)
            for item in page["Items"]:
                if keep(item):
                    continue
                batch.delete_item(Key={name: item[name] for name in key_names})
                deleted += 1
            if "LastEvaluatedKey" not in page:
                break
            kwargs["ExclusiveStartKey"] = page["LastEvaluatedKey"]
    return deleted


def reset(dynamodb, prefix, today=None):
    seed = load_seed()
    with open(seed.CATALOG) as fh:
        items = seed.build_items(json.load(fh))
    inventory = dynamodb.Table(f"{prefix}-inventory")
    with inventory.batch_writer() as batch:
        for item in items:
            batch.put_item(Item=item)

    tasks = delete_all(dynamodb.Table(f"{prefix}-tasks"), ["task_id"])
    today = today or datetime.now(timezone.utc).date().isoformat()
    counters = delete_all(dynamodb.Table(f"{prefix}-demand"), ["store_product", "date"],
                          keep=lambda item: item["date"] != today)
    return {"inventory_items": len(items), "tasks_deleted": tasks, "counters_cleared": counters}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--prefix", default="sri-dev", help="resource name prefix (default: sri-dev)")
    parser.add_argument("--region", default="eu-north-1")
    args = parser.parse_args()

    import boto3
    result = reset(boto3.resource("dynamodb", region_name=args.region), args.prefix)
    print(f"reset {args.prefix}: {result['inventory_items']} stock items restored, "
          f"{result['tasks_deleted']} tasks deleted, {result['counters_cleared']} sales counters cleared")


if __name__ == "__main__":
    main()
