"""Phase 5/6 tests on constructed fixtures with known answers (no research data is fabricated here)."""

import numpy as np
import pandas as pd
import pytest

from alpha_engine.backtesting.engine import (
    BacktestSpec, factor_regression, performance, run_backtest, target_weights, walk_forward)
from alpha_engine.config.settings import AppConfig
from alpha_engine.signals.events import build_panel, expanding_prior_z, split_of
from alpha_engine.signals.returns import _rolling_ols, _window_sums, event_cars


# ------------------------------------------------------------------ z-scores
def test_expanding_z_uses_only_strictly_earlier_dates():
    df = pd.DataFrame({"g": "a", "d": ["2020-01-01"] * 3 + ["2020-01-02"] * 2 + ["2020-01-03"],
                       "v": [1.0, 2.0, 3.0, 100.0, -100.0, 2.0]})
    z = expanding_prior_z(df, "v", "g", "d", min_hist=3)
    assert z.iloc[:3].isna().all()                       # no history before the first date
    assert z.iloc[3] == pytest.approx((100 - 2.0) / 1.0)  # uses only day-1 stats (mean 2, sd 1)
    assert z.iloc[4] == pytest.approx((-100 - 2.0) / 1.0)  # same-day event does not leak in
    # day 3 uses days 1-2 only
    prior = np.array([1, 2, 3, 100, -100.0])
    assert z.iloc[5] == pytest.approx((2.0 - prior.mean()) / prior.std(ddof=1))


def test_expanding_z_unchanged_by_future_events():
    base = pd.DataFrame({"g": "a", "d": [f"2020-01-{i:02d}" for i in range(1, 41)], "v": np.arange(40.0)})
    z1 = expanding_prior_z(base, "v", "g", "d", 30)
    more = pd.concat([base, pd.DataFrame({"g": "a", "d": ["2020-03-01"], "v": [1e6]})], ignore_index=True)
    z2 = expanding_prior_z(more, "v", "g", "d", 30)
    pd.testing.assert_series_equal(z1, z2.iloc[:40], check_names=False)


# --------------------------------------------------------------------- panel
def test_panel_decay_max_age_and_missing_is_nan():
    cfg = AppConfig.load()
    cal = [f"2020-02-{i:02d}" for i in range(1, 29)]
    ev = pd.DataFrame({"ticker": ["AAA"], "source_group": ["news"], "actionable_trading_date": ["2020-02-03"],
                       "combined_z": [2.0], "finbert_z": [np.nan], "lm_z": [2.0], "unc_z": [np.nan],
                       "change_z": [np.nan]})
    p = build_panel(cfg, ev, cal, ["AAA", "BBB"]).set_index(["ticker", "trading_date"])
    assert np.isnan(p.loc[("AAA", "2020-02-02"), "sig_combined"])           # before the event
    assert p.loc[("AAA", "2020-02-03"), "sig_combined"] == pytest.approx(2.0)  # actionable date itself
    assert p.loc[("AAA", "2020-02-10"), "sig_news"] == pytest.approx(2.0)      # single event: weight cancels
    age_out = cal[cal.index("2020-02-03") + cfg.signals.max_age_trading_days + 1]
    assert np.isnan(p.loc[("AAA", age_out), "sig_combined"])                   # expired -> NaN, not 0
    assert p.xs("BBB")["sig_combined"].isna().all()                            # no events -> NaN
    assert np.isnan(p.loc[("AAA", "2020-02-10"), "sig_finbert"])               # FinBERT missing stays missing


# ------------------------------------------------------------ abnormal returns
def test_rolling_ols_matches_lstsq():
    rng = np.random.default_rng(0)
    X = np.column_stack([np.ones(300), rng.normal(size=300)])
    y = 0.001 + 1.3 * X[:, 1] + rng.normal(scale=0.01, size=300)
    coef = _rolling_ols(y, X, -250, -11, 120)
    t = 280
    ref = np.linalg.lstsq(X[t - 250:t - 10], y[t - 250:t - 10], rcond=None)[0]
    assert np.allclose(coef[t], ref)
    assert np.isnan(coef[100]).all()  # not enough history


