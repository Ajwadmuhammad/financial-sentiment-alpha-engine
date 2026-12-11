"""Unit tests for DuckDB and Parquet storage layer foundations."""

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from alpha_engine.config.settings import AppConfig


def test_duckdb_in_memory():
    conn = duckdb.connect(database=":memory:")
    result = conn.execute("SELECT 100 as alpha, 'active' as status").df()
    assert len(result) == 1
    assert result.iloc[0]["alpha"] == 100
    assert result.iloc[0]["status"] == "active"


def test_parquet_roundtrip(tmp_path):
    df = pd.DataFrame({
        "ticker": ["AAPL", "MSFT", "NVDA"],
        "sentiment_score": [0.65, 0.45, 0.90],
        "volume": [1000, 2000, 3000]
    })
    parquet_path = tmp_path / "test_sentiment.parquet"
    df.to_parquet(parquet_path, engine="pyarrow", index=False)

    assert parquet_path.exists()

    # Query directly using DuckDB without loading full table into pandas first
    conn = duckdb.connect(database=":memory:")
    query_result = conn.execute(f"SELECT ticker, sentiment_score FROM '{parquet_path}' WHERE sentiment_score > 0.5").df()
    
    assert len(query_result) == 2
    assert set(query_result["ticker"]) == {"AAPL", "NVDA"}
