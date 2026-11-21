"""End-to-end pipeline: extract -> profile/clean -> score -> load curated -> audit.

Usage (after the raw tables are loaded, see 01_snowflake_ddl.sql):
    export SNOWFLAKE_ACCOUNT=ORG-ACCOUNT SNOWFLAKE_USER=YOURUSER
    python run_pipeline.py --batch-id BATCH_2026_11_17 \
        --schema-check "data/transactions/*.csv" --schema-check "data/drift/*.csv"
"""
import argparse
import time

import audit
import ingestion
import profiling
import scoring
import snowflake_io as sio


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--batch-id", required=True)
    p.add_argument("--schema-check", action="append", default=[],
                   help="glob of source CSV files to validate (repeatable)")
    p.add_argument("--benchmark", action="store_true", help="also run the benchmark")
    args = p.parse_args()

    run_id = audit.new_run_id()
    conn = sio.connect()

    print("1/6 schema check")
    paths = [f for pat in args.schema_check for f in ingestion.find_files(pat)]
    _, schema_results = ingestion.validate_files(paths)

    print("2/6 extract")
    raw_tx = sio.extract_transactions(conn)
    raw_tel = sio.extract_telemetry(conn)

    print("3/6 profile and clean")
    tx, metrics = profiling.clean_transactions(raw_tx)
    tel = profiling.prepare_telemetry(raw_tel)

    print("4/6 score")
    t0 = time.perf_counter()
    tx = scoring.score_transactions(tx)
    tel = scoring.score_telemetry(tel)
    print(f"    scored {len(tx):,} + {len(tel):,} rows in {time.perf_counter() - t0:.3f} s")

    print("5/6 write curated tables")
    sio.write_curated(conn, tx, "TRANSACTIONS_SCORED", args.batch_id)
    sio.write_curated(conn, tel, "TELEMETRY_SCORED", args.batch_id)

    print("6/6 audit log")
    audit.log_transactions(conn, run_id, args.batch_id, metrics, tx, schema_results)
    audit.log_telemetry(conn, run_id, args.batch_id, len(raw_tel), tel)

    if args.benchmark:
        table, same = benchmark_run(tx)
        print(table.to_string(index=False), "\nidentical results:", same)

    print("fingerprint:", sio.fingerprint(conn, "TRANSACTIONS_SCORED"))
    conn.close()


def benchmark_run(tx):
    import benchmark
    return benchmark.run_benchmark(tx)


if __name__ == "__main__":
    main()
