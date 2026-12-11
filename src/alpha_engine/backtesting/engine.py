"""Cost-aware long/short backtester in pandas/numpy (SRS FR-19 .. FR-23; Phase 6).

Timing (no look-ahead): the signal value on trading date d uses only events actionable on or before
d (Phase 5 panel). Target weights are formed at the CLOSE of rebalance date d and earn returns from
d+1 onwards. Close-to-close adjusted returns.

Portfolio: on each rebalance date (every ``holding_days`` sessions), tickers with a non-missing
signal are ranked; the top ``quantile`` are held long and the bottom ``quantile`` short with equal
weights, dollar neutral, gross exposure ``gross_exposure`` (default 0.5 long + 0.5 short). Fewer than
``min_names`` signals -> flat (no positions). Missing signals are never treated as zero.

Positions are tracked in dollars and drift with prices between rebalances. Costs:
  * commission + slippage: (bps / 1e4) x traded notional at each rebalance (incl. exits)
  * short borrow: (bps per year / 1e4 / 252) x short notional, accrued daily
Reported both gross and net of costs. The universe is fixed at the 2019 selection (survivorship
handling is documented in the universe selection record).
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional

import numpy as np
import pandas as pd
import statsmodels.api as sm

TRADING_DAYS = 252


@dataclass
class BacktestSpec:
    signal: str = "combined"
    holding_days: int = 5
    quantile: float = 1.0 / 3.0
    gross_exposure: float = 1.0
    commission_bps: float = 1.0
    slippage_bps: float = 5.0
    borrow_bps_per_year: float = 50.0
    min_names: int = 6

    @property
    def name(self) -> str:
        return f"{self.signal}_h{self.holding_days}"


@dataclass
class BacktestResult:
    spec: BacktestSpec
    daily: pd.DataFrame  # index trading_date: gross_ret, net_ret, cost, borrow, turnover, n_long, n_short, ...
    weights: Dict[str, Dict[str, float]] = field(default_factory=dict)


def target_weights(sig: pd.Series, spec: BacktestSpec) -> Dict[str, float]:
    s = sig.dropna()
    if len(s) < spec.min_names:
        return {}
    # the small tolerance stops a quantile written as 0.3333333333 from turning 30 x 1/3 = 10 into 9
    k = max(1, int(np.floor(len(s) * spec.quantile + 1e-6)))
    ranked = s.sort_values(kind="mergesort")
    shorts, longs = list(ranked.index[:k]), list(ranked.index[-k:])
    half = spec.gross_exposure / 2.0
    w = {t: half / k for t in longs}
    w.update({t: -half / k for t in shorts})
    return w


def run_backtest(signals: pd.DataFrame, returns: pd.DataFrame, spec: BacktestSpec,
                 start: Optional[str] = None, end: Optional[str] = None) -> BacktestResult:
    """signals: wide [trading_date x ticker] of the chosen signal; returns: wide close-to-close returns."""
    dates = [d for d in returns.index if (start is None or d >= start) and (end is None or d <= end)]
    rets = returns.reindex(dates)
    sigs = signals.reindex(dates)
    pos: Dict[str, float] = {}
    weights_log: Dict[str, Dict[str, float]] = {}
    nav = 1.0
    rows = []
    last_rebalance = -10 ** 9
    one_way = (spec.commission_bps + spec.slippage_bps) / 1e4
    borrow_daily = spec.borrow_bps_per_year / 1e4 / TRADING_DAYS
    for i, d in enumerate(dates):
        # 1) P&L of positions held from the previous close to today's close
        gross_pnl = 0.0
        if pos:
            r = rets.loc[d]
            for t in list(pos):
                rt = r.get(t, np.nan)
                if not np.isfinite(rt):
                    rt = 0.0  # missing price day: position value unchanged (no fabricated move)
                gross_pnl += pos[t] * rt
                pos[t] *= (1.0 + rt)
        short_notional = sum(-v for v in pos.values() if v < 0)
        borrow = short_notional * borrow_daily
        nav_before = nav
        nav = nav + gross_pnl - borrow
        # 2) rebalance at today's close
        turnover = 0.0
        if i - last_rebalance >= spec.holding_days:
            tw = target_weights(sigs.loc[d], spec)
            weights_log[d] = tw
            target = {t: w * nav for t, w in tw.items()}
            names = set(pos) | set(target)
            turnover = sum(abs(target.get(t, 0.0) - pos.get(t, 0.0)) for t in names)
            pos = {t: v for t, v in target.items() if v != 0.0}
            last_rebalance = i
        cost = turnover * one_way
        nav -= cost
        rows.append({"trading_date": d, "gross_ret": gross_pnl / nav_before if nav_before else 0.0,
                     "net_ret": (gross_pnl - borrow - cost) / nav_before if nav_before else 0.0,
                     "cost": cost / nav_before, "borrow": borrow / nav_before,
                     "turnover": turnover / nav_before, "n_long": sum(v > 0 for v in pos.values()),
                     "n_short": sum(v < 0 for v in pos.values()), "invested": bool(pos)})
    daily = pd.DataFrame(rows).set_index("trading_date")
    return BacktestResult(spec, daily, weights_log)


# ---------------------------------------------------------------- metrics
def performance(r: pd.Series, turnover: Optional[pd.Series] = None) -> Dict[str, float]:
    r = r.dropna()
    if len(r) < 2:
        return {"n_days": len(r)}
    eq = (1 + r).cumprod()
    years = len(r) / TRADING_DAYS
    ann_ret = eq.iloc[-1] ** (1 / years) - 1 if eq.iloc[-1] > 0 else np.nan
    vol = r.std(ddof=1) * np.sqrt(TRADING_DAYS)
    downside = r[r < 0].std(ddof=1) * np.sqrt(TRADING_DAYS)
    dd = (eq / eq.cummax() - 1).min()
    active = r[r != 0]
    return {"n_days": len(r), "total_return": float(eq.iloc[-1] - 1), "annual_return": float(ann_ret),
            "annual_vol": float(vol), "sharpe": float(r.mean() / r.std(ddof=1) * np.sqrt(TRADING_DAYS)) if r.std() > 0 else np.nan,
            "sortino": float(r.mean() * TRADING_DAYS / downside) if downside > 0 else np.nan,
            "max_drawdown": float(dd), "calmar": float(ann_ret / abs(dd)) if dd < 0 else np.nan,
            "hit_rate": float((active > 0).mean()) if len(active) else np.nan,
            "annual_turnover": float(turnover.reindex(r.index).sum() / years) if turnover is not None else np.nan}


def factor_regression(r: pd.Series, ff: pd.DataFrame, spy: Optional[pd.Series] = None) -> Dict[str, float]:
    """FF4 regression of daily strategy returns (self-financing, so not reduced by rf) with HAC errors."""
    d = pd.concat([r.rename("r"), ff[["mkt_rf", "smb", "hml", "mom"]]], axis=1).dropna()
    out = {"n_days": len(d)}
    if len(d) and d["r"].std() == 0:
        return out  # strategy flat throughout (no signal): no regression
    if len(d) >= 60:
        m = sm.OLS(d["r"], sm.add_constant(d[["mkt_rf", "smb", "hml", "mom"]])).fit(
            cov_type="HAC", cov_kwds={"maxlags": 5})
        out.update({"alpha_annual": float(m.params["const"] * TRADING_DAYS), "t_alpha": float(m.tvalues["const"]),
                    **{f"beta_{k}": float(m.params[k]) for k in ["mkt_rf", "smb", "hml", "mom"]},
                    **{f"t_{k}": float(m.tvalues[k]) for k in ["mkt_rf", "smb", "hml", "mom"]},
                    "r2": float(m.rsquared)})
    if spy is not None:
        j = pd.concat([r.rename("r"), spy.rename("spy")], axis=1).dropna()
        if len(j) > 20:
            out["corr_spy"] = float(j["r"].corr(j["spy"]))
            out["beta_spy"] = float(np.cov(j["r"], j["spy"])[0, 1] / j["spy"].var())
    return out


def summarize(res: BacktestResult, ff: pd.DataFrame, spy: pd.Series, splits: Dict[str, tuple]) -> pd.DataFrame:
    rows = []
    for sp, (a, b) in splits.items():
        dly = res.daily.loc[(res.daily.index >= a) & (res.daily.index <= b)]
        if dly.empty:
            continue
        for kind in ("gross_ret", "net_ret"):
            p = performance(dly[kind], dly["turnover"])
            fr = factor_regression(dly[kind], ff, spy)
            rows.append({"strategy": res.spec.name, "split": sp, "returns": kind.replace("_ret", ""),
                         "invested_share": float(dly["invested"].mean()), **p,
                         **{f"ff_{k}": v for k, v in fr.items()}})
        sp_perf = performance(spy.reindex(dly.index))
        rows.append({"strategy": "SPY_buy_and_hold", "split": sp, "returns": "benchmark", **sp_perf})
    return pd.DataFrame(rows)


def walk_forward(signal_panels: Dict[str, pd.DataFrame], returns: pd.DataFrame, base: BacktestSpec,
                 grid_signals: List[str], grid_holding: List[int], first_year: int, last_year: int,
                 holdout: tuple) -> Dict:
    """Expanding-window walk-forward (FR-23): for each test year Y, choose the grid specification with
    the best NET Sharpe over [first_year, Y-1] and apply it to Y. The 2026 holdout uses the choice made
    with data through last_year. Selection never sees the test period."""
    specs = [BacktestSpec(**{**base.__dict__, "signal": s, "holding_days": h})
             for s in grid_signals for h in grid_holding if s in signal_panels]
    full = {sp.name: run_backtest(signal_panels[sp.signal], returns, sp) for sp in specs}
    chosen, pieces = [], []

    def sharpe(r):
        r = r.dropna()
        return r.mean() / r.std() * np.sqrt(TRADING_DAYS) if len(r) > 20 and r.std() > 0 else -np.inf

    for y in list(range(first_year + 1, last_year + 1)) + ["holdout"]:
        last_train = last_year if y == "holdout" else y - 1
        train_end = f"{last_train}-12-31"
        # Eligibility (data availability only, never performance): the specification's signal must have
        # been available - invested on >= 50% of days - in the most recent training year. Added after a
        # development run showed news data ending in 2020 (a spec with no data would sit flat).
        eligible = {n: res for n, res in full.items()
                    if res.daily.loc[(res.daily.index >= f"{last_train}-01-01") & (res.daily.index <= train_end),
                                     "invested"].mean() >= 0.5}
        pool = eligible or full
        scores = {n: sharpe(res.daily.loc[(res.daily.index >= f"{first_year}-01-01") & (res.daily.index <= train_end), "net_ret"])
                  for n, res in pool.items()}
        best = max(scores, key=scores.get)
        a, b = (holdout if y == "holdout" else (f"{y}-01-01", f"{y}-12-31"))
        seg = full[best].daily.loc[(full[best].daily.index >= a) & (full[best].daily.index <= b)].copy()
        seg["chosen_spec"] = best
        seg["test_period"] = str(y)
        pieces.append(seg)
        chosen.append({"test_period": str(y), "train_window": f"{first_year}-01-01..{train_end}", "chosen_spec": best,
                       "train_net_sharpe": float(scores[best]), "n_eligible_specs": len(pool),
                       "eligible_specs": ",".join(sorted(pool))})
    return {"daily": pd.concat(pieces), "choices": pd.DataFrame(chosen), "full": full}
