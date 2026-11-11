#!/usr/bin/env python3
"""Sales simulator. Standard library only, so it runs anywhere (laptop or EC2).

  Steady traffic across all stores:
    python3 simulate.py live --api https://xxxx.execute-api.eu-north-1.amazonaws.com --rate 2 --duration 120

  Demo scenario, 100 purchases of one product in one store:
    python3 simulate.py burst --api https://... --store S01 --product P001 --count 100

  The sales endpoint needs the API key: pass --api-key or set SALES_API_KEY.
  Requests refused with 429 or 503 (throttling) are retried, as a real till would.

  History for the forecast model (writes files, then upload them to the lake):
    python3 simulate.py backfill --days 365 --out backfill
    aws s3 sync backfill s3://<lake-bucket>/
"""
import argparse
import gzip
import json
import math
import os
import random
import sys
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

CATALOG = Path(__file__).resolve().parent.parent / "data" / "catalog.json"


def load_catalog(path=CATALOG):
    with open(path) as fh:
        return json.load(fh)


def pick_sale(catalog, rng):
    """Choose a store and product, weighted by store size and product popularity."""
    store = rng.choices(catalog["stores"], weights=[s["weight"] for s in catalog["stores"]])[0]
    product = rng.choices(catalog["products"], weights=[p["popularity"] for p in catalog["products"]])[0]
    quantity = rng.choices([1, 2, 3, 4], weights=[60, 25, 10, 5])[0]
    return {"store_id": store["store_id"], "product_id": product["product_id"], "quantity": quantity}


RETRY_STATUSES = (429, 503)  # throttled: safe to retry, the transaction id stays the same


def sale_headers(api_key=None):
    headers = {"content-type": "application/json"}
    key = api_key or os.environ.get("SALES_API_KEY")
    if key:
        headers["x-api-key"] = key
    return headers


def post_sale(api, sale, api_key=None, retries=4, sleep=time.sleep):
    """POST one sale. Returns the HTTP status code (0 on network failure)."""
    data = json.dumps({**sale, "transaction_id": str(uuid.uuid4())}).encode()
    status = 0
    for attempt in range(retries + 1):
        request = urllib.request.Request(
            f"{api.rstrip('/')}/sales", data=data, headers=sale_headers(api_key), method="POST")
        try:
            with urllib.request.urlopen(request, timeout=10) as resp:
                status = resp.status
        except urllib.error.HTTPError as exc:
            status = exc.code
        except (urllib.error.URLError, TimeoutError):
            status = 0
        if status not in RETRY_STATUSES or attempt == retries:
            break
        sleep(0.2 * 2 ** attempt + random.random() * 0.2)
    return status


def summarise(statuses, seconds):
    counts = {}
    for status in statuses:
        counts[status] = counts.get(status, 0) + 1
    print(f"sent {len(statuses)} sales in {seconds:.1f}s; status counts: {counts}")
    return counts


def run_live(args):
    catalog, rng = load_catalog(), random.Random(args.seed)
    statuses, start = [], time.time()
    interval = 1.0 / args.rate
    while time.time() - start < args.duration:
        tick = time.time()
        statuses.append(post_sale(args.api, pick_sale(catalog, rng), args.api_key))
        if len(statuses) % 20 == 0:
            print(f"  {len(statuses)} sales sent")
        time.sleep(max(0.0, interval - (time.time() - tick)))
    return summarise(statuses, time.time() - start)


def run_burst(args):
    sale = {"store_id": args.store, "product_id": args.product, "quantity": args.quantity}
    start = time.time()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        statuses = list(pool.map(lambda _: post_sale(args.api, sale, args.api_key), range(args.count)))
    return summarise(statuses, time.time() - start)


# --- history generation ---------------------------------------------------

WEEKDAY_FACTOR = [0.90, 0.90, 0.95, 1.00, 1.20, 1.45, 1.10]  # Monday..Sunday
OPEN_HOURS = list(range(9, 21))
HOUR_WEIGHT = [2, 3, 4, 5, 6, 5, 3, 3, 5, 7, 6, 3]           # lunch and evening peaks
DEMAND_SCALE = 6.0  # units per day for popularity 1 in a store of weight 1


