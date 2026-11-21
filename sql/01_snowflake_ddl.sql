/* ============================================================================
   Automated Telemetry & Financial Anomaly Detection Pipeline
   Deliverable 1: Snowflake DDL scripts

   Run order: Sections 1 to 5 once at setup, Section 6 after the Python
   pipeline has written the curated tables, Section 7 for the audit log view.
   Run each statement with Run All in a Snowsight worksheet.
   ============================================================================ */


/* ----------------------------------------------------------------------------
   1. Warehouse (compute) -- smallest size, suspends itself after 60 seconds
   ---------------------------------------------------------------------------- */
CREATE WAREHOUSE IF NOT EXISTS PIPELINE_WH
    WAREHOUSE_SIZE      = 'XSMALL'
    AUTO_SUSPEND        = 60
    AUTO_RESUME         = TRUE
    INITIALLY_SUSPENDED = TRUE;

USE WAREHOUSE PIPELINE_WH;


/* ----------------------------------------------------------------------------
   2. Databases and schemas
      RAW_DB       : data exactly as it arrived (never modified)
      ANALYTICS_DB : cleaned, scored data and the audit log
   ---------------------------------------------------------------------------- */
CREATE DATABASE IF NOT EXISTS RAW_DB;
CREATE DATABASE IF NOT EXISTS ANALYTICS_DB;

CREATE SCHEMA IF NOT EXISTS RAW_DB.STAGING_SCHEMA;
CREATE SCHEMA IF NOT EXISTS ANALYTICS_DB.CURATED_SCHEMA;
CREATE SCHEMA IF NOT EXISTS ANALYTICS_DB.AUDIT_SCHEMA;


/* ----------------------------------------------------------------------------
   3. File formats and internal stage
      NULL_IF = () so text such as 'N/A' is NOT silently converted to NULL;
      disguised nulls must reach the Python profiling step untouched.
   ---------------------------------------------------------------------------- */
USE DATABASE RAW_DB;
USE SCHEMA STAGING_SCHEMA;

CREATE OR REPLACE FILE FORMAT CSV_FMT
    TYPE                         = CSV
    SKIP_HEADER                  = 1
    FIELD_OPTIONALLY_ENCLOSED_BY = '"'
    NULL_IF                      = ();

CREATE OR REPLACE FILE FORMAT JSON_FMT
    TYPE = JSON;

CREATE OR REPLACE STAGE RAW_STAGE;


/* ----------------------------------------------------------------------------
   4. Raw tables (all STRING so dirty values load without errors)
   ---------------------------------------------------------------------------- */
CREATE OR REPLACE TABLE RAW_TRANSACTIONS (
    TXN_ID       STRING,
    CUSTOMER_ID  STRING,
    TXN_TS       STRING,
    CATEGORY     STRING,
    REGION       STRING,
    AMOUNT       STRING,
    SOURCE_FILE  STRING,
    LOADED_AT    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);

CREATE OR REPLACE TABLE RAW_TELEMETRY (
    V            VARIANT,
    SOURCE_FILE  STRING,
    LOADED_AT    TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()
);


/* ----------------------------------------------------------------------------
   5. Load staged files into the raw tables
      Files are uploaded to the stage first (PUT, done from Python):
        @RAW_STAGE/transactions/   and   @RAW_STAGE/telemetry/
      COPY INTO remembers which files it has loaded, so re-running it does not
      load the same file twice.
   ---------------------------------------------------------------------------- */
COPY INTO RAW_TRANSACTIONS
    (TXN_ID, CUSTOMER_ID, TXN_TS, CATEGORY, REGION, AMOUNT, SOURCE_FILE)
FROM (
    SELECT $1, $2, $3, $4, $5, $6, METADATA$FILENAME
    FROM @RAW_STAGE/transactions/
)
FILE_FORMAT = (FORMAT_NAME = 'CSV_FMT');

