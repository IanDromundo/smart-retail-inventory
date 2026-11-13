"""Nightly forecast model. Runs inside a SageMaker training job (scikit-learn container).

Two simple models, trained on all sales history every evening:

  * linear regression    -> how many units of each product will sell tomorrow
  * logistic regression  -> how likely tomorrow is a high-demand day
                            (sales more than 20% above the recent average)

Input   every CSV under the "train" channel: date,store_id,product_id,units
Output  predictions.json and metrics.json in the model directory, which SageMaker
        packs into model.tar.gz. The forecast Lambda reads them from there.

"Learning" here means retraining: each night the history has one more day in it.

Kept compatible with Python 3.8 (the container's version). Run locally with:
    python ml/nightly_train.py --train DIR --model-dir DIR --target-date 2026-11-14
"""
import argparse
import glob
import json
import os
from datetime import date, timedelta

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, LogisticRegression

HIGH_DEMAND_FACTOR = 1.2   # "high demand" = more than 20% above the recent average
MIN_HISTORY = 28           # observations a series needs before it is used for training
HOLDOUT_DAYS = 28          # last days of each series kept aside to measure the error
Z_80 = 1.2816              # 10th / 90th percentile of a normal distribution
FEATURES = ["ratio_7", "ratio_weekday"] + ["wd_%d" % d for d in range(6)]


def read_history(folder):
    """All CSV files under the folder (base history plus one file per day)."""
    files = sorted(glob.glob(os.path.join(folder, "**", "*.csv"), recursive=True))
    if not files:
        raise SystemExit("no history files found in %s" % folder)
    frames = [pd.read_csv(f, dtype={"store_id": str, "product_id": str}) for f in files]
    history = pd.concat(frames, ignore_index=True)
    history["date"] = pd.to_datetime(history["date"]).dt.date
    history["units"] = history["units"].astype(float)
    # A day can appear twice (a re-run): keep the last value written.
    history = history.drop_duplicates(["date", "store_id", "product_id"], keep="last")
    return history.sort_values(["store_id", "product_id", "date"]).reset_index(drop=True)


def weekday_columns(weekday):
    """Six yes/no columns for Monday..Saturday (Sunday is the baseline)."""
    return {"wd_%d" % d: (1.0 if weekday == d else 0.0) for d in range(6)}


def series_features(series):
    """Training rows for one store-product series.

    Features use the previous observations (not calendar days), so gaps in the
    history, for example days when the system was switched off, do not break them.
    Everything is expressed relative to the recent average, so one model can serve
    products that sell 5 a day and products that sell 500 a day.
    """
    s = series.copy()
    s["weekday"] = [d.weekday() for d in s["date"]]
    past = s["units"].shift(1)
    s["level"] = past.rolling(28, min_periods=MIN_HISTORY).mean()
    s["mean_7"] = past.rolling(7, min_periods=7).mean()
    s["mean_weekday"] = s.groupby("weekday")["units"].transform(
        lambda u: u.shift(1).rolling(4, min_periods=1).mean())
    s["naive"] = s.groupby("weekday")["units"].shift(1)  # same weekday, last time
    s = s[(s["level"] > 0) & s["mean_7"].notna() & s["mean_weekday"].notna()].copy()
    s["ratio_7"] = s["mean_7"] / s["level"]
    s["ratio_weekday"] = s["mean_weekday"] / s["level"]
    s["target_ratio"] = s["units"] / s["level"]
    s["high"] = (s["units"] > HIGH_DEMAND_FACTOR * s["level"]).astype(int)
    for d in range(6):
        s["wd_%d" % d] = (s["weekday"] == d).astype(float)
    return s


def next_day_features(series, target):
    """One row of features for the day we want to predict, or None if the series
    is too short."""
    units = series["units"]
    if len(units) < MIN_HISTORY:
        return None
    level = units.tail(28).mean()
    if level <= 0:
        return None
    same_weekday = series[[d.weekday() == target.weekday() for d in series["date"]]]["units"].tail(4)
    mean_weekday = same_weekday.mean() if len(same_weekday) else level
    row = {"ratio_7": units.tail(7).mean() / level, "ratio_weekday": mean_weekday / level}
    row.update(weekday_columns(target.weekday()))
    return level, row