def expected_demand(store, product, day, promo=False):
    """Mean units sold of one product in one store on one day."""
    yearly = 1.0 + 0.10 * math.sin(2 * math.pi * day.timetuple().tm_yday / 365.0)
    mean = product["popularity"] * store["weight"] * DEMAND_SCALE
    return mean * WEEKDAY_FACTOR[day.weekday()] * yearly * (1.8 if promo else 1.0)


def poisson(rng, mean):
    if mean > 30:  # normal approximation is accurate enough here
        return max(0, int(round(rng.gauss(mean, math.sqrt(mean)))))
    limit, k, p = math.exp(-mean), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def generate_day(catalog, day, rng):
    """All sale events of one day, one event per store, product and hour."""
    events = []
    for store in catalog["stores"]:
        for product in catalog["products"]:
            promo = rng.random() < 0.04
            units = poisson(rng, expected_demand(store, product, day, promo))
            hours = rng.choices(OPEN_HOURS, weights=HOUR_WEIGHT, k=units)
            for hour in sorted(set(hours)):
                events.append({
                    "event_type": "sale",
                    "transaction_id": f'bf-{day.isoformat()}-{store["store_id"]}-{product["product_id"]}-{hour:02d}',
                    "store_id": store["store_id"],
                    "product_id": product["product_id"],
                    "quantity": hours.count(hour),
                    "unit_price": product["price"],
                    "timestamp": f"{day.isoformat()}T{hour:02d}:00:00.000+00:00",
                })
    return events


def run_backfill(args):
    catalog, rng = load_catalog(), random.Random(args.seed)
    end = date.fromisoformat(args.end) if args.end else date.today() - timedelta(days=1)
    out, total = Path(args.out), 0
    for offset in range(args.days - 1, -1, -1):
        day = end - timedelta(days=offset)
        events = generate_day(catalog, day, rng)
        folder = out / "raw" / "sales" / f"dt={day.isoformat()}"
        folder.mkdir(parents=True, exist_ok=True)
        with gzip.open(folder / "backfill.jsonl.gz", "wt") as fh:
            fh.writelines(json.dumps(e) + "\n" for e in events)
        total += len(events)
    print(f"wrote {total} events for {args.days} days ending {end} to {out}/raw/sales/")
    return {202: total}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="mode", required=True)

    live = sub.add_parser("live", help="steady random traffic")
    live.add_argument("--api", required=True)
    live.add_argument("--rate", type=float, default=2.0, help="sales per second")
    live.add_argument("--duration", type=int, default=60, help="seconds")
    live.add_argument("--seed", type=int, default=None)
    live.add_argument("--api-key", default=None, help="sales API key (default: $SALES_API_KEY)")
    live.set_defaults(func=run_live)

    burst = sub.add_parser("burst", help="many purchases of one product")
    burst.add_argument("--api", required=True)
    burst.add_argument("--store", required=True)
    burst.add_argument("--product", required=True)
    burst.add_argument("--count", type=int, default=100)
    burst.add_argument("--quantity", type=int, default=1)
    burst.add_argument("--concurrency", type=int, default=4)
    burst.add_argument("--api-key", default=None, help="sales API key (default: $SALES_API_KEY)")
    burst.set_defaults(func=run_burst)

    backfill = sub.add_parser("backfill", help="generate sales history files for the data lake")
    backfill.add_argument("--days", type=int, default=365)
    backfill.add_argument("--end", help="last day, YYYY-MM-DD (default: yesterday)")
    backfill.add_argument("--out", default="backfill")
    backfill.add_argument("--seed", type=int, default=42)
    backfill.set_defaults(func=run_backfill)

    args = parser.parse_args(argv)
    counts = args.func(args)
    return 0 if counts.get(202) else 1


if __name__ == "__main__":
    sys.exit(main())
