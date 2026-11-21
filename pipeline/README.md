# Automated Telemetry & Financial Anomaly Detection Pipeline

Python package for Deliverable 2. Run `01_snowflake_ddl.sql` in Snowsight first
(sections 1 to 5) so the raw tables exist and are loaded.

| Module | Role |
|---|---|
| `config.py` | Connection names, data quality rules, statistical parameters |
| `ingestion.py` | Schema validation of source files, upload to the internal stage |
| `profiling.py` | Null/disguised-null profiling, type enforcement, deduplication, imputation |
| `scoring.py` | Vectorized modified Z-score, IQR, severity, rolling telemetry features |
| `snowflake_io.py` | Connect, Arrow extract, `write_pandas` bulk load, idempotency fingerprint |
| `audit.py` | Data quality audit log table and per-run rows |
| `benchmark.py` | Vectorized NumPy vs Python loop vs `iterrows` |
| `run_pipeline.py` | Orchestrates the whole run |

## Run

    pip install -r requirements.txt
    export SNOWFLAKE_ACCOUNT=ORGNAME-ACCOUNTNAME
    export SNOWFLAKE_USER=YOUR_USER
    python run_pipeline.py --batch-id BATCH_2026_11_17 \
        --schema-check "data/transactions/*.csv" --schema-check "data/drift/*.csv" \
        --benchmark

The password is read from `SNOWFLAKE_PASSWORD` or typed at a prompt.
Re-running with the same batch id rebuilds the curated tables from scratch
(`overwrite=True`), so the result is identical and has no duplicate records.
In Google Colab, upload the folder, `pip install` the requirements, and run the
same command with `!python run_pipeline.py ...`.