def test_window_sums_nan_propagates():
    x = np.array([1.0, 2.0, np.nan, 4.0])
    s = _window_sums(x, np.array([0, 1, 3]), np.array([1, 3, 3]))
    assert s[0] == 3.0 and np.isnan(s[1]) and s[2] == 4.0


def test_event_car_recovers_injected_abnormal_return():
    T = 400
    rng = np.random.default_rng(1)
    spy = rng.normal(0, 0.01, T)
    r = 0.8 * spy + 0.0002
    ev = 350
    r[ev + 1:ev + 4] += 0.01          # +1% abnormal on each of the 3 days after the event
    r[ev] += 0.05                     # big move ON the event day (not tradable)
    F = np.column_stack([spy, rng.normal(0, 0.005, (T, 3))])  # other factors present but unpriced
    inp = {"r": r, "spy": spy, "F": F, "rf": np.zeros(T),
           "coef_mm": _rolling_ols(r, np.column_stack([np.ones(T), spy]), -250, -11, 120),
           "coef_ff": _rolling_ols(r, np.column_stack([np.ones(T), F]), -250, -11, 120)}
    cars = event_cars(np.array([ev]), inp, [1, 3, 5])
    assert cars["car_mm_tr_3"][0] == pytest.approx(0.03, abs=1e-9)   # tradable window starts after day t
    assert cars["car_mm_tr_5"][0] == pytest.approx(0.03, abs=1e-9)
    assert cars["car_mm_rx_1"][0] == pytest.approx(0.05, abs=1e-9)   # reaction window includes day t
    assert cars["car_ff_tr_3"][0] == pytest.approx(0.03, abs=1e-6)
    late = event_cars(np.array([T - 2]), inp, [5])
    assert np.isnan(late["car_mm_tr_5"][0])                           # beyond data -> NaN, not 0


def test_split_of_uses_preregistered_windows():
    s = split_of(pd.Series(["2019-06-01", "2023-01-02", "2026-03-01", "2018-12-31"]), AppConfig.load())
    assert list(s) == ["in_sample", "out_of_sample", "holdout_2026", "outside"]


# ------------------------------------------------------------------ backtest
def _toy(n_days=40, n_names=6, seed=0):
    rng = np.random.default_rng(seed)
    dates = [str(d.date()) for d in pd.bdate_range("2020-01-01", periods=n_days)]
    names = [f"S{i}" for i in range(n_names)]
    rets = pd.DataFrame(rng.normal(0, 0.01, (n_days, n_names)), index=dates, columns=names)
    return dates, names, rets


def test_target_weights_dollar_neutral_and_min_names():
    s = pd.Series({"A": 3, "B": 1, "C": 2, "D": np.nan, "E": 5, "F": 0, "G": 4})
    w = target_weights(s, BacktestSpec(min_names=6))
    assert sum(w.values()) == pytest.approx(0.0) and sum(abs(v) for v in w.values()) == pytest.approx(1.0)
    assert w["E"] > 0 and w["F"] < 0 and "D" not in w
    assert target_weights(s.iloc[:4], BacktestSpec(min_names=6)) == {}  # too few names -> flat


def test_third_of_30_names_is_10_per_side_with_config_quantile():
    """The config writes 1/3 as 0.3333333333; 30 x that must still give 10 names per side, not 9."""
    s = pd.Series({f"T{i:02d}": float(i) for i in range(30)})
    for q in (AppConfig.load().backtest.quantile, 0.3333333333, 1.0 / 3.0):
        w = target_weights(s, BacktestSpec(quantile=q))
        assert sum(v > 0 for v in w.values()) == 10 and sum(v < 0 for v in w.values()) == 10
    w = target_weights(s.iloc[:29], BacktestSpec(quantile=1.0 / 3.0))  # 29 names -> 9 per side
    assert sum(v > 0 for v in w.values()) == 9


