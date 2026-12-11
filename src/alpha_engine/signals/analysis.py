"""Signal evaluation (SRS FR-16, FR-17, FR-18; Phase 5).

* Event study: mean abnormal returns per source group / horizon / split, standard errors clustered
  by actionable date, tercile sorts on the event z-score (breakpoints within each split), and
  event-level regressions CAR ~ z with date-clustered errors.
* Panel: daily cross-sectional Spearman rank IC between the decayed signal at the close of d and
  the tradable forward FF4 abnormal return from that close (Newey-West t-stat with h-1 lags for
  overlapping horizons); daily tercile long-short spreads; incremental-contribution regressions.
All statistics report their N. Results describe statistical association, not tradability.
"""

from typing import Dict, List

import numpy as np
import pandas as pd
import statsmodels.api as sm

SPLITS = ["in_sample", "out_of_sample", "holdout_2026"]


def _nw_mean_t(x: pd.Series, lags: int) -> Dict[str, float]:
    x = pd.Series(x).dropna()
    if len(x) < 10:
        return {"mean": float(x.mean()) if len(x) else np.nan, "t": np.nan, "n": len(x)}
    res = sm.OLS(x.to_numpy(), np.ones(len(x))).fit(cov_type="HAC", cov_kwds={"maxlags": max(lags, 0)})
    return {"mean": float(res.params[0]), "t": float(res.tvalues[0]), "n": int(len(x))}


def _clustered_mean_t(y: pd.Series, clusters: pd.Series) -> Dict[str, float]:
    ok = y.notna()
    y, c = y[ok], clusters[ok]
    if len(y) < 10 or c.nunique() < 5:
        return {"mean": float(y.mean()) if len(y) else np.nan, "t": np.nan, "n": int(len(y))}
    res = sm.OLS(y.to_numpy(), np.ones(len(y))).fit(cov_type="cluster", cov_kwds={"groups": pd.factorize(c)[0]})
    return {"mean": float(res.params[0]), "t": float(res.tvalues[0]), "n": int(len(y))}


def event_study(events: pd.DataFrame, horizons: List[int], score: str = "combined_z") -> pd.DataFrame:
    rows = []
    for (grp, split), g in events.groupby(["source_group", "split"]):
        if split not in SPLITS:
            continue
        g = g[g[score].notna()]
        if len(g) < 20:
            continue
        terc = pd.qcut(g[score].rank(method="first"), 3, labels=["low", "mid", "high"])
        for h in horizons:
            for model in ("ff", "mm"):
                for win in ("tr", "rx"):
                    col = f"car_{model}_{win}_{h}"
                    if col not in g:
                        continue
                    allv = _clustered_mean_t(g[col], g["actionable_trading_date"])
                    hi = _clustered_mean_t(g.loc[terc == "high", col], g.loc[terc == "high", "actionable_trading_date"])
                    lo = _clustered_mean_t(g.loc[terc == "low", col], g.loc[terc == "low", "actionable_trading_date"])
                    sub = g[[col, score, "actionable_trading_date"]].dropna()
                    beta = t_beta = np.nan
                    if len(sub) >= 30 and sub["actionable_trading_date"].nunique() >= 5:
                        X = sm.add_constant(sub[score].to_numpy())
                        r = sm.OLS(sub[col].to_numpy(), X).fit(
                            cov_type="cluster", cov_kwds={"groups": pd.factorize(sub["actionable_trading_date"])[0]})
                        beta, t_beta = float(r.params[1]), float(r.tvalues[1])
                    rows.append({"source_group": grp, "split": split, "horizon": h, "model": model, "window": win,
                                 "score": score, "n_events": allv["n"], "mean_car": allv["mean"], "t_mean": allv["t"],
                                 "mean_car_high": hi["mean"], "mean_car_low": lo["mean"],
                                 "spread_high_low": (hi["mean"] - lo["mean"]) if np.isfinite(hi["mean"]) and np.isfinite(lo["mean"]) else np.nan,
                                 "slope_per_z": beta, "t_slope": t_beta, "n_regression": len(sub)})
    return pd.DataFrame(rows)


