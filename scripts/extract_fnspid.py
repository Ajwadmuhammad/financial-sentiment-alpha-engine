"""Extract universe tickers from the FNSPID news CSV into Bronze news snapshots (Phase 4R B3).

Source : Hugging Face dataset Zihan1004/FNSPID, files Stock_news/All_external.csv and
         Stock_news/nasdaq_exteral_data.csv (sic)
Licence: CC BY-NC 4.0 (non-commercial research use with attribution). Do not redistribute
         as part of the project repository (SRS §5.4).
Citation: Dong, Fan & Peng (2024), "FNSPID: A Comprehensive Financial News Dataset in Time
          Series", arXiv:2402.06698.

The full CSV is read as untrusted data with the csv module only (no code execution). Matching
rows (universe tickers, publication date within the configured study windows) are written
verbatim (all original columns) as append-only snapshots:
    bronze/financial_news/<TICKER>_news.<stamp>.json   with source = "FNSPID"
A summary JSON is written next to them. The full CSV is not kept in Bronze.

Usage:
    python -I scripts/extract_fnspid.py <path-to-All_external.csv>
    python -I scripts/extract_fnspid.py <path-to-nasdaq_exteral_data.csv> --date-only

--date-only keeps only the calendar date of each timestamp (raw value preserved in publication_raw), so
the article becomes actionable at the first session strictly after that date. Used for the NASDAQ file,
whose times are rounded and cannot be trusted at intraday precision (no look-ahead).
"""

import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from alpha_engine.config.settings import AppConfig  # noqa: E402
from alpha_engine.utils.bronze_io import utc_stamp, write_json_snapshot  # noqa: E402

SOURCE = "FNSPID"
LICENCE = "CC BY-NC 4.0"
CITATION = "Dong, Fan & Peng (2024). FNSPID: A Comprehensive Financial News Dataset in Time Series. arXiv:2402.06698"
# Not repeated inside fnspid_raw: the pandas index column, the full Article (stored once in article_text)
# and the dataset's machine-generated summaries (derivable, and they would roughly triple Bronze size).
DROP_FROM_RAW = {"Unnamed: 0", "Article", "Lsa_summary", "Luhn_summary", "Textrank_summary", "Lexrank_summary"}
ORIGIN_BASE = "https://huggingface.co/datasets/Zihan1004/FNSPID/blob/main/Stock_news/"


def main(csv_path: str, date_only: bool = False) -> None:
    ORIGIN = ORIGIN_BASE + Path(csv_path).name
    hours = Counter()
    cfg = AppConfig.load()
    tickers = {t.upper() for t in cfg.universe.tickers}
    # Sources use the symbol in force at publication time: map 2019 symbols / class notation
    # (e.g. FB -> META, BRK.B -> BRK-B) onto the universe ticker.
    from alpha_engine.engineering.entity_mapper import load_universe
    alias_sym = {}
    for t, e in load_universe().items():
        for s in {t, t.replace("-", "."), t.replace("-", ""), (e.ticker_2019 or t).upper()}:
            alias_sym[s.upper()] = t
    start = cfg.universe.research_period.start_date
    end = cfg.universe.extended_period.end_date
    csv.field_size_limit(2 ** 31 - 1)

    retrieval = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    # Matching rows are spooled to per-ticker JSONL files so memory stays bounded by one ticker at a time.
    spool = cfg.storage.cache_path / "fnspid_spool" / Path(csv_path).stem
    spool.mkdir(parents=True, exist_ok=True)
    for f in spool.glob("*.jsonl"):
        f.unlink()  # spool files are scratch copies of this run only
    handles = {}
    counts = Counter()
    stats = Counter()
    all_years = Counter()
    with open(csv_path, "r", encoding="utf-8", errors="replace", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader)
        col = {h: i for i, h in enumerate(header)}
        for row in reader:
            stats["rows_scanned"] += 1
            if len(row) != len(header):
                stats["malformed_rows"] += 1
                continue
            raw_sym = row[col["Stock_symbol"]].strip().upper()
            date = row[col["Date"]].strip()
            all_years[date[:4]] += 1
            sym = alias_sym.get(raw_sym)
            if sym not in tickers:
                continue
            stats["universe_rows_any_date"] += 1
            if not (start <= date[:10] <= end):
                stats["universe_rows_outside_window"] += 1
                continue
            hours[date[11:13]] += 1
            raw = {h: row[i] for h, i in col.items() if h not in DROP_FROM_RAW}
            headline = raw.get("Article_title", "").strip()
            item = {
                "source": SOURCE,
                "ticker": sym,
                "headline": headline,
                "publisher": raw.get("Publisher") or None,
                "author": raw.get("Author") or None,
                "publication_timestamp": date[:10] if date_only else date,
                "publication_raw": date,
                "document_url": raw.get("Url") or None,
                "article_text": row[col["Article"]] if "Article" in col and row[col["Article"]] else None,
                "fnspid_raw": raw,  # verbatim original columns (Article kept once, in article_text)
                "licence": LICENCE,
                "source_file": Path(csv_path).name,
                "timestamp_policy": "date_only" if date_only else "as_published",
                "retrieval_timestamp": retrieval,
                "content_hash": hashlib.sha256(f"{sym}:{date}:{headline}".encode("utf-8")).hexdigest(),
                "is_authentic": True,
            }
            if sym not in handles:
                handles[sym] = open(spool / f"{sym}.jsonl", "w", encoding="utf-8")
            handles[sym].write(json.dumps(item) + "\n")
            counts[sym] += 1
            if stats["rows_scanned"] % 2_000_000 == 0:
                print(f"scanned {stats['rows_scanned']:,} rows", flush=True)

    for h in handles.values():
        h.close()
    stamp = utc_stamp()
    news_dir = cfg.storage.bronze_path / "financial_news"
    per_ticker = {}
    for sym in sorted(tickers):
        f = spool / f"{sym}.jsonl"
        items = [json.loads(l) for l in open(f, encoding="utf-8")] if f.exists() else []
        years = Counter(i["publication_timestamp"][:4] for i in items)
        per_ticker[sym] = {"rows": len(items), "by_year": dict(sorted(years.items()))}
        if items:
            write_json_snapshot(news_dir, f"{sym}_news", {
                "ticker": sym, "source": SOURCE, "licence": LICENCE, "citation": CITATION, "origin": ORIGIN,
                "retrieval_timestamp": retrieval, "record_count": len(items), "news": items,
            }, stamp)
        del items
        if f.exists():
            f.unlink()
    summary = {"source": SOURCE, "licence": LICENCE, "citation": CITATION, "origin": ORIGIN,
               "csv_bytes": Path(csv_path).stat().st_size, "window": [start, end],
               "date_only": date_only, "universe_rows_by_utc_hour": dict(sorted(hours.items())),
               "stats": dict(stats), "dataset_rows_by_year": dict(sorted(all_years.items())),
               "per_ticker": per_ticker}
    write_json_snapshot(news_dir / "_source_summaries", "FNSPID_extract_summary", summary, stamp)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main(sys.argv[1], date_only="--date-only" in sys.argv[2:])
