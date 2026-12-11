"""Returns and abnormal returns (SRS FR-16; Phase 5).

Conventions (point-in-time, SRS FR-15):
  * Daily returns are close-to-close on split/dividend-adjusted prices (adj_close).
  * A text event becomes actionable at the 09:30 open of its actionable date t. Daily data has no
    open-to-close adjusted series, so the *tradable* window conservatively starts at the CLOSE of t:
      tradable CAR(h) = sum_{k=1..h} AR_{t+k}          (entry close t, exit close t+h)
  * The *reaction* window (information-content study, not tradable) also includes day t:
      reaction CAR(h) = sum_{k=0..h-1} AR_{t+k}
  * Expected returns come from models estimated ONLY on trading days [t-250, t-11] relative to t
    (no overlap with the event window; >= min_estimation_obs observations required, else NaN):
      market model : r_i = a + b * r_SPY
      FF4          : r_i - rf = a + b1*MktRF + b2*SMB + b3*HML + b4*Mom
  * Missing prices, factors or estimation data give NaN abnormal returns, never zero.
"""

from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from alpha_engine.config.settings import AppConfig


def load_returns(config: AppConfig) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (stock_returns[date x ticker], factors[date]) with SPY as a column of stock_returns."""
    px = pd.read_parquet(config.storage.silver_path / "silver_market_prices.parquet",
                         columns=["ticker", "trading_date", "adj_close"])
    wide = px.pivot(index="trading_date", columns="ticker", values="adj_close").sort_index()
    rets = wide.pct_change(fill_method=None)
    rets.index.name = "trading_date"
    ff = pd.read_parquet(config.storage.silver_path / "silver_factors_daily.parquet")
    ff = ff.set_index("trading_date")[["mkt_rf", "smb", "hml", "rf", "mom"]].reindex(rets.index)
    return rets, ff


def _rolling_ols(y: np.ndarray, X: np.ndarray, start: int, end: int, min_obs: int) -> np.ndarray:
    """For each row t, OLS of y on X over rows [t+start, t+end] (inclusive). Returns coef (T x k), NaN if
    fewer than min_obs complete rows. Vectorised with cumulative sums of X'X and X'y."""
    T, k = X.shape
    ok = np.isfinite(y) & np.isfinite(X).all(axis=1)
    Xz = np.where(ok[:, None], X, 0.0)
    yz = np.where(ok, y, 0.0)
    xx = np.einsum("ti,tj->tij", Xz, Xz)
    xy = Xz * yz[:, None]
    cxx = np.concatenate([np.zeros((1, k, k)), np.cumsum(xx, axis=0)])
    cxy = np.concatenate([np.zeros((1, k)), np.cumsum(xy, axis=0)])
    cn = np.concatenate([[0], np.cumsum(ok)])
    coef = np.full((T, k), np.nan)
    for t in range(T):
        lo, hi = t + start, t + end
        if lo < 0 or hi >= T:
            continue
        n = cn[hi + 1] - cn[lo]
        if n < min_obs:
            continue
        A = cxx[hi + 1] - cxx[lo]
        b = cxy[hi + 1] - cxy[lo]
        try:
            coef[t] = np.linalg.solve(A, b)
        except np.linalg.LinAlgError:
            pass
    return coef


def abnormal_return_inputs(rets: pd.DataFrame, ff: pd.DataFrame, config: AppConfig,
                           tickers: Optional[List[str]] = None) -> Dict[str, Dict[str, np.ndarray]]:
    """Per ticker: event-date model coefficients and the series needed to form CARs."""
    lo, hi = config.signals.estimation_window
    min_obs = config.signals.min_estimation_obs
    spy = rets["SPY"].to_numpy()
    F = ff[["mkt_rf", "smb", "hml", "mom"]].to_numpy()
    rf = ff["rf"].to_numpy()
    out = {}
    for t in tickers or [c for c in rets.columns if c != "SPY"]:
        r = rets[t].to_numpy()
        Xm = np.column_stack([np.ones_like(spy), spy])
        cm = _rolling_ols(r, Xm, lo, hi, min_obs)
        Xf = np.column_stack([np.ones(len(r)), F])
        cf = _rolling_ols(r - rf, Xf, lo, hi, min_obs)
        out[t] = {"r": r, "spy": spy, "F": F, "rf": rf, "coef_mm": cm, "coef_ff": cf}
    return out


def _window_sums(x: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """sum x[a..b] inclusive for index arrays a<=b; NaN if any element is NaN or out of range."""
    T = len(x)
    x2 = x if x.ndim > 1 else x[:, None]
    nan = ~np.isfinite(x2).all(axis=1)
    cs = np.concatenate([np.zeros((1, x2.shape[1])), np.cumsum(np.where(nan[:, None], 0.0, x2), axis=0)])
    cn = np.concatenate([[0], np.cumsum(nan)])
    valid = (a >= 0) & (b < T) & (a <= b)
    aa, bb = np.clip(a, 0, T - 1), np.clip(b, 0, T - 1)
    s = cs[bb + 1] - cs[aa]
    bad = ~valid | ((cn[bb + 1] - cn[aa]) > 0)
    s[bad] = np.nan
    return s if x.ndim > 1 else s[:, 0]


def event_cars(event_idx: np.ndarray, inp: Dict[str, np.ndarray], horizons: List[int]) -> Dict[str, np.ndarray]:
    """CARs for events at row indices ``event_idx`` of one ticker.

    Returns arrays keyed like 'car_mm_tr_5' (tradable), 'car_ff_rx_5' (reaction), 'ret_tr_5' (raw
    compounded tradable return) for each horizon.
    """
    r, spy, F, rf = inp["r"], inp["spy"], inp["F"], inp["rf"]
    cm, cf = inp["coef_mm"][event_idx], inp["coef_ff"][event_idx]
    out = {}
    logr = np.log1p(r)
    for h in horizons:
        for tag, a, b in (("tr", event_idx + 1, event_idx + h), ("rx", event_idx, event_idx + h - 1)):
            sr = _window_sums(r, a, b)
            sm = _window_sums(spy, a, b)
            out[f"car_mm_{tag}_{h}"] = sr - h * cm[:, 0] - cm[:, 1] * sm
            srf = _window_sums(r - rf, a, b)
            sF = _window_sums(F, a, b)
            out[f"car_ff_{tag}_{h}"] = srf - h * cf[:, 0] - (cf[:, 1:] * sF).sum(axis=1)
            if tag == "tr":
                out[f"ret_tr_{h}"] = np.expm1(_window_sums(logr, a, b))
    return out


def forward_abnormal_panel(rets: pd.DataFrame, ff: pd.DataFrame, config: AppConfig,
                           horizons: List[int], model: str = "ff") -> pd.DataFrame:
    """Long panel (trading_date, ticker) of tradable forward CARs from the close of each date
    (betas estimated on [d-250, d-11]); used for IC, quantile and panel regressions."""
    inp = abnormal_return_inputs(rets, ff, config)
    frames = []
    idx = np.arange(len(rets))
    for t, d in inp.items():
        cars = event_cars(idx, d, horizons)
        f = pd.DataFrame({k: v for k, v in cars.items() if k.startswith(f"car_{model}_tr_") or k.startswith("ret_tr_")})
        f["trading_date"] = rets.index.to_numpy()
        f["ticker"] = t
        frames.append(f)
    return pd.concat(frames, ignore_index=True)
