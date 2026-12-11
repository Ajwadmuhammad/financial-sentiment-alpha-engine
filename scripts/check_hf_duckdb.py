import duckdb
from pathlib import Path

url = "https://huggingface.co/api/datasets/ashraq/financial-news/parquet/default/train/0.parquet"
tickers = ("AAPL", "MSFT", "NVDA", "JPM", "AMZN", "XOM", "JNJ", "TSLA")

print("Querying remote parquet via DuckDB...")
query = f"""
SELECT stock, count(*) as count, min(date) as min_date, max(date) as max_date 
FROM read_parquet('{url}') 
WHERE stock IN {tickers} 
GROUP BY stock
ORDER BY count DESC
"""
res = duckdb.query(query).df()
print(res)
