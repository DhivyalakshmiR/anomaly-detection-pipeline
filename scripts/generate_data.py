"""Generate the synthetic datasets used by the anomaly detection pipeline.

Creates (all with fixed random seeds, so every run gives identical files):

    <out>/transactions/txn_1.csv ... txn_6.csv   200,000 rows each (+0.5% duplicates)
    <out>/telemetry/telemetry_1.json             50,000 rows, JSON lines
    <out>/drift/txn_drift.csv                    50,000 rows with an extra column
    <out>/truth_labels.csv                       ground-truth anomaly labels

Planted problems (what the pipeline must find):
    - about 0.7% true transaction anomalies (amounts 8 to 20 times normal)
    - about 1% amounts of -999 and about 1% regions of "N/A" (disguised nulls)
    - 0.5% duplicate rows
    - about 0.7% telemetry latency spikes (10 times normal)
    - one CSV file with an extra column (schema drift)

The truth labels are for evaluating the detector only and must never be loaded
into Snowflake or used by the pipeline.

Usage:
    python scripts/generate_data.py                 # writes to ./data
    python scripts/generate_data.py --out my_data
"""
import argparse
import os

import numpy as np
import pandas as pd

CATS = {"GROCERY": 60, "TRAVEL": 400, "ELECTRONICS": 250,
        "UTILITIES": 90, "DINING": 45, "FUEL": 55}
REGIONS = ["NORTH", "SOUTH", "EAST", "WEST"]


def make_txn(n, start_id, seed):
    """Return (transactions with dirty data, ground-truth labels)."""
    rng = np.random.default_rng(seed)
    cat = pd.Series(rng.choice(list(CATS), n))
    amount = cat.map(CATS).to_numpy() * rng.lognormal(0, 0.4, n)

    anom = rng.random(n) < 0.007
    amount[anom] *= rng.uniform(8, 20, anom.sum())

    df = pd.DataFrame({
        "txn_id": np.arange(start_id, start_id + n),
        "customer_id": rng.integers(1, 50_000, n),
        "txn_ts": pd.Timestamp("2026-01-01")
                  + pd.to_timedelta(rng.integers(0, 90 * 86400, n), unit="s"),
        "category": cat,
        "region": rng.choice(REGIONS, n),
        "amount": amount.round(2).astype(object),
    })
    labels = pd.DataFrame({"txn_id": df["txn_id"], "is_anomaly": anom})

    # Add the dirty data AFTER the labels are saved
    df.loc[rng.random(n) < 0.01, "amount"] = -999
    df.loc[rng.random(n) < 0.01, "region"] = "N/A"
    dups = df.sample(frac=0.005, random_state=seed)
    return pd.concat([df, dups]), labels


def make_telemetry(n=50_000, seed=7):
    rng = np.random.default_rng(seed)
    tel = pd.DataFrame({
        "device_id": rng.integers(1, 500, n),
        "ts": (pd.Timestamp("2026-01-01")
               + pd.to_timedelta(rng.integers(0, 90 * 86400, n), unit="s")).astype(str),
        "cpu_pct": rng.normal(45, 10, n).clip(0, 100).round(2),
        "latency_ms": rng.lognormal(4, 0.3, n).round(1),
        "region": rng.choice(REGIONS, n),
    })
    spike = rng.random(n) < 0.007
    tel.loc[spike, "latency_ms"] = (tel.loc[spike, "latency_ms"] * 10).round(1)
    return tel


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", default="data", help="output folder (default: data)")
    p.add_argument("--files", type=int, default=6, help="number of transaction files")
    p.add_argument("--rows-per-file", type=int, default=200_000)
    args = p.parse_args()

    for sub in ("transactions", "telemetry", "drift"):
        os.makedirs(os.path.join(args.out, sub), exist_ok=True)

    all_labels = []
    for i in range(args.files):
        df, lab = make_txn(args.rows_per_file, i * args.rows_per_file + 1, seed=i)
        path = os.path.join(args.out, "transactions", f"txn_{i + 1}.csv")
        df.to_csv(path, index=False)
        all_labels.append(lab)
        print(f"wrote {path}  ({len(df):,} rows)")

    pd.concat(all_labels).to_csv(os.path.join(args.out, "truth_labels.csv"), index=False)

    tel = make_telemetry()
    path = os.path.join(args.out, "telemetry", "telemetry_1.json")
    tel.to_json(path, orient="records", lines=True)
    print(f"wrote {path}  ({len(tel):,} rows)")

    # Schema-drift file: one extra column, kept out of the main load
    drift, _ = make_txn(50_000, 2_000_001, seed=99)
    drift["channel"] = "MOBILE"
    path = os.path.join(args.out, "drift", "txn_drift.csv")
    drift.to_csv(path, index=False)
    print(f"wrote {path}  ({len(drift):,} rows, columns: {list(drift.columns)})")

    print("done")


if __name__ == "__main__":
    main()
