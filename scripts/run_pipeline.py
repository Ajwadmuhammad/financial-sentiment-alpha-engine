"""One-command pipeline (SRS FR-25): stored raw data + config + seed -> all outputs.

Stages (run in this order; pick a subset with --stages):
  ingest    network: prices, SEC, news (RSS + archive), factors, Reddit (if credentials). Append-only.
  silver    Bronze (all snapshots) -> Silver tables (deterministic)
  gold      Silver -> Gold v2 sentiment (FinBERT + Loughran-McDonald; resumable, cached)
  evaluate  FinBERT / LM / embedding evaluation on Financial PhraseBank (FR-13/FR-14), if present
  signals   Gold v2 -> events, abnormal returns, daily panel, event study / IC tables
  backtest  panel -> long/short backtests, cost sensitivity, walk-forward
  report    figures + reports/FINAL_RESEARCH_REPORT.md + run manifest + docs/DATA_COVERAGE.md

Reproduction from stored data (no network):
    python scripts/run_pipeline.py --stages silver gold signals backtest report
"""

import argparse
import json
import random
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

ALL = ["ingest", "silver", "gold", "evaluate", "signals", "backtest", "report"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stages", nargs="*", default=["silver", "gold", "evaluate", "signals", "backtest", "report"],
                    choices=ALL)
    ap.add_argument("--gold-max-seconds", type=float, default=None,
                    help="stop Gold v2 scoring after N seconds (resumable); default: run to completion")
    a = ap.parse_args()

    import numpy as np
    from alpha_engine.config.settings import AppConfig
    cfg = AppConfig.load()
    random.seed(cfg.evaluation.seed)
    np.random.seed(cfg.evaluation.seed)
    try:
        import torch
        torch.manual_seed(cfg.evaluation.seed)
        torch.set_num_threads(min(2, cfg.hardware.max_worker_threads))
    except Exception:  # noqa: BLE001
        pass

    log = {}
    for st in [s for s in ALL if s in a.stages]:
        t0 = time.time()
        print(f"=== stage: {st}", flush=True)
        if st == "ingest":
            from alpha_engine.ingestion.coordinator import IngestionCoordinator
            log[st] = IngestionCoordinator(cfg).run_development_ingestion(
                sources=["prices", "sec", "news", "reddit", "factors"])["source_status"]
            from alpha_engine.ingestion.factors import FamaFrenchIngestor
            FamaFrenchIngestor(cfg).build_silver()
        elif st == "silver":
            from alpha_engine.engineering.cleaner import SilverDataCleaner
            from alpha_engine.ingestion.factors import FamaFrenchIngestor
            SilverDataCleaner(cfg).run_all()
            FamaFrenchIngestor(cfg).build_silver()
            log[st] = "ok"
        elif st == "gold":
            from alpha_engine.sentiment.gold_v2 import GoldV2Builder
            log[st] = GoldV2Builder(cfg).build(max_seconds=a.gold_max_seconds)
        elif st == "evaluate":
            from alpha_engine.sentiment.evaluation import evaluate
            res = evaluate(cfg)
            log[st] = res.get("status", "ok")
        elif st == "signals":
            from alpha_engine.signals.pipeline import run_signals
            log[st] = run_signals(cfg)
        elif st == "backtest":
            from alpha_engine.backtesting.pipeline import run_backtests
            log[st] = run_backtests(cfg)
        elif st == "report":
            subprocess.run([sys.executable, str(ROOT / "scripts" / "audit_coverage.py")], check=True)
            from alpha_engine.reporting.report import generate
            log[st] = str(generate(cfg))
        print(f"=== {st} done in {time.time() - t0:.0f}s", flush=True)
    print(json.dumps(log, indent=2, default=str))


if __name__ == "__main__":
    main()
