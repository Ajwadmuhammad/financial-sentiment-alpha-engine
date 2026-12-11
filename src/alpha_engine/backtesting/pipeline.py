"""Phase 6 orchestration: panel signals -> backtests (primary, sensitivity, walk-forward) -> outputs.

Outputs:
  gold/backtest/daily_returns_v2.parquet   daily gross/net returns of every specification + walk-forward
  reports/tables/backtest_summary.csv      performance + FF4 regression by split, vs SPY buy-and-hold
  reports/tables/cost_sensitivity.csv      primary strategy under alternative one-way cost levels
  reports/tables/walk_forward_choices.csv  expanding-window specification choices per test year
"""

import json
from typing import Dict

import pandas as pd

from alpha_engine.backtesting.engine import BacktestSpec, run_backtest, summarize, walk_forward
from alpha_engine.config.settings import PROJECT_ROOT, AppConfig
from alpha_engine.signals.events import PANEL_FAMILIES
from alpha_engine.signals.pipeline import write_with_checksum
from alpha_engine.signals.returns import load_returns
from alpha_engine.utils.logging import setup_logger


def run_backtests(config: AppConfig = None) -> Dict:
    config = config or AppConfig.load()
    log = setup_logger("backtest", config=config)
    bt, ev = config.backtest, config.evaluation
    panel = pd.read_parquet(config.storage.gold_path / "signals" / "panel_signals_v2.parquet")
    rets, ff = load_returns(config)
    tickers = [t for t in config.universe.tickers if t in rets.columns]
    stock_rets = rets[tickers]
    spy = rets["SPY"]
    panels = {fam: panel.pivot(index="trading_date", columns="ticker", values=f"sig_{fam}")
              for fam in PANEL_FAMILIES}
    splits = {"in_sample": (ev.in_sample.start_date, ev.in_sample.end_date),
              "out_of_sample": (ev.out_of_sample.start_date, ev.out_of_sample.end_date),
              "holdout_2026": (ev.final_holdout.start_date, ev.final_holdout.end_date),
              "full_2019_2025": (ev.in_sample.start_date, ev.out_of_sample.end_date)}
    base = BacktestSpec(signal=bt.primary_signal, holding_days=bt.primary_holding_days, quantile=bt.quantile,
                        gross_exposure=bt.gross_exposure, commission_bps=bt.commission_bps,
                        slippage_bps=bt.slippage_bps, borrow_bps_per_year=bt.borrow_bps_per_year,
                        min_names=config.signals.min_names_cross_section)

    summaries, daily = [], []
    for fam in PANEL_FAMILIES:
        for h in sorted(set(bt.walk_forward_grid_holding) | {bt.primary_holding_days}):
            spec = BacktestSpec(**{**base.__dict__, "signal": fam, "holding_days": h})
            res = run_backtest(panels[fam], stock_rets, spec)
            s = summarize(res, ff, spy, splits)
            s["is_primary"] = (fam == bt.primary_signal) and (h == bt.primary_holding_days)
            summaries.append(s)
            if s["is_primary"].any():
                w = pd.DataFrame([{"trading_date": d, "ticker": t, "weight": x}
                                  for d, ws in res.weights.items() for t, x in (ws.items() if ws else [("__FLAT__", 0.0)])])
                write_with_checksum(w, config.storage.gold_path / "backtest" / "primary_target_weights_v2.parquet")
                # identical spec without borrow fees, for the VectorBT cross-check (VectorBT has no borrow model)
                nb = run_backtest(panels[fam], stock_rets, BacktestSpec(**{**spec.__dict__, "borrow_bps_per_year": 0.0}))
                daily.append(nb.daily.assign(strategy="primary_noborrow_for_crosscheck"))
            daily.append(res.daily.assign(strategy=spec.name))
    summary = pd.concat(summaries, ignore_index=True)

    cost_rows = []
    for c in bt.cost_sensitivity_bps:
        spec = BacktestSpec(**{**base.__dict__, "commission_bps": 0.0, "slippage_bps": c})
        s = summarize(run_backtest(panels[spec.signal], stock_rets, spec), ff, spy, splits)
        cost_rows.append(s[s["returns"] == "net"].assign(one_way_cost_bps=c))
    cost = pd.concat(cost_rows, ignore_index=True)

    first_year = int(ev.in_sample.start_date[:4])
    last_year = int(ev.out_of_sample.end_date[:4])
    wf = walk_forward({k: v for k, v in panels.items() if k in bt.walk_forward_grid_signals}, stock_rets, base,
                      bt.walk_forward_grid_signals, bt.walk_forward_grid_holding, first_year, last_year,
                      (ev.final_holdout.start_date, ev.final_holdout.end_date))
    wfd = wf["daily"]
    wf_rows = []
    from alpha_engine.backtesting.engine import factor_regression, performance
    for name, (a, b) in {"walk_forward_oos_2020_2025": (f"{first_year + 1}-01-01", ev.out_of_sample.end_date),
                         "walk_forward_holdout_2026": (ev.final_holdout.start_date, ev.final_holdout.end_date)}.items():
        seg = wfd.loc[(wfd.index >= a) & (wfd.index <= b)]
        for kind in ("gross_ret", "net_ret"):
            wf_rows.append({"strategy": "walk_forward", "split": name, "returns": kind.replace("_ret", ""),
                            **performance(seg[kind], seg["turnover"]),
                            **{f"ff_{k}": v for k, v in factor_regression(seg[kind], ff, spy).items()}})
        wf_rows.append({"strategy": "SPY_buy_and_hold", "split": name, "returns": "benchmark",
                        **performance(spy.reindex(seg.index))})
    summary = pd.concat([summary, pd.DataFrame(wf_rows)], ignore_index=True)
    # the benchmark row is identical for every strategy: keep one per split
    is_spy = summary["strategy"] == "SPY_buy_and_hold"
    summary = pd.concat([summary[~is_spy], summary[is_spy].drop_duplicates(subset=["split"])], ignore_index=True)

    tables = PROJECT_ROOT / "reports" / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    summary.to_csv(tables / "backtest_summary.csv", index=False)
    cost.to_csv(tables / "cost_sensitivity.csv", index=False)
    wf["choices"].to_csv(tables / "walk_forward_choices.csv", index=False)
    all_daily = pd.concat(daily + [wfd.drop(columns=["chosen_spec", "test_period"]).assign(strategy="walk_forward")])
    digest = write_with_checksum(all_daily.reset_index(), config.storage.gold_path / "backtest" / "daily_returns_v2.parquet")
    man = {"primary": base.name, "specs": int(summary["strategy"].nunique()), "daily_sha256": digest,
           "walk_forward_choices": wf["choices"].to_dict("records")}
    (config.storage.gold_path / "backtest" / "backtest_manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    log.info(f"Backtests complete: primary {base.name}")
    return man
