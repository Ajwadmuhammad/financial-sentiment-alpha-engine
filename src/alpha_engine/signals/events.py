"""Sentiment events and daily signal panel (SRS FR-15, FR-18; Phase 5).

Events: every Gold v2 row is a text event for one ticker at its actionable trading date.
Source groups: news, sec_press_release (8-K Item 2.02 EX-99.1, a proxy - not transcripts),
sec_mdna, sec_risk, sec_8k (non-earnings 8-K text), sec_periodic (full 10-K/10-Q text).

Standardisation without look-ahead: for each (source group, measure) an event's z-score uses the
mean / std of events from STRICTLY EARLIER actionable dates only (expanding window), and is NaN
until ``zscore_min_history`` prior events exist.

Event signals:
  finbert_z  : z of FinBERT net sentiment (P(pos) - P(neg)); NaN where FinBERT was not run
  lm_z       : z of Loughran-McDonald tone; NaN where the text had no LM polarity words
  combined_z : mean of the available finbert_z / lm_z (pre-declared equal weights)
  unc_z      : z of LM uncertainty share (reported separately; not in combined)
  change_z   : for MD&A and periodic filings, z of the change in combined raw tone versus the
               same ticker's previous filing of the same form (event-based "tone change" signal)

Daily panel (per ticker, per trading date d): exponentially decayed average of event z-scores
with actionable date <= d and age <= max_age trading days (half-life from config).
No events in the window -> NaN (missing is never zero).
"""

from typing import Dict, List

import numpy as np
import pandas as pd

from alpha_engine.config.settings import AppConfig

GROUP_OF_UNIT = {"headline": "news", "earnings_press_release": "sec_press_release", "mdna": "sec_mdna",
                 "risk_factors": "sec_risk", "full_text_8k": "sec_8k", "full_text": "sec_periodic",
                 "news_summary": "news_summary"}
SEC_GROUPS = ["sec_press_release", "sec_mdna", "sec_risk", "sec_8k", "sec_periodic"]
# The pre-declared families (fixed 2026-11-27) use exactly these groups. Groups added later
# (news_summary, 2026-11-28) are exploratory and must never enter them.
PRIMARY_GROUPS = ["news"] + SEC_GROUPS
EXPLORATORY_GROUPS = ["news_summary"]
PANEL_FAMILIES = {
    "combined": ("combined_z", PRIMARY_GROUPS),
    "news": ("combined_z", ["news"]),
    "sec": ("combined_z", SEC_GROUPS),
    "finbert": ("finbert_z", PRIMARY_GROUPS),
    "lm": ("lm_z", PRIMARY_GROUPS),
    "uncertainty": ("unc_z", PRIMARY_GROUPS),
    "tone_change": ("change_z", ["sec_mdna", "sec_periodic"]),
    # exploratory (2026-11-28): Finnhub publisher summaries, compared with the headline-only `news` family
    "news_summary": ("combined_z", ["news_summary"]),
}


def split_of(date_str: pd.Series, config: AppConfig) -> pd.Series:
    ev = config.evaluation
    d = date_str.astype(str).str[:10]
    out = pd.Series("outside", index=d.index)
    out[(d >= ev.in_sample.start_date) & (d <= ev.in_sample.end_date)] = "in_sample"
    out[(d >= ev.out_of_sample.start_date) & (d <= ev.out_of_sample.end_date)] = "out_of_sample"
    out[(d >= ev.final_holdout.start_date) & (d <= ev.final_holdout.end_date)] = "holdout_2026"
    return out


def expanding_prior_z(df: pd.DataFrame, value: str, group: str, date: str, min_hist: int) -> pd.Series:
    """z-score of ``value`` using only observations from strictly earlier ``date`` within ``group``."""
    out = pd.Series(np.nan, index=df.index)
    for _, g in df[[group, date, value]].dropna(subset=[value]).groupby(group):
        daily = g.groupby(date)[value].agg(["sum", "count"]).join(
            (g[value] ** 2).groupby(g[date]).sum().rename("sumsq")).sort_index()
        prior = daily.cumsum().shift(1).fillna(0.0)
        n = prior["count"]
        mean = prior["sum"] / n.replace(0, np.nan)
        var = (prior["sumsq"] - n * mean ** 2) / (n - 1).replace(0, np.nan)
        sd = np.sqrt(var.clip(lower=0))
        ok = (n >= min_hist) & (sd > 0)
        stats = pd.DataFrame({"m": mean.where(ok), "s": sd.where(ok)})
        m = stats.reindex(g[date].to_numpy())
        out.loc[g.index] = (g[value].to_numpy() - m["m"].to_numpy()) / m["s"].to_numpy()
    return out


