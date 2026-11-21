"""Snowflake I/O: connect, extract (Arrow), and bulk write-back."""
import getpass
import os

import snowflake.connector
from snowflake.connector.pandas_tools import write_pandas

import config


def connect(database=None, schema=None):
    password = os.environ.get("SNOWFLAKE_PASSWORD") or getpass.getpass("Snowflake password: ")
    return snowflake.connector.connect(
        account=config.ACCOUNT, user=config.USER, password=password,
        warehouse=config.WAREHOUSE, role=config.ROLE,
        database=database or config.RAW_DB, schema=schema or config.STAGING_SCHEMA,
    )


def extract_transactions(conn):
    cur = conn.cursor()
    cur.execute(f"SELECT * FROM {config.RAW_DB}.{config.STAGING_SCHEMA}.RAW_TRANSACTIONS")
    return cur.fetch_pandas_all()          # Apache Arrow transfer


def extract_telemetry(conn):
    cur = conn.cursor()
    cur.execute(f"""
        SELECT V:device_id::INT       AS device_id,
               V:ts::TIMESTAMP_NTZ    AS ts,
               V:cpu_pct::FLOAT       AS cpu_pct,
               V:latency_ms::FLOAT    AS latency_ms,
               V:region::STRING       AS region,
               SOURCE_FILE            AS source_file
        FROM {config.RAW_DB}.{config.STAGING_SCHEMA}.RAW_TELEMETRY""")
    return cur.fetch_pandas_all()


def write_curated(conn, df, table, batch_id, chunk_size=200_000):
    """Bulk-load a DataFrame into ANALYTICS_DB.CURATED_SCHEMA.<table>.

    overwrite=True rebuilds the table on every run, so re-running the same
    batch gives an identical table with no duplicates (idempotency).
    """
    out = df.copy()
    for col in out.select_dtypes(include="category").columns:
        out[col] = out[col].astype(str)
    out = out.rename(columns={"loaded_at": "raw_loaded_at"})
    out["batch_id"] = batch_id
    out.columns = out.columns.str.upper()
    ok, nchunks, nrows, _ = write_pandas(
        conn, out, table_name=table,
        database=config.ANALYTICS_DB, schema=config.CURATED_SCHEMA,
        auto_create_table=True, overwrite=True,
        use_logical_type=True, chunk_size=chunk_size)
    return ok, nrows


def fingerprint(conn, table):
    """Row count and order-independent hash of a curated table (idempotency check)."""
    cur = conn.cursor()
    cur.execute(f"SELECT COUNT(*), HASH_AGG(*) FROM "
                f"{config.ANALYTICS_DB}.{config.CURATED_SCHEMA}.{table}")
    return cur.fetchone()
