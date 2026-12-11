"""Health-check script for Phase 1 verification.

Verifies:
1. Python version >= 3.11
2. Project and Data Lakehouse path accessibility
3. DuckDB query execution
4. PyArrow Parquet roundtrip I/O
5. Configuration loading and centralized logging
"""

import sys
import tempfile
from pathlib import Path

# Add project root to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

def run_health_check() -> bool:
    print("=" * 60)
    print("ALPHA ENGINE - PHASE 1 HEALTH CHECK")
    print("=" * 60)

    all_passed = True

    # 1. Python version check
    py_ver = sys.version_info
    print(f"[1/6] Python Runtime: {py_ver.major}.{py_ver.minor}.{py_ver.micro}")
    if (py_ver.major, py_ver.minor) >= (3, 11):
        print("      PASS: Python version meets requirement (>= 3.11)")
    else:
        print("      FAIL: Python version is below 3.11")
        all_passed = False

    # 2. Config & Logging verification
    try:
        from alpha_engine.config.settings import AppConfig
        from alpha_engine.utils.logging import setup_logger

        config = AppConfig.load()
        logger = setup_logger("health_check", config=config)
        logger.info("Health check logger initialized successfully.")
        print(f"[2/6] Configuration & Logging: PASS (Mode: {config.environment})")
    except Exception as e:
        print(f"[2/6] Configuration & Logging: FAIL ({e})")
        all_passed = False

    # 3. Path & Lakehouse Directory Check
    try:
        data_root = config.storage.data_root
        dirs = [
            config.storage.bronze_path,
            config.storage.silver_path,
            config.storage.gold_path,
            config.storage.cache_path,
            config.storage.logs_path,
        ]
        all_exist = all(d.exists() for d in dirs)
        if all_exist:
            print(f"[3/6] Data Lakehouse Paths: PASS ({data_root})")
            for d in dirs:
                print(f"      - {d.name}: OK")
        else:
            print(f"[3/6] Data Lakehouse Paths: FAIL (Missing subdirectories)")
            all_passed = False
    except Exception as e:
        print(f"[3/6] Data Lakehouse Paths: FAIL ({e})")
        all_passed = False

    # 4. DuckDB Check
    try:
        import duckdb
        conn = duckdb.connect(database=":memory:")
        res = conn.execute("SELECT 42 AS test_val, 'duckdb_ready' AS status").df()
        if res.iloc[0]["test_val"] == 42:
            print(f"[4/6] DuckDB Integration: PASS (v{duckdb.__version__})")
        else:
            print(f"[4/6] DuckDB Integration: FAIL (Unexpected query output)")
            all_passed = False
    except Exception as e:
        print(f"[4/6] DuckDB Integration: FAIL ({e})")
        all_passed = False

    # 5. Parquet / PyArrow I/O Check
    try:
        import pandas as pd
        import pyarrow as pa
        import pyarrow.parquet as pq

        test_df = pd.DataFrame({
            "ticker": ["AAPL", "MSFT"],
            "timestamp": pd.to_datetime(["2024-01-01 09:30:00", "2024-01-01 09:30:00"]),
            "sentiment_score": [0.85, 0.42]
        })
        test_file = config.storage.cache_path / "_healthcheck_test.parquet"
        test_df.to_parquet(test_file, engine="pyarrow", index=False)

        read_df = pd.read_parquet(test_file, engine="pyarrow")
        if len(read_df) == 2 and list(read_df["ticker"]) == ["AAPL", "MSFT"]:
            print(f"[5/6] Parquet / PyArrow I/O: PASS (v{pa.__version__})")
            test_file.unlink(missing_ok=True)
        else:
            print(f"[5/6] Parquet / PyArrow I/O: FAIL (Data mismatch)")
            all_passed = False
    except Exception as e:
        print(f"[5/6] Parquet / PyArrow I/O: FAIL ({e})")
        all_passed = False

    # 6. Hardware & Concurrency Boundaries Check
    try:
        print(f"[6/6] CPU Guardrails: PASS (Workers: {config.hardware.max_worker_threads}, Batch: {config.hardware.batch_size}, Device: {config.hardware.device})")
    except Exception as e:
        print(f"[6/6] CPU Guardrails: FAIL ({e})")
        all_passed = False

    print("=" * 60)
    if all_passed:
        print("ALL HEALTH CHECKS PASSED SUCCESSFULLY.")
    else:
        print("HEALTH CHECK REPORTED FAILURES.")
    print("=" * 60)

    return all_passed

if __name__ == "__main__":
    success = run_health_check()
    sys.exit(0 if success else 1)