def build_events(config: AppConfig, gold: pd.DataFrame) -> pd.DataFrame:
    ev = gold.copy()
    ev["source_group"] = ev["unit_type"].map(GROUP_OF_UNIT)
    ev = ev[ev["source_group"].notna() & ev["actionable_trading_date"].notna()].copy()
    ev["actionable_trading_date"] = ev["actionable_trading_date"].astype(str).str[:10]
    mh = config.signals.zscore_min_history
    ev["finbert_z"] = expanding_prior_z(ev, "finbert_net", "source_group", "actionable_trading_date", mh)
    ev["lm_z"] = expanding_prior_z(ev, "lm_tone", "source_group", "actionable_trading_date", mh)
    ev["unc_z"] = expanding_prior_z(ev, "lm_uncertainty_pct", "source_group", "actionable_trading_date", mh)
    ev["combined_z"] = ev[["finbert_z", "lm_z"]].mean(axis=1, skipna=True)
    # raw combined tone for change signals (FinBERT net where available, else LM tone)
    ev["tone_raw"] = ev["finbert_net"].where(ev["finbert_net"].notna(), ev["lm_tone"])
    ev = ev.sort_values(["ticker", "source_group", "form", "actionable_trading_date", "unit_id"])
    chg = ev[ev["source_group"].isin(["sec_mdna", "sec_periodic"])]
    prev = chg.groupby(["ticker", "source_group", "form"])["tone_raw"].shift(1)
    ev["tone_change"] = np.nan
    ev.loc[chg.index, "tone_change"] = chg["tone_raw"] - prev
    ev["change_z"] = expanding_prior_z(ev, "tone_change", "source_group", "actionable_trading_date", mh)
    ev["split"] = split_of(ev["actionable_trading_date"], config)
    return ev.reset_index(drop=True)


def build_panel(config: AppConfig, events: pd.DataFrame, calendar: List[str], tickers: List[str]) -> pd.DataFrame:
    """Daily (trading_date x ticker) panel of decayed signals for each family in PANEL_FAMILIES."""
    cal = np.array(sorted(calendar))
    T = len(cal)
    lam = 0.5 ** (1.0 / config.signals.half_life_trading_days)
    max_age = config.signals.max_age_trading_days
    decay = lam ** np.arange(max_age + 1)
    pos = np.searchsorted(cal, events["actionable_trading_date"].to_numpy())  # first session >= date
    events = events.assign(_pos=pos)
    frames = []
    for t in tickers:
        et = events[events["ticker"] == t]
        cols = {"trading_date": cal, "ticker": np.repeat(t, T)}
        for fam, (col, groups) in PANEL_FAMILIES.items():
            sub = et if groups is None else et[et["source_group"].isin(groups)]
            sub = sub[sub[col].notna() & (sub["_pos"] < T)]
            num = np.zeros(T)
            den = np.zeros(T)
            cnt = np.zeros(T)
            for p, z in zip(sub["_pos"].to_numpy(), sub[col].to_numpy()):
                hi = min(T, p + max_age + 1)
                num[p:hi] += z * decay[: hi - p]
                den[p:hi] += decay[: hi - p]
                cnt[p:hi] += 1
            with np.errstate(invalid="ignore", divide="ignore"):
                cols[f"sig_{fam}"] = np.where(den > 0, num / den, np.nan)
            cols[f"n_{fam}"] = cnt
        frames.append(pd.DataFrame(cols))
    panel = pd.concat(frames, ignore_index=True)
    panel["split"] = split_of(panel["trading_date"], config)
    return panel
