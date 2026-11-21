"""Statistical anomaly scoring (NumPy): modified Z-score, IQR, rolling features."""
import numpy as np
import pandas as pd

import config


def modified_z(x, med=None, mad=None):
    """Modified Z-score: 0.6745 * (x - median) / MAD (vectorized, no loops)."""
    med = np.median(x) if med is None else med
    mad = np.median(np.abs(x - med)) if mad is None else mad
    mad = np.where(mad == 0, np.finfo(float).eps, mad)   # guard against zero spread
    return config.MAD_CONSTANT * (x - med) / mad


def score_transactions(df):
    """Score every transaction against its own category, on the log scale.

    Adds columns: mod_z, flag_zscore, flag_iqr, severity
    (2 = critical: modified Z-score; 1 = review: IQR only; 0 = normal).
    """
    df = df.copy()
    log_amt = np.log(np.ascontiguousarray(df["amount"].to_numpy(dtype="float64")))
    codes = df["category"].cat.codes.to_numpy()
    n_cat = len(df["category"].cat.categories)

    meds, mads = np.empty(n_cat), np.empty(n_cat)
    lo, hi = np.empty(n_cat), np.empty(n_cat)
    for c in range(n_cat):                      # 6 iterations, each fully vectorized
        x = log_amt[codes == c]
        meds[c] = np.median(x)
        mads[c] = np.median(np.abs(x - meds[c]))
        q1, q3 = np.percentile(x, [25, 75])
        lo[c], hi[c] = q1 - config.IQR_K * (q3 - q1), q3 + config.IQR_K * (q3 - q1)

    mads = np.where(mads == 0, np.finfo(float).eps, mads)
    z = config.MAD_CONSTANT * (log_amt - meds[codes]) / mads[codes]
    flag_z = np.abs(z) > config.Z_THRESHOLD
    flag_iqr = (log_amt < lo[codes]) | (log_amt > hi[codes])

    df["mod_z"] = z.astype("float32")
    df["flag_zscore"] = flag_z
    df["flag_iqr"] = flag_iqr
    df["severity"] = np.where(flag_z, 2, np.where(flag_iqr, 1, 0)).astype("int8")
    return df


def score_telemetry(tel):
    """Score latency (log scale) and CPU, and add per-device rolling statistics."""
    tel = tel.sort_values(["device_id", "ts"]).reset_index(drop=True)
    tel["lat_mod_z"] = modified_z(np.log(tel["latency_ms"].to_numpy(dtype="float64")))
    tel["cpu_mod_z"] = modified_z(tel["cpu_pct"].to_numpy(dtype="float64"))
    tel["flag_latency"] = np.abs(tel["lat_mod_z"]) > config.Z_THRESHOLD
    tel["flag_cpu"] = np.abs(tel["cpu_mod_z"]) > config.Z_THRESHOLD

    g = tel.groupby("device_id")["latency_ms"]
    w, m = config.ROLLING_WINDOW, config.ROLLING_MIN_PERIODS
    tel["lat_roll_mean"] = g.transform(lambda s: s.rolling(w, min_periods=m).mean())
    tel["lat_roll_std"] = g.transform(lambda s: s.rolling(w, min_periods=m).std())
    return tel


def evaluate(flags, truth):
    """Precision and recall of boolean flags against ground-truth labels."""
    tp = int((flags & truth).sum())
    return {
        "flagged": int(flags.sum()),
        "precision": tp / max(int(flags.sum()), 1),
        "recall": tp / max(int(truth.sum()), 1),
    }