def fit(rows):
    """Fit both models on the given training rows."""
    x = rows[FEATURES].to_numpy()
    linear = LinearRegression().fit(x, rows["target_ratio"].to_numpy())
    labels = rows["high"].to_numpy()
    logistic = None
    if len(set(labels)) == 2:  # logistic regression needs both outcomes in the data
        logistic = LogisticRegression(max_iter=1000).fit(x, labels)
    return linear, logistic


def high_demand_probability(logistic, x):
    if logistic is None:
        return np.zeros(len(x))
    return logistic.predict_proba(x)[:, 1]


def evaluate(rows):
    """Train on everything but the last HOLDOUT_DAYS of each series and measure the
    error on those days, next to the naive forecast "same weekday last time"."""
    rank = rows.groupby(["store_id", "product_id"]).cumcount(ascending=False)
    train, test = rows[rank >= HOLDOUT_DAYS], rows[rank < HOLDOUT_DAYS]
    test = test[test["naive"].notna()]
    if len(train) < 50 or len(test) < 10:
        return {"evaluated_rows": 0}
    linear, logistic = fit(train)
    x = test[FEATURES].to_numpy()
    predicted = np.clip(linear.predict(x), 0, None) * test["level"].to_numpy()
    actual = test["units"].to_numpy()
    residual_ratio = (actual - predicted) / test["level"].to_numpy()
    metrics = {
        "evaluated_rows": int(len(test)),
        "mae_model": float(np.mean(np.abs(actual - predicted))),
        "mae_baseline": float(np.mean(np.abs(actual - test["naive"].to_numpy()))),
        "residual_ratio_std": float(np.std(residual_ratio)),
    }
    if logistic is not None:
        flagged = high_demand_probability(logistic, x) >= 0.5
        metrics["high_demand_accuracy"] = float(np.mean(flagged == (test["high"].to_numpy() == 1)))
        metrics["high_demand_share"] = float(np.mean(test["high"].to_numpy()))
    return metrics


def train_and_predict(history, target):
    """Returns (predictions, metrics) for the target date."""
    groups = list(history.groupby(["store_id", "product_id"], sort=True))
    rows = pd.concat([series_features(series) for _, series in groups], ignore_index=True)
    if len(rows) < 50:
        raise SystemExit("not enough history to train: %d usable rows" % len(rows))

    metrics = evaluate(rows)
    spread = metrics.get("residual_ratio_std", 0.25)
    linear, logistic = fit(rows)  # final models use every day, including the latest

    predictions = []
    for (store_id, product_id), series in groups:
        prepared = next_day_features(series, target)
        if prepared is None:
            continue
        level, row = prepared
        x = np.array([[row[name] for name in FEATURES]])
        units = max(0.0, float(linear.predict(x)[0])) * level
        predictions.append({
            "store_id": store_id,
            "product_id": product_id,
            "date": target.isoformat(),
            "units": round(units, 1),
            "p10": round(max(0.0, units - Z_80 * spread * level), 1),
            "p90": round(units + Z_80 * spread * level, 1),
            "high_demand_prob": round(float(high_demand_probability(logistic, x)[0]), 3),
        })

    metrics.update({
        "target_date": target.isoformat(),
        "training_rows": int(len(rows)),
        "series_predicted": len(predictions),
        "history_days": int(history["date"].nunique()),
        "history_last_day": max(history["date"]).isoformat(),
        "linear_coefficients": dict(zip(FEATURES, [round(float(c), 4) for c in linear.coef_])),
        "logistic_trained": logistic is not None,
    })
    return predictions, metrics


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--train", default=os.environ.get("SM_CHANNEL_TRAIN", "/opt/ml/input/data/train"))
    parser.add_argument("--model-dir", default=os.environ.get("SM_MODEL_DIR", "/opt/ml/model"))
    parser.add_argument("--target-date", default="", help="day to predict, YYYY-MM-DD (default: day after the last one)")
    args, _ = parser.parse_known_args(argv)

    history = read_history(args.train)
    target = date.fromisoformat(args.target_date) if args.target_date else max(history["date"]) + timedelta(days=1)
    history = history[history["date"] < target]  # never train on the day being predicted
    predictions, metrics = train_and_predict(history, target)

    os.makedirs(args.model_dir, exist_ok=True)
    with open(os.path.join(args.model_dir, "predictions.json"), "w") as fh:
        json.dump(predictions, fh)
    with open(os.path.join(args.model_dir, "metrics.json"), "w") as fh:
        json.dump(metrics, fh)
    print(json.dumps(metrics))


if __name__ == "__main__":
    main()
