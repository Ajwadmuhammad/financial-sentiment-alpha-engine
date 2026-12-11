"""Run multi-source ingestion into Bronze (append-only snapshots; never overwrites).

Usage:
    python scripts/run_ingestion.py                       # all sources
    python scripts/run_ingestion.py --sources news sec    # subset
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from alpha_engine.ingestion.coordinator import IngestionCoordinator  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sources", nargs="*", choices=["prices", "sec", "news", "reddit", "factors"])
    ap.add_argument("--tickers", nargs="*")
    args = ap.parse_args()
    results = IngestionCoordinator().run_development_ingestion(tickers=args.tickers, sources=args.sources)
    print(json.dumps(results, indent=2, default=str))


if __name__ == "__main__":
    main()
