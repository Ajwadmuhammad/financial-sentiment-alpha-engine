"""Daily monitoring update: fetch what is new since the last run and refresh every downstream output.

Run once a day after the US close (scheduled by scripts/register_daily_task.ps1), or by hand:
    python scripts/daily_update.py            # incremental update up to today (New York date)
    python scripts/daily_update.py --no-network   # rebuild outputs from stored data only

Steps (each one is incremental; a failure in one source never blocks the others):
  1. prices   last ~30 calendar days per ticker. If the adjusted/unadjusted price ratio changed on overlapping
              dates (a new dividend or split re-based Yahoo's adjusted series), the full history is re-fetched
              for that ticker so adjusted returns never mix bases. Append-only Bronze snapshots.
  2. sec      filing index for all 30 stocks (new snapshot only when a filing appeared) + documents of new
              relevant filings only.
  3. news     Yahoo Finance RSS (recent headlines only; the static archives are not re-downloaded).
  4. factors  Kenneth French daily factors (published monthly; cheap to re-check).
  5. reddit   only if credentials are configured in .env.
  6. silver -> gold (only new texts are scored; cache) -> signals -> backtest -> report.

Evaluation splits are pre-registered and fixed (holdout ends 2026-11-21); data after that date is
monitoring data and only feeds the latest signals and the dashboard.

A lock file prevents two updates from running at once. Every run writes
reports/monitoring/last_update.json and appends to reports/monitoring/update_history.jsonl.
"""

import argparse
import json
import os
import random
import sys
import time
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

MON = ROOT / "reports" / "monitoring"
PRICE_LOOKBACK_DAYS = 30


def _pid_alive(pid: int) -> bool:
    try:
        import psutil
        return psutil.pid_exists(pid)
    except ImportError:  # pragma: no cover
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False


