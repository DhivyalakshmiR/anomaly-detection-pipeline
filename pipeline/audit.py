"""Data quality audit log: one row per source per pipeline run."""
import uuid

import config

TABLE = f"{config.ANALYTICS_DB}.{config.AUDIT_SCHEMA}.PIPELINE_AUDIT_LOG"

DDL = f"""
CREATE TABLE IF NOT EXISTS {TABLE} (
    RUN_ID STRING, RUN_TS TIMESTAMP_NTZ, BATCH_ID STRING, SOURCE_NAME STRING,
    ROWS_EXTRACTED NUMBER, ROWS_AFTER_CLEANING NUMBER, DUPLICATES_REMOVED NUMBER,
    DISGUISED_NULLS_FOUND NUMBER, AMOUNT_NULL_PCT FLOAT, REGION_NULL_PCT FLOAT,
    VALUES_IMPUTED NUMBER, ANOMALIES_CRITICAL NUMBER, ANOMALIES_REVIEW NUMBER,
    SCHEMA_FILES_CHECKED NUMBER, SCHEMA_FAILURES NUMBER, STATUS STRING)
"""

INSERT = f"""
INSERT INTO {TABLE}
SELECT %s, CURRENT_TIMESTAMP(), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
"""


def new_run_id():
    return str(uuid.uuid4())


def log_transactions(conn, run_id, batch_id, m, df, schema_results, status="SUCCESS"):
    """m = metrics dict from profiling.clean_transactions; df = scored table."""
    n = m["rows_extracted"]
    row = (
        run_id, batch_id, "TRANSACTIONS",
        n, m["rows_after_cleaning"], m["duplicates_removed"],
        m["disguised_amount_nulls"] + m["disguised_region_nulls"],
        100.0 * m["disguised_amount_nulls"] / n, 100.0 * m["disguised_region_nulls"] / n,
        m["amounts_imputed"] + m["regions_marked_unknown"],
        int((df["severity"] == 2).sum()), int((df["severity"] == 1).sum()),
        len(schema_results), sum(1 for r in schema_results if not r["ok"]),
        status,
    )
    conn.cursor().execute(DDL)
    conn.cursor().execute(INSERT, row)
    return row


def log_telemetry(conn, run_id, batch_id, rows_extracted, tel, status="SUCCESS"):
    row = (
        run_id, batch_id, "TELEMETRY",
        rows_extracted, len(tel), rows_extracted - len(tel),
        0, None, 0.0, 0,
        int((tel["flag_latency"] | tel["flag_cpu"]).sum()), 0,
        0, 0, status,
    )
    conn.cursor().execute(DDL)
    conn.cursor().execute(INSERT, row)
    return row
