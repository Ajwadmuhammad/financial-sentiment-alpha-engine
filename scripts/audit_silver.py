import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import duckdb  # noqa: E402
from alpha_engine.config.settings import AppConfig  # noqa: E402

silver = AppConfig.load().storage.silver_path
conn = duckdb.connect(database=":memory:")

print("=== SILVER LAKEHOUSE PARQUET AUDIT ===")
for pf in sorted(silver.glob("*.parquet")):
    count = conn.execute(f"SELECT count(*) FROM '{pf}'").fetchone()[0]
    cols = [col[0] for col in conn.execute(f"DESCRIBE SELECT * FROM '{pf}'").fetchall()]
    print(f"{pf.name}: {count} records | Columns ({len(cols)}): {cols}")
