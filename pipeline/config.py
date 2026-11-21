"""Central configuration for the anomaly detection pipeline.

Credentials are never stored in code: the password is read from the
SNOWFLAKE_PASSWORD environment variable or typed in at a prompt.
"""
import os

# --- Snowflake connection ---------------------------------------------------
ACCOUNT = os.environ.get("SNOWFLAKE_ACCOUNT", "")      # e.g. ORGNAME-ACCOUNTNAME
USER = os.environ.get("SNOWFLAKE_USER", "")
WAREHOUSE = "PIPELINE_WH"
ROLE = "ACCOUNTADMIN"

RAW_DB = "RAW_DB"
STAGING_SCHEMA = "STAGING_SCHEMA"
ANALYTICS_DB = "ANALYTICS_DB"
CURATED_SCHEMA = "CURATED_SCHEMA"
AUDIT_SCHEMA = "AUDIT_SCHEMA"
STAGE = "RAW_STAGE"

# --- Data quality rules -----------------------------------------------------
EXPECTED_COLS = ["txn_id", "customer_id", "txn_ts", "category", "region", "amount"]
DISGUISED_NULLS = ["N/A", "NA", "n/a", "NULL", "null", "None", "", "-999", "-999.0"]
AMOUNT_SENTINEL = -999
DEDUP_KEY = ["txn_id", "customer_id", "txn_ts"]

# --- Statistical parameters -------------------------------------------------
MAD_CONSTANT = 0.6745       # makes the modified Z-score comparable to a normal Z-score
Z_THRESHOLD = 3.5           # |modified Z| above this is "critical"
IQR_K = 1.5                 # fence width for the IQR detector ("review" level)
ROLLING_WINDOW = 5          # readings per device for rolling volatility
ROLLING_MIN_PERIODS = 3
