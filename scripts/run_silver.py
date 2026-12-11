"""Rebuild the Silver layer from all Bronze versions (deterministic; SRS FR-25).

Usage:
    python scripts/run_silver.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from alpha_engine.engineering.cleaner import SilverDataCleaner  # noqa: E402


def main():
    summary = SilverDataCleaner().run_all()
    print(json.dumps(summary, indent=2, default=str))


if __name__ == "__main__":
    main()