class Lock:
    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        if self.path.exists():
            try:
                pid = int(json.loads(self.path.read_text())["pid"])
            except Exception:  # noqa: BLE001
                pid = -1
            if pid > 0 and _pid_alive(pid):
                raise SystemExit(f"Another update is running (pid {pid}); exiting.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"pid": os.getpid(), "started": datetime.now(timezone.utc).isoformat()}))
        return self

    def __exit__(self, *exc):
        self.path.unlink(missing_ok=True)


def _adj_ratio(df):
    d = df.copy()
    d["date"] = d["date"].astype(str).str[:10]
    return (d["adj_close"] / d["close"]).groupby(d["date"]).last()


def update_prices(cfg, log) -> dict:
    import pandas as pd
    from alpha_engine.ingestion.market_prices import MarketPriceIngestor

    ing = MarketPriceIngestor(cfg)
    silver = cfg.storage.silver_path / "silver_market_prices.parquet"
    old = pd.read_parquet(silver, columns=["ticker", "trading_date", "close", "adj_close"]) if silver.exists() \
        else pd.DataFrame(columns=["ticker", "trading_date", "close", "adj_close"])
    old = old.rename(columns={"trading_date": "date"})
    end_excl = (date.fromisoformat(cfg.universe.extended_period.end_date) + timedelta(days=1)).isoformat()
    out = {}
    for sym in list(dict.fromkeys(cfg.universe.tickers + [cfg.universe.benchmark])):
        prev = old[old["ticker"] == sym]
        try:
            if prev.empty:
                df = ing.fetch_historical_prices(sym, start_date=cfg.universe.research_period.start_date,
                                                 end_date=end_excl)
                out[sym] = {"mode": "full (no history)", "latest": str(df["date"].max())[:10]}
                continue
            last = str(prev["date"].max())[:10]
            start = (date.fromisoformat(last) - timedelta(days=PRICE_LOOKBACK_DAYS)).isoformat()
            df = ing.fetch_historical_prices(sym, start_date=start, end_date=end_excl)
            a, b = _adj_ratio(prev), _adj_ratio(df)
            common = a.index.intersection(b.index)
            rebased = len(common) > 0 and float(((a[common] - b[common]).abs() / a[common]).max()) > 1e-6
            if rebased:
                df = ing.fetch_historical_prices(sym, start_date=cfg.universe.research_period.start_date,
                                                 end_date=end_excl)
            new_days = sorted(set(df["date"].astype(str).str[:10]) - set(prev["date"].astype(str).str[:10]))
            out[sym] = {"mode": "full (re-based by dividend/split)" if rebased else "incremental",
                        "new_sessions": new_days, "latest": str(df["date"].max())[:10]}
        except Exception as e:  # noqa: BLE001
            out[sym] = {"error": str(e)}
            log(f"prices {sym}: {e}")
        time.sleep(0.3)
    return out


def run(no_network: bool) -> dict:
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

    MON.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    rec = {"started_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"), "data_through": cfg.universe.extended_period.end_date,
           "steps": {}, "errors": []}

    def log(msg):
        print(msg, flush=True)

    def step(name, fn):
        t0 = time.time()
        log(f"=== {name}")
        try:
            res = fn()
            rec["steps"][name] = {"status": "ok", "seconds": round(time.time() - t0, 1), "result": res}
        except Exception as e:  # noqa: BLE001
            rec["steps"][name] = {"status": "failed", "seconds": round(time.time() - t0, 1), "error": str(e)}
            rec["errors"].append(f"{name}: {e}")
            log(traceback.format_exc())
        return rec["steps"][name]["status"] == "ok"

    if not no_network:
        step("prices", lambda: update_prices(cfg, log))

        def sec():
            if not cfg.sec.user_agent:
                return "unavailable: SEC_USER_AGENT not configured"
            from alpha_engine.ingestion.sec_documents import SecDocumentIngestor
            res = SecDocumentIngestor(cfg).run(cfg.universe.tickers, download=True, incremental=True)
            return {t: v for t, v in res.items() if v.get("new_or_pending") or "error" in v} or "no new filings"
        step("sec", sec)

        def news():
            from alpha_engine.ingestion.financial_news import FinancialNewsIngestor
            res = FinancialNewsIngestor(cfg).ingest_news_for_tickers(cfg.universe.tickers, include_rss=True,
                                                                     include_archive=False)
            return {t: len(v) for t, v in res.items()}
        step("news_rss", news)

        def finnhub():
            from alpha_engine.ingestion.finnhub_news import FinnhubNewsIngestor
            ing = FinnhubNewsIngestor(cfg)
            if not ing.has_key():
                return "unavailable: FINNHUB_API_KEY not configured"
            # last 7 days each run, so a missed day or two is back-filled; Silver de-duplicates overlaps
            res = ing.daily(cfg.universe.tickers, days=7)
            return {t: v["records"] for t, v in res.items()}
        step("news_finnhub", finnhub)

        def factors():
            from alpha_engine.ingestion.factors import FamaFrenchIngestor
            return FamaFrenchIngestor(cfg).ingest()
        step("factors", factors)

        def reddit():
            from alpha_engine.ingestion.reddit_discourse import RedditIngestor
            r = RedditIngestor(cfg)
            if not r.has_credentials():
                return "unavailable: Reddit API credentials not configured"
            return {t: len(r.ingest_subreddit_discussions(t, limit=20)) for t in cfg.universe.tickers}
        step("reddit", reddit)

    def silver():
        from alpha_engine.engineering.cleaner import SilverDataCleaner
        from alpha_engine.ingestion.factors import FamaFrenchIngestor
        SilverDataCleaner(cfg).run_all()
        FamaFrenchIngestor(cfg).build_silver()
        return "ok"
    if not step("silver", silver):
        rec["errors"].append("downstream stages skipped because Silver failed")
        return rec

    def gold():
        from alpha_engine.sentiment.gold_v2 import GoldV2Builder
        m = GoldV2Builder(cfg).build()
        return {k: m[k] for k in ("rows", "units_total", "complete", "stats")}
    if not step("gold", gold):
        return rec

    def signals():
        from alpha_engine.signals.pipeline import run_signals
        return run_signals(cfg)
    if not step("signals", signals):
        return rec

    def backtest():
        from alpha_engine.backtesting.pipeline import run_backtests
        return run_backtests(cfg)
    if not step("backtest", backtest):
        return rec

    def report():
        import subprocess
        subprocess.run([sys.executable, str(ROOT / "scripts" / "audit_coverage.py")], check=True)
        from alpha_engine.reporting.report import generate
        return str(generate(cfg))
    step("report", report)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-network", action="store_true", help="skip fetching; rebuild outputs from stored data")
    a = ap.parse_args()
    from alpha_engine.config.settings import AppConfig
    lock = AppConfig.load().storage.cache_path / "daily_update.lock"
    t0 = time.time()
    with Lock(lock):
        rec = run(a.no_network)
    rec["finished_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec["seconds"] = round(time.time() - t0, 1)
    rec["status"] = "ok" if not rec["errors"] else "completed_with_errors"
    (MON / "last_update.json").write_text(json.dumps(rec, indent=2, default=str), encoding="utf-8")
    with open(MON / "update_history.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({k: rec[k] for k in ("started_utc", "finished_utc", "seconds", "status",
                                                 "data_through", "errors")}, default=str) + "\n")
    print(json.dumps({k: rec[k] for k in ("status", "seconds", "data_through", "errors")}, indent=2))
    return 0 if rec["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