COPY INTO RAW_TELEMETRY (V, SOURCE_FILE)
FROM (
    SELECT $1, METADATA$FILENAME
    FROM @RAW_STAGE/telemetry/
)
FILE_FORMAT = (FORMAT_NAME = 'JSON_FMT');


/* ----------------------------------------------------------------------------
   6. Audit log table (Deliverable 3)
      One row per source per pipeline run.
      The curated tables TRANSACTIONS_SCORED and TELEMETRY_SCORED are created
      by the Python step (write_pandas with auto_create_table and overwrite).
   ---------------------------------------------------------------------------- */
USE DATABASE ANALYTICS_DB;
USE SCHEMA AUDIT_SCHEMA;

CREATE TABLE IF NOT EXISTS PIPELINE_AUDIT_LOG (
    RUN_ID                STRING,
    RUN_TS                TIMESTAMP_NTZ,
    BATCH_ID              STRING,
    SOURCE_NAME           STRING,
    ROWS_EXTRACTED        NUMBER,
    ROWS_AFTER_CLEANING   NUMBER,
    DUPLICATES_REMOVED    NUMBER,
    DISGUISED_NULLS_FOUND NUMBER,
    AMOUNT_NULL_PCT       FLOAT,
    REGION_NULL_PCT       FLOAT,
    VALUES_IMPUTED        NUMBER,
    ANOMALIES_CRITICAL    NUMBER,
    ANOMALIES_REVIEW      NUMBER,
    SCHEMA_FILES_CHECKED  NUMBER,
    SCHEMA_FAILURES       NUMBER,
    STATUS                STRING
);


/* ----------------------------------------------------------------------------
   7. Analytical views using window functions
   ---------------------------------------------------------------------------- */
USE SCHEMA ANALYTICS_DB.CURATED_SCHEMA;

-- 7a. Top 10 critical anomalies per category (ROW_NUMBER)
CREATE OR REPLACE VIEW ANALYTICS_DB.CURATED_SCHEMA.V_TOP_ANOMALIES_BY_CATEGORY AS
WITH ranked AS (
    SELECT
        CATEGORY, TXN_ID, CUSTOMER_ID, TXN_TS, REGION, AMOUNT, MOD_Z, SEVERITY,
        ROW_NUMBER() OVER (
            PARTITION BY CATEGORY
            ORDER BY ABS(MOD_Z) DESC, TXN_ID
        ) AS RANK_IN_CATEGORY
    FROM ANALYTICS_DB.CURATED_SCHEMA.TRANSACTIONS_SCORED
    WHERE SEVERITY = 2
)
SELECT * FROM ranked WHERE RANK_IN_CATEGORY <= 10;


-- 7b. Weekly trend per category with week-over-week change (LAG)
--     and running total (SUM OVER)
CREATE OR REPLACE VIEW ANALYTICS_DB.CURATED_SCHEMA.V_WEEKLY_ANOMALY_TREND AS
WITH weekly AS (
    SELECT
        CATEGORY,
        DATE_TRUNC('WEEK', TXN_TS)::DATE            AS WEEK_START,
        COUNT(*)                                    AS TXN_COUNT,
        SUM(IFF(SEVERITY = 2, 1, 0))                AS CRITICAL_COUNT,
        ROUND(SUM(IFF(SEVERITY = 2, AMOUNT, 0)), 2) AS CRITICAL_AMOUNT
    FROM ANALYTICS_DB.CURATED_SCHEMA.TRANSACTIONS_SCORED
    GROUP BY 1, 2
),
with_lag AS (
    SELECT
        *,
        LAG(CRITICAL_COUNT) OVER (
            PARTITION BY CATEGORY ORDER BY WEEK_START
        ) AS PREV_WEEK_CRITICAL,
        SUM(CRITICAL_COUNT) OVER (
            PARTITION BY CATEGORY ORDER BY WEEK_START
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        ) AS RUNNING_CRITICAL
    FROM weekly
)
SELECT
    CATEGORY,
    WEEK_START,
    TXN_COUNT,
    CRITICAL_COUNT,
    ROUND(100.0 * CRITICAL_COUNT / TXN_COUNT, 3)           AS CRITICAL_RATE_PCT,
    CRITICAL_AMOUNT,
    PREV_WEEK_CRITICAL,
    CRITICAL_COUNT - PREV_WEEK_CRITICAL                    AS WOW_CHANGE,
    ROUND(100.0 * (CRITICAL_COUNT - PREV_WEEK_CRITICAL)
          / NULLIF(PREV_WEEK_CRITICAL, 0), 1)              AS WOW_CHANGE_PCT,
    RUNNING_CRITICAL
