"""One-time Finnhub company-news backfill (about one year, free tier) for the 30-stock universe.

Resumable: tickers that already have a backfill snapshot are skipped. Writes a summary to
reports/tables/finnhub_backfill.json. Usage: python scripts/backfill_finnhub.py [--days 400] [TICKER ...]
"""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from alpha_engine.config.settings import AppConfig  # noqa: E402
from alpha_engine.ingestion.finnhub_news import FinnhubNewsIngestor  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tickers", nargs="*")
    ap.add_argument("--days", type=int, default=400)
    a = ap.parse_args()
    cfg = AppConfig.load()
    ing = FinnhubNewsIngestor(cfg)
    if not ing.has_key():
        sys.exit("FINNHUB_API_KEY is not set in .env")
    tickers = [t.upper() for t in (a.tickers or cfg.universe.tickers)]
    res = ing.backfill(tickers, days=a.days)
    out = ROOT / "reports" / "tables" / "finnhub_backfill.json"
    prev = json.loads(out.read_text(encoding="utf-8")) if out.exists() else {"tickers": {}}
    prev["tickers"].update(res)
    prev["updated_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    prev["total_records"] = sum(v["records"] for v in prev["tickers"].values())
    out.write_text(json.dumps(prev, indent=2), encoding="utf-8")
    print(json.dumps({"fetched_now": len(res), "calls": ing.calls, "total_records": prev["total_records"]}))


if __name__ == "__main__":
    main()
