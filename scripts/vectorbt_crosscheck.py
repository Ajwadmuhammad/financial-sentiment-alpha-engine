"""Cross-check the pandas backtester against VectorBT (decision U-4: VectorBT evaluated separately).

Runs ONLY in the isolated conda environment ``alpha-vbt`` (Python 3.11 + vectorbt + numba with a
compatible NumPy), so the main Anaconda environment is never modified:

    C:\\Users\\PC\\anaconda3\\envs\\alpha-vbt\\python.exe scripts\\vectorbt_crosscheck.py

It replays the primary strategy's rebalance target weights (gold/backtest/primary_target_weights_v2)
through vectorbt.Portfolio.from_orders (target percent, cash sharing, both directions, fees =
commission + slippage) and compares daily returns with the pandas engine's identical specification
without borrow fees. Writes reports/tables/vectorbt_crosscheck.json.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parent.parent


def main():
    import vectorbt as vbt
    cfg = yaml.safe_load((ROOT / "config" / "default.yaml").read_text(encoding="utf-8"))
    data = Path(cfg["storage"]["data_root"])
    bt = cfg["backtest"]
    px = pd.read_parquet(data / "silver" / "silver_market_prices.parquet", columns=["ticker", "trading_date", "adj_close"])
    w = pd.read_parquet(data / "gold" / "backtest" / "primary_target_weights_v2.parquet")
    tickers = sorted(t for t in w["ticker"].unique() if t != "__FLAT__")
    close = px.pivot(index="trading_date", columns="ticker", values="adj_close").sort_index()[tickers].ffill()
    tgt = pd.DataFrame(np.nan, index=close.index, columns=tickers)
    for d, g in w.groupby("trading_date"):
        tgt.loc[d, :] = 0.0
        for t, x in zip(g["ticker"], g["weight"]):
            if t != "__FLAT__":
                tgt.loc[d, t] = x
    fees = (bt["commission_bps"] + bt["slippage_bps"]) / 1e4
    pf = vbt.Portfolio.from_orders(close, size=tgt, size_type="targetpercent", price=close, fees=fees,
                                   direction="both", cash_sharing=True, group_by=True, init_cash=1.0,
                                   call_seq="auto", freq="1D")
    vbt_ret = pf.returns()
    vbt_ret.index = vbt_ret.index.astype(str)
    d = pd.read_parquet(data / "gold" / "backtest" / "daily_returns_v2.parquet")
    ours = d[d.strategy == "primary_noborrow_for_crosscheck"].set_index("trading_date")["net_ret"]
    j = pd.concat([ours.rename("pandas_engine"), vbt_ret.rename("vectorbt")], axis=1).dropna()
    j = j[j.index >= w["trading_date"].min()]
    diff = j["pandas_engine"] - j["vectorbt"]
    cum = (1 + j).prod() - 1
    out = {"vectorbt_version": vbt.__version__, "numpy_version": np.__version__, "days_compared": int(len(j)),
           "daily_return_correlation": float(j.corr().iloc[0, 1]),
           "mean_abs_daily_diff": float(diff.abs().mean()), "max_abs_daily_diff": float(diff.abs().max()),
           "cumulative_return_pandas": float(cum["pandas_engine"]), "cumulative_return_vectorbt": float(cum["vectorbt"]),
           "note": "Same target weights, fees and close prices; borrow fees excluded from both. Small differences "
                   "come from VectorBT sizing on post-fee portfolio value and integer-free fractional sizing details."}
    p = ROOT / "reports" / "tables" / "vectorbt_crosscheck.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
