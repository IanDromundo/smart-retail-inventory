#!/usr/bin/env python3
"""Load stores x products from data/catalog.json into the inventory table.

  pip install boto3
  python3 scripts/seed.py --table sri-dev-inventory --region eu-north-1

Re-running resets every stock level and alert state to its starting value,
which is handy before a demo.
"""
import argparse
import json
from decimal import Decimal
from pathlib import Path

CATALOG = Path(__file__).resolve().parent.parent / "data" / "catalog.json"


def build_items(catalog):
    items = []
    for store in catalog["stores"]:
        for product in catalog["products"]:
            # Bigger stores start with proportionally more stock.
            scale = store["weight"]
            items.append({
                "store_id": store["store_id"],
                "product_id": product["product_id"],
                "store_name": store["name"],
                "name": product["name"],
                "price": Decimal(str(product["price"])),
                "stock": int(round(product["initial_stock"] * scale)),
                "reorder_point": int(round(product["reorder_point"] * scale)),
                "target_stock": int(round(product["target_stock"] * scale)),
                "alert_state": "OK",
            })
    return items


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--table", required=True)
    parser.add_argument("--region", default="eu-north-1")
    args = parser.parse_args()

    import boto3  # imported here so build_items can be tested without boto3

    with open(CATALOG) as fh:
        items = build_items(json.load(fh))
    table = boto3.resource("dynamodb", region_name=args.region).Table(args.table)
    with table.batch_writer() as batch:
        for item in items:
            batch.put_item(Item=item)
    print(f"seeded {len(items)} inventory items into {args.table}")


if __name__ == "__main__":
    main()
