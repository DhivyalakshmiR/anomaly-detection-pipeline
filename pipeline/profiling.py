"""Profiling and cleaning (Pandas)."""
import numpy as np
import pandas as pd

import config


def profile_nulls(df, cols):
    """Count real nulls and disguised nulls per column (raw, all-text data)."""
    out = pd.DataFrame({
        "real_nulls": df[cols].isna().sum(),
        "disguised_nulls": df[cols].isin(config.DISGUISED_NULLS).sum(),
    })
    out["disguised_pct"] = (out["disguised_nulls"] / len(df) * 100).round(2)
    return out


def clean_transactions(raw):
    """Clean the raw transactions table.

    Steps: lowercase columns -> disguised nulls to real nulls -> enforce types
    -> deduplicate on a composite key (deterministically) -> flag and impute.
    Returns (clean_df, metrics).
    """
    df = raw.copy()
    df.columns = df.columns.str.lower()
    metrics = {"rows_extracted": len(df)}

    # Disguised nulls (counted on the raw text before converting)
    metrics["disguised_amount_nulls"] = int(df["amount"].isin(["-999", "-999.0"]).sum())
    metrics["disguised_region_nulls"] = int(df["region"].isin(config.DISGUISED_NULLS).sum())

    df["region"] = df["region"].where(~df["region"].isin(config.DISGUISED_NULLS), np.nan)
    amount = pd.to_numeric(df["amount"], errors="coerce")
    df["amount"] = amount.mask(amount == config.AMOUNT_SENTINEL).astype("float64")

    # Types
    df["txn_id"] = df["txn_id"].astype("int64")
    df["customer_id"] = df["customer_id"].astype("int64")
    df["txn_ts"] = pd.to_datetime(df["txn_ts"], errors="coerce")
    df["category"] = df["category"].astype("category")
    df["region"] = df["region"].astype("category")

    # Deduplicate: sort first so the surviving copy is the same on every run
    df = (df.sort_values(["txn_id", "loaded_at", "source_file"])
            .drop_duplicates(subset=config.DEDUP_KEY, keep="first")
            .reset_index(drop=True))
    metrics["duplicates_removed"] = metrics["rows_extracted"] - len(df)
    metrics["rows_after_cleaning"] = len(df)

    # Flag, then impute: category median for amounts, UNKNOWN for regions
    df["amount_was_imputed"] = df["amount"].isna()
    df["region_was_missing"] = df["region"].isna()
    df["amount"] = df["amount"].fillna(
        df.groupby("category", observed=True)["amount"].transform("median"))
    df["region"] = df["region"].astype("object").fillna("UNKNOWN").astype("category")

    metrics["amounts_imputed"] = int(df["amount_was_imputed"].sum())
    metrics["regions_marked_unknown"] = int(df["region_was_missing"].sum())
    return df, metrics


def prepare_telemetry(tel):
    """Normalise column names and sort by device and time."""
    tel = tel.copy()
    tel.columns = tel.columns.str.lower()
    return tel.sort_values(["device_id", "ts"]).reset_index(drop=True)
