"""Ingestion: schema validation of source files and upload to the Snowflake stage."""
import glob
import os

import pandas as pd

import config


def check_schema(path, expected=None):
    """Compare a CSV header with the expected columns (reads the header only)."""
    expected = expected or config.EXPECTED_COLS
    cols = list(pd.read_csv(path, nrows=0).columns)
    missing = [c for c in expected if c not in cols]
    unexpected = [c for c in cols if c not in expected]
    return {
        "file": os.path.basename(path),
        "ok": not missing and not unexpected and cols == expected,
        "missing": missing,
        "unexpected": unexpected,
    }


def validate_files(paths):
    """Check many files. Returns (good_files, results)."""
    results = [check_schema(p) for p in paths]
    good = [p for p, r in zip(paths, results) if r["ok"]]
    for r in results:
        if not r["ok"]:
            print(f"  QUARANTINED {r['file']}: missing={r['missing']} unexpected={r['unexpected']}")
    return good, results


def upload_to_stage(conn, local_paths, stage_subfolder):
    """PUT local files into @RAW_STAGE/<stage_subfolder>/ (files are gzip-compressed)."""
    cur = conn.cursor()
    uploaded = []
    for path in local_paths:
        cur.execute(
            f"PUT file://{os.path.abspath(path)} "
            f"@{config.RAW_DB}.{config.STAGING_SCHEMA}.{config.STAGE}/{stage_subfolder}/ "
            "AUTO_COMPRESS=TRUE"
        )
        uploaded.append(os.path.basename(path))
    return uploaded


def find_files(pattern):
    return sorted(glob.glob(pattern))