def panel_ic(panel: pd.DataFrame, fwd: pd.DataFrame, families: List[str], horizons: List[int],
             min_names: int, model: str = "ff") -> pd.DataFrame:
    df = panel.merge(fwd, on=["trading_date", "ticker"], how="left")
    rows = []
    for fam in families:
        s = f"sig_{fam}"
        for h in horizons:
            y = f"car_{model}_tr_{h}"
            d = df[["trading_date", "split", s, y]].dropna()
            cnt = d.groupby("trading_date")[s].transform("size")
            d = d[cnt >= min_names]
            if d.empty:
                continue
            ic = d.groupby("trading_date").apply(
                lambda g: g[s].rank().corr(g[y].rank()), include_groups=False).rename("ic").dropna()
            split = d.groupby("trading_date")["split"].first()
            for sp in SPLITS:
                x = ic[split.reindex(ic.index) == sp]
                st = _nw_mean_t(x, lags=h - 1)
                rows.append({"family": fam, "horizon": h, "split": sp, "mean_ic": st["mean"], "t_nw": st["t"],
                             "ic_positive_share": float((x > 0).mean()) if len(x) else np.nan,
                             "n_dates": st["n"], "avg_names": float(d[split.reindex(d["trading_date"]).to_numpy() == sp]
                                                                     .groupby("trading_date").size().mean()) if len(x) else np.nan})
    return pd.DataFrame(rows)


def panel_terciles(panel: pd.DataFrame, fwd: pd.DataFrame, families: List[str], horizons: List[int],
                   min_names: int, model: str = "ff") -> pd.DataFrame:
    df = panel.merge(fwd, on=["trading_date", "ticker"], how="left")
    rows = []
    for fam in families:
        s = f"sig_{fam}"
        for h in horizons:
            y = f"car_{model}_tr_{h}"
            d = df[["trading_date", "split", s, y]].dropna()
            d = d[d.groupby("trading_date")[s].transform("size") >= min_names].copy()
            if d.empty:
                continue
            d["q"] = d.groupby("trading_date")[s].transform(
                lambda x: pd.qcut(x.rank(method="first"), 3, labels=False))
            m = d.groupby(["trading_date", "q"])[y].mean().unstack()
            spread = (m[2] - m[0]) / h  # per-day average to compare horizons
            split = d.groupby("trading_date")["split"].first()
            for sp in SPLITS:
                idx = split[split == sp].index
                st = _nw_mean_t(spread.reindex(idx), lags=h - 1)
                rows.append({"family": fam, "horizon": h, "split": sp,
                             "mean_low": float(m[0].reindex(idx).mean()), "mean_mid": float(m[1].reindex(idx).mean()),
                             "mean_high": float(m[2].reindex(idx).mean()),
                             "spread_per_day": st["mean"], "t_nw": st["t"], "n_dates": st["n"]})
    return pd.DataFrame(rows)


def incremental_contribution(panel: pd.DataFrame, fwd: pd.DataFrame, horizons: List[int],
                             model: str = "ff") -> pd.DataFrame:
    """FR-18: pooled regressions of forward CAR on news and SEC signals, alone and jointly, on the rows
    where BOTH signals exist (no imputation). Errors clustered by date."""
    df = panel.merge(fwd, on=["trading_date", "ticker"], how="left")
    rows = []
    for h in horizons:
        y = f"car_{model}_tr_{h}"
        for sp in SPLITS:
            d = df[(df["split"] == sp)][["trading_date", "sig_news", "sig_sec", y]].dropna()
            if len(d) < 100 or d["trading_date"].nunique() < 20:
                rows.append({"horizon": h, "split": sp, "n_obs": len(d), "note": "insufficient overlap"})
                continue
            g = pd.factorize(d["trading_date"])[0]
            res = {}
            for name, cols in (("news_only", ["sig_news"]), ("sec_only", ["sig_sec"]), ("joint", ["sig_news", "sig_sec"])):
                r = sm.OLS(d[y].to_numpy(), sm.add_constant(d[cols].to_numpy())).fit(
                    cov_type="cluster", cov_kwds={"groups": g})
                res[name] = r
            j = res["joint"]
            rows.append({"horizon": h, "split": sp, "n_obs": len(d), "n_dates": int(d["trading_date"].nunique()),
                         "r2_news_only": res["news_only"].rsquared, "r2_sec_only": res["sec_only"].rsquared,
                         "r2_joint": j.rsquared, "beta_news_joint": j.params[1], "t_news_joint": j.tvalues[1],
                         "beta_sec_joint": j.params[2], "t_sec_joint": j.tvalues[2], "note": ""})
    return pd.DataFrame(rows)
