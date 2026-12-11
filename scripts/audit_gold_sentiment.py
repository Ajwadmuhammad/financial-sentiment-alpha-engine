import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import duckdb  # noqa: E402
from alpha_engine.config.settings import AppConfig  # noqa: E402

name = sys.argv[1] if len(sys.argv) > 1 else "gold_financial_sentiment.parquet"
gold_file = AppConfig.load().storage.gold_path / "sentiment" / name
df = duckdb.connect(":memory:").execute(f"SELECT * FROM '{gold_file}'").df()

print("=== GOLD SENTIMENT DATASET AUDIT ===", gold_file)
print("Total rows:", len(df))
print("Columns:", list(df.columns))
print(df.groupby("source").size())
