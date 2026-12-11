"""
Phase 4 — Full Sentiment Processing Script.

Runs FinBERT + Loughran-McDonald scoring on all Silver news and SEC records.
Incremental dedup ensures already-processed records are skipped.
"""

import sys
import time
from pathlib import Path

# Ensure project is importable
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from alpha_engine.sentiment.engine import SentimentProcessingEngine

if __name__ == "__main__":
    print("=" * 65)
    print("PHASE 4 — FULL SENTIMENT PROCESSING RUN")
    print("=" * 65)
    t_start = time.time()

    engine = SentimentProcessingEngine()
    result = engine.process_records(
        max_news_records=None,  # All 234 news records
        max_sec_records=None    # All 206 SEC records
    )

    elapsed = time.time() - t_start
    print("\n--- PROCESSING COMPLETE ---")
    print(f"  News processed  : {result['news_processed']}")
    print(f"  News skipped    : {result['news_skipped']}")
    print(f"  SEC processed   : {result['sec_processed']}")
    print(f"  SEC skipped     : {result['sec_skipped']}")
    print(f"  Gold total rows : {result['total_gold_records']}")
    print(f"  Duration        : {result['duration_seconds']}s")
    print(f"  Wall-clock time : {elapsed:.1f}s")
    print("-" * 65)
