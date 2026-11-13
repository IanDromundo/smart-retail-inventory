#!/usr/bin/env python3
"""Build the base sales history for the nightly forecast from the Kaggle
"Store Sales - Time Series Forecasting" dataset (Corporacion Favorita).

  python3 ml/prepare_history.py --kaggle ../store-sales-time-series-forecasting --out history_base.csv
  python3 ml/prepare_history.py --kaggle ../store-sales-time-series-forecasting --bucket sri-history-<account id>

What it does:
  * keeps the last two years of 5 busy Favorita stores and 12 product groups,
    one group per product of our catalogue (the dataset has groups, not items);
  * rescales each series so its average matches what our simulator sells per day,
    keeping the real shape: weekdays, seasons, promotions, holidays;
  * moves the dates so the history ends yesterday, shifted by whole weeks so
    Mondays stay Mondays.

The Kaggle files are not in this repository; download them from the competition
page after accepting its rules. Standard library only (boto3 only for --bucket).
"""
import argparse
import csv
import io
import json
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / "data" / "catalog.json"
DEMAND_SCALE = 6.0   # same as simulator/simulate.py: units per day for popularity 1, weight 1
WINDOW_DAYS = 730

# Our store -> Favorita store number (five busy stores with almost no empty days).
STORES = {"S01": "44", "S02": "3", "S03": "45", "S04": "47", "S05": "49"}

# Our product -> the Favorita product group it stands for.
FAMILIES = {
    "P001": "DAIRY",            # Whole milk 1L
    "P002": "BREAD/BAKERY",     # White bread loaf
    "P003": "EGGS",             # Free-range eggs x12
    "P004": "PRODUCE",          # Bananas 1kg
    "P005": "GROCERY I",        # Olive oil 1L
    "P006": "BEVERAGES",        # Still water 6x1.5L
    "P007": "GROCERY II",       # Ground coffee 250g
    "P008": "PREPARED FOODS",   # Pasta 500g
    "P009": "DELI",             # Tomato sauce 400g
    "P010": "FROZEN FOODS",     # Greek yogurt x4
    "P011": "CLEANING",         # Laundry detergent 2L
    "P012": "HOME CARE",        # Toilet paper x12
}


def read_kaggle(train_csv, stores=STORES, families=FAMILIES):
    """{(store_id, product_id): {date: sales}} for the stores and groups we use."""
    store_of = {number: store_id for store_id, number in stores.items()}
    product_of = {family: product_id for product_id, family in families.items()}
    series = defaultdict(dict)
    with open(train_csv, newline="") as fh:
        for row in csv.DictReader(fh):
            store_id, product_id = store_of.get(row["store_nbr"]), product_of.get(row["family"])
            if store_id and product_id:
                series[(store_id, product_id)][date.fromisoformat(row["date"])] = float(row["sales"])
    return series


def aligned_shift(last_day, end_date):
    """(days to drop from the end, days to shift) so the history ends on end_date
    and every day keeps its weekday."""
    drop = (last_day.weekday() - end_date.weekday()) % 7
    return drop, (end_date - (last_day - timedelta(days=drop))).days


def build_rows(series, catalog, end_date, window=WINDOW_DAYS):
    """Rows (date, store_id, product_id, units), rescaled and moved to end on end_date."""
    weight = {s["store_id"]: s["weight"] for s in catalog["stores"]}
    popularity = {p["product_id"]: p["popularity"] for p in catalog["products"]}
    last_day = max(max(days) for days in series.values())
    drop, shift = aligned_shift(last_day, end_date)
    last_kept = last_day - timedelta(days=drop)
    first_kept = last_kept - timedelta(days=window - 1)

    rows = []
    for (store_id, product_id), days in sorted(series.items()):
        kept = {d: v for d, v in days.items() if first_kept <= d <= last_kept}
        average = sum(kept.values()) / len(kept) if kept else 0.0
        if average <= 0:
            continue
        factor = popularity[product_id] * weight[store_id] * DEMAND_SCALE / average
        for day in sorted(kept):
            rows.append((day + timedelta(days=shift), store_id, product_id, int(round(kept[day] * factor))))
    return rows


def to_csv(rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["date", "store_id", "product_id", "units"])
    for day, store_id, product_id, units in rows:
        writer.writerow([day.isoformat(), store_id, product_id, units])
    return out.getvalue()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--kaggle", required=True, help="folder with the Kaggle files (train.csv)")
    parser.add_argument("--end-date", help="last day of the history, YYYY-MM-DD (default: yesterday)")
    parser.add_argument("--out", help="write the CSV to this file")
    parser.add_argument("--bucket", help="upload to s3://BUCKET/history/base.csv")
    parser.add_argument("--region", default="eu-north-1")
    args = parser.parse_args(argv)
    if not args.out and not args.bucket:
        parser.error("give --out, --bucket or both")

    end_date = date.fromisoformat(args.end_date) if args.end_date else date.today() - timedelta(days=1)
    with open(CATALOG) as fh:
        catalog = json.load(fh)
    rows = build_rows(read_kaggle(Path(args.kaggle) / "train.csv"), catalog, end_date)
    body = to_csv(rows)
    days = sorted({r[0] for r in rows})
    print(f"{len(rows)} rows, {len({(r[1], r[2]) for r in rows})} series, {days[0]} to {days[-1]}")

    if args.out:
        Path(args.out).write_text(body)
        print(f"wrote {args.out}")
    if args.bucket:
        import boto3
        boto3.client("s3", region_name=args.region).put_object(
            Bucket=args.bucket, Key="history/base.csv", Body=body.encode(), ContentType="text/csv")
        print(f"uploaded s3://{args.bucket}/history/base.csv")


if __name__ == "__main__":
    main()