FROM with_lag;


-- 7c. One-row-per-category summary ranked by money at risk (RANK)
CREATE OR REPLACE VIEW ANALYTICS_DB.CURATED_SCHEMA.V_ANOMALY_SUMMARY AS
SELECT
    CATEGORY,
    COUNT(*)                                                    AS TXN_COUNT,
    SUM(IFF(SEVERITY = 2, 1, 0))                                AS CRITICAL_COUNT,
    SUM(IFF(SEVERITY = 1, 1, 0))                                AS REVIEW_COUNT,
    ROUND(100.0 * SUM(IFF(SEVERITY = 2, 1, 0)) / COUNT(*), 3)   AS CRITICAL_RATE_PCT,
    ROUND(SUM(IFF(SEVERITY = 2, AMOUNT, 0)), 2)                 AS CRITICAL_AMOUNT,
    ROUND(100.0 * SUM(IFF(SEVERITY = 2, AMOUNT, 0))
          / SUM(SUM(IFF(SEVERITY = 2, AMOUNT, 0))) OVER (), 1)  AS PCT_OF_ALL_CRITICAL_AMOUNT,
    RANK() OVER (ORDER BY SUM(IFF(SEVERITY = 2, AMOUNT, 0)) DESC) AS AMOUNT_RANK
FROM ANALYTICS_DB.CURATED_SCHEMA.TRANSACTIONS_SCORED
GROUP BY CATEGORY;


-- 7d. Top 5 latency spikes per region (ROW_NUMBER); high-side spikes only
CREATE OR REPLACE VIEW ANALYTICS_DB.CURATED_SCHEMA.V_TOP_TELEMETRY_ANOMALIES AS
WITH ranked AS (
    SELECT
        REGION, DEVICE_ID, TS, LATENCY_MS, LAT_MOD_Z,
        LAT_ROLL_MEAN, LAT_ROLL_STD, CPU_PCT,
        ROW_NUMBER() OVER (
            PARTITION BY REGION
            ORDER BY LAT_MOD_Z DESC, DEVICE_ID, TS
        ) AS RANK_IN_REGION
    FROM ANALYTICS_DB.CURATED_SCHEMA.TELEMETRY_SCORED
    WHERE FLAG_LATENCY AND LAT_MOD_Z > 0
)
SELECT * FROM ranked WHERE RANK_IN_REGION <= 5;


/* ----------------------------------------------------------------------------
   8. Verification queries
   ---------------------------------------------------------------------------- */
-- SELECT COUNT(*), HASH_AGG(*) FROM ANALYTICS_DB.CURATED_SCHEMA.TRANSACTIONS_SCORED;  -- idempotency fingerprint
-- SELECT * FROM ANALYTICS_DB.CURATED_SCHEMA.V_ANOMALY_SUMMARY ORDER BY AMOUNT_RANK;
-- SELECT * FROM ANALYTICS_DB.AUDIT_SCHEMA.PIPELINE_AUDIT_LOG ORDER BY RUN_TS DESC;

-- Save credits when finished:
-- ALTER WAREHOUSE PIPELINE_WH SUSPEND;
