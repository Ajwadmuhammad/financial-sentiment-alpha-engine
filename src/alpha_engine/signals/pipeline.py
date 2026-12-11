"""Phase 5 orchestration: Gold v2 sentiment -> events -> abnormal returns -> daily panel -> analysis.

Outputs (gold/signals/, each with a .sha256 file):
  events_v2.parquet            one row per text event with z-scores and event CARs
  panel_signals_v2.parquet     daily ticker panel of decayed signals (NaN when no recent events)
  forward_returns_v2.parquet   tradable forward returns / CARs from each close
Tables (reports/tables/): event_study.csv, panel_ic.csv, panel_terciles.csv, incremental.csv
"""

import json
from pathlib import Path
from typing import Dict

import numpy as np
import pandas as pd

from alpha_engine.config.settings import PROJECT_ROOT, AppConfig
from alpha_engine.sentiment.gold_v2 import file_sha256
from alpha_engine.signals import analysis
from alpha_engine.signals.events import PANEL_FAMILIES, build_events, build_panel
from alpha_engine.signals.returns import abnormal_return_inputs, event_cars, forward_abnormal_panel, load_returns
from alpha_engine.utils.logging import setup_logger


def write_with_checksum(df: pd.DataFrame, path: Path) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, engine="pyarrow", index=False)
    digest = file_sha256(path)
    path.with_suffix(path.suffix + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="utf-8")
    return digest


def attach_event_cars(events: pd.DataFrame, rets: pd.DataFrame, ff: pd.DataFrame, config: AppConfig) -> pd.DataFrame:
    horizons = config.evaluation.horizons_trading_days
    tickers = sorted(set(events["ticker"]) & set(rets.columns))
    inp = abnormal_return_inputs(rets, ff, config, tickers)
    pos_map = {d: i for i, d in enumerate(rets.index)}
    parts = []
    for t in tickers:
        e = events[events["ticker"] == t].copy()
        pos = e["actionable_trading_date"].map(pos_map)
        has = pos.notna()
        cars = event_cars(pos[has].astype(int).to_numpy(), inp[t], horizons)
        for k, v in cars.items():
            e[k] = np.nan
            e.loc[has, k] = v
        parts.append(e)
    return pd.concat(parts, ignore_index=True)


def run_signals(config: AppConfig = None) -> Dict:
    config = config or AppConfig.load()
    log = setup_logger("signals", config=config)
    gold = pd.read_parquet(config.storage.gold_path / "sentiment" / "gold_sentiment_v2.parquet")
    rets, ff = load_returns(config)
    horizons = config.evaluation.horizons_trading_days
    mn = config.signals.min_names_cross_section

    events = build_events(config, gold)
    events = attach_event_cars(events, rets, ff, config)
    tickers = [t for t in config.universe.tickers if t in rets.columns]
    panel = build_panel(config, events, list(rets.index), tickers)
    fwd = forward_abnormal_panel(rets[tickers + ["SPY"]], ff, config, horizons, model="ff")
    fwd_mm = forward_abnormal_panel(rets[tickers + ["SPY"]], ff, config, horizons, model="mm")
    fwd = fwd.merge(fwd_mm[[c for c in fwd_mm.columns if c.startswith("car_mm")] + ["trading_date", "ticker"]],
                    on=["trading_date", "ticker"])

    out = config.storage.gold_path / "signals"
    digests = {
        "events_v2.parquet": write_with_checksum(events.drop(columns=["text"], errors="ignore"), out / "events_v2.parquet"),
        "panel_signals_v2.parquet": write_with_checksum(panel, out / "panel_signals_v2.parquet"),
        "forward_returns_v2.parquet": write_with_checksum(fwd, out / "forward_returns_v2.parquet"),
    }
    tables = PROJECT_ROOT / "reports" / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    fams = list(PANEL_FAMILIES)
    es = pd.concat([analysis.event_study(events, horizons, s) for s in ("combined_z", "finbert_z", "lm_z", "change_z")],
                   ignore_index=True)
    es.to_csv(tables / "event_study.csv", index=False)
    analysis.panel_ic(panel, fwd, fams, horizons, mn, "ff").to_csv(tables / "panel_ic.csv", index=False)
    analysis.panel_ic(panel, fwd, fams, horizons, mn, "mm").to_csv(tables / "panel_ic_market_model.csv", index=False)
    analysis.panel_terciles(panel, fwd, fams, horizons, mn).to_csv(tables / "panel_terciles.csv", index=False)
    analysis.incremental_contribution(panel, fwd, horizons).to_csv(tables / "incremental.csv", index=False)
    summary = {"events": len(events), "events_by_group": events["source_group"].value_counts().to_dict(),
               "events_with_combined_z": int(events["combined_z"].notna().sum()),
               "panel_rows": len(panel), "digests": digests}
    (out / "signals_manifest.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    log.info(f"Signals built: {summary['events']} events")
    return summary
