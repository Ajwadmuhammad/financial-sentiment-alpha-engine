"""SEC EDGAR full filing index + document download (Phase 4R B1). Append-only, resumable.

Usage:
    python scripts/run_sec_documents.py                    # all universe tickers
    python scripts/run_sec_documents.py --tickers AAPL --index-only
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from alpha_engine.ingestion.sec_documents import SecDocumentIngestor  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--index-only", action="store_true")
    a = ap.parse_args()
    print(json.dumps(SecDocumentIngestor().run(a.tickers, download=not a.index_only), indent=2))


if __name__ == "__main__":
    main()
