# Automated Telemetry & Financial Anomaly Detection Pipeline

End-to-end pipeline: raw logs are loaded into Snowflake, scored with vectorized
anomaly detection in Pandas and NumPy, and written back to a curated Snowflake
layer where SQL window-function views rank the anomalies.

## Repository structure

- `sql/` Snowflake DDL, loads, audit table and analytical views
- `pipeline/` modular Python package (run instructions in its README)
- `scripts/` synthetic data generator
- `notebooks/` development notebooks (Google Colab)
- `docs/` project report (Word)
- `data/` generated locally, not stored in this repository

## Results

- 1.2M transactions and 50k telemetry rows processed
- Critical-level detection: precision 0.935, recall 0.986
- 1.2M rows scored in 0.045 s with NumPy (11x faster than a Python loop)
- Re-running the same batch gives an identical table (idempotent)

## Reproduce

1. Generate the synthetic data (fixed seeds, identical every run):

        pip install numpy pandas
        python scripts/generate_data.py

2. Run `sql/01_snowflake_ddl.sql` in Snowsight to create the warehouse,
   databases, stage, raw tables and views.
3. Run the pipeline (see `pipeline/README.md`).

The data is synthetic and contains planted anomalies, disguised nulls,
duplicates and a schema-drifted file so the pipeline can be evaluated against
known ground truth.