def test_no_lookahead_same_day_signal_earns_nothing():
    dates, names, rets = _toy(120, 6)
    same_day = rets.copy()             # "signal" equal to the SAME day's return (unknowable at the open)
    next_day = rets.shift(-1)          # signal equal to the NEXT day's return (perfect foresight)
    spec = BacktestSpec(holding_days=1, commission_bps=0, slippage_bps=0, borrow_bps_per_year=0)
    r_same = run_backtest(same_day, rets, spec).daily["gross_ret"]
    r_next = run_backtest(next_day, rets, spec).daily["gross_ret"]
    assert abs(r_same.mean()) < 0.5 * r_next.mean()  # weights formed at close d only earn d+1 returns
    assert r_next.mean() > 0


def test_costs_and_borrow_accounting():
    dates, names, rets = _toy(10, 6)
    rets[:] = 0.0
    sig = pd.DataFrame(np.tile(np.arange(6.0), (10, 1)), index=dates, columns=names)
    spec = BacktestSpec(holding_days=100, commission_bps=1, slippage_bps=9, borrow_bps_per_year=252)
    d = run_backtest(sig, rets, spec).daily
    assert d["turnover"].iloc[0] == pytest.approx(1.0)           # open 0.5 long + 0.5 short
    assert d["cost"].iloc[0] == pytest.approx(1.0 * 10 / 1e4)    # 10 bps one-way on notional
    nav_after_day0 = 1.0 - 10 / 1e4
    assert d["borrow"].iloc[1] == pytest.approx(0.5 * (252 / 1e4 / 252) / nav_after_day0)  # 0.5 short x 1bp/day
    assert d["turnover"].iloc[1:].sum() == 0.0                    # no rebalance within holding period
    assert (d["net_ret"] <= d["gross_ret"] + 1e-15).all()


def test_flat_when_signal_missing():
    dates, names, rets = _toy(10, 6)
    sig = pd.DataFrame(np.nan, index=dates, columns=names)
    d = run_backtest(sig, rets, BacktestSpec()).daily
    assert (d["gross_ret"] == 0).all() and not d["invested"].any()


def test_performance_metrics_known_series():
    r = pd.Series([0.01, -0.02, 0.03, 0.0, -0.01])
    p = performance(r)
    eq = (1 + r).cumprod()
    assert p["total_return"] == pytest.approx(eq.iloc[-1] - 1)
    assert p["max_drawdown"] == pytest.approx((eq / eq.cummax() - 1).min())
    assert p["hit_rate"] == pytest.approx(2 / 4)


def test_factor_regression_recovers_alpha_and_beta():
    rng = np.random.default_rng(3)
    idx = [str(d.date()) for d in pd.bdate_range("2020-01-01", periods=500)]
    ff = pd.DataFrame(rng.normal(0, 0.01, (500, 4)), index=idx, columns=["mkt_rf", "smb", "hml", "mom"])
    r = 0.0004 + 0.5 * ff["mkt_rf"] - 0.2 * ff["mom"] + rng.normal(0, 0.001, 500)
    out = factor_regression(r, ff)
    assert out["beta_mkt_rf"] == pytest.approx(0.5, abs=0.02)
    assert out["beta_mom"] == pytest.approx(-0.2, abs=0.02)
    assert out["alpha_annual"] == pytest.approx(0.0004 * 252, abs=0.02)


def test_walk_forward_selection_never_sees_test_year():
    dates = [str(d.date()) for d in pd.bdate_range("2019-01-01", "2021-12-31")]
    rng = np.random.default_rng(5)
    names = [f"S{i}" for i in range(6)]
    rets = pd.DataFrame(rng.normal(0, 0.01, (len(dates), 6)), index=dates, columns=names)
    good = rets.shift(-1)                                   # foresight signal, but only valid in 2021
    good.loc[good.index < "2021-01-01"] = -good.loc[good.index < "2021-01-01"]
    noise = pd.DataFrame(rng.normal(size=rets.shape), index=dates, columns=names)
    wf = walk_forward({"good": good, "noise": noise}, rets, BacktestSpec(commission_bps=0, slippage_bps=0),
                      ["good", "noise"], [1], 2019, 2021, ("2022-01-01", "2022-12-31"))
    ch = wf["choices"].set_index("test_period")
    # for 2021 the choice is made on 2019-2020, where 'good' looked terrible -> noise chosen
    assert ch.loc["2021", "chosen_spec"] == "noise_h1"
