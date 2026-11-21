"""Benchmark: vectorized NumPy vs row-by-row Python (Deliverable 4)."""
import math
import time

import numpy as np
import pandas as pd

import config


def _prepare(df):
    amount = np.ascontiguousarray(df["amount"].to_numpy(dtype="float64"))
    codes = df["category"].cat.codes.to_numpy()
    log_amt = np.log(amount)
    n_cat = len(df["category"].cat.categories)
    meds, mads = np.empty(n_cat), np.empty(n_cat)
    for c in range(n_cat):
        x = log_amt[codes == c]
        meds[c] = np.median(x)
        mads[c] = np.median(np.abs(x - meds[c]))
    return amount, codes, meds, mads


def score_vectorized(amount, codes, meds, mads):
    z = config.MAD_CONSTANT * (np.log(amount) - meds[codes]) / mads[codes]
    return np.abs(z) > config.Z_THRESHOLD


def score_loop(amounts, codes, meds, mads):
    out = []
    for a, c in zip(amounts, codes):
        z = config.MAD_CONSTANT * (math.log(a) - meds[c]) / mads[c]
        out.append(abs(z) > config.Z_THRESHOLD)
    return out


def run_benchmark(df, iterrows_sample=20_000, repeats=5):
    amount, codes, meds, mads = _prepare(df)

    times = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        flags_vec = score_vectorized(amount, codes, meds, mads)
        times.append(time.perf_counter() - t0)
    t_vec = min(times)

    al, cl, ml, dl = amount.tolist(), codes.tolist(), meds.tolist(), mads.tolist()
    t0 = time.perf_counter()
    flags_loop = score_loop(al, cl, ml, dl)
    t_loop = time.perf_counter() - t0
    same = bool(np.array_equal(flags_vec, np.array(flags_loop)))

    cats = df["category"].cat.categories
    sample = df.head(iterrows_sample)
    t0 = time.perf_counter()
    for _, row in sample.iterrows():
        c = cats.get_loc(row["category"])
        z = config.MAD_CONSTANT * (math.log(row["amount"]) - ml[c]) / dl[c]
        abs(z) > config.Z_THRESHOLD
    t_iter = (time.perf_counter() - t0) * len(df) / len(sample)

    table = pd.DataFrame({
        "method": ["Vectorized NumPy", "Python for-loop", "Pandas iterrows (extrapolated)"],
        "seconds": [t_vec, t_loop, t_iter],
    })
    table["slower_than_vectorized"] = (table["seconds"] / t_vec).round(0).astype(int).astype(str) + "x"
    table["seconds"] = table["seconds"].round(4)
    return table, same
