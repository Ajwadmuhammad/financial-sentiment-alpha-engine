"""Signal-analysis statistics and reproducibility tests (constructed fixtures with known structure)."""

import numpy as np
import pandas as pd
import pytest

from alpha_engine.config.settings import AppConfig
from alpha_engine.signals import analysis
from alpha_engine.signals.events import build_events, build_panel


def _panel_fixture(ic_strength: float, seed: int = 0):
    rng = np.random.default_rng(seed)
    dates = [str(d.date()) for d in pd.bdate_range("2019-01-01", "2024-12-31")]
    tickers = [f"T{i}" for i in range(12)]
    rows, fwd = [], []
    for d in dates:
        s = rng.normal(size=len(tickers))
        y = ic_strength * s + rng.normal(size=len(tickers))
        for t, a, b in zip(tickers, s, y):
            rows.append({"trading_date": d, "ticker": t, "sig_x": a})
            fwd.append({"trading_date": d, "ticker": t, "car_ff_tr_1": b / 100})
    p = pd.DataFrame(rows)
    p["split"] = np.where(p.trading_date <= "2022-12-31", "in_sample", "out_of_sample")
    return p, pd.DataFrame(fwd)


def test_panel_ic_recovers_positive_relation():
    p, f = _panel_fixture(0.5)
    ic = analysis.panel_ic(p, f, ["x"], [1], min_names=6).set_index("split")
    assert ic.loc["in_sample", "mean_ic"] > 0.3 and ic.loc["in_sample", "t_nw"] > 10
    assert ic.loc["out_of_sample", "n_dates"] > 400


def test_panel_ic_near_zero_for_noise():
    p, f = _panel_fixture(0.0, seed=1)
    ic = analysis.panel_ic(p, f, ["x"], [1], min_names=6).set_index("split")
    assert abs(ic.loc["in_sample", "mean_ic"]) < 0.03 and abs(ic.loc["in_sample", "t_nw"]) < 3


def test_terciles_spread_sign():
    p, f = _panel_fixture(0.5, seed=2)
    t = analysis.panel_terciles(p, f, ["x"], [1], min_names=6).set_index("split")
    assert t.loc["in_sample", "mean_high"] > t.loc["in_sample", "mean_low"]
    assert t.loc["in_sample", "spread_per_day"] > 0


def test_event_study_clustered_and_tercile_columns():
    rng = np.random.default_rng(4)
    n = 400
    ev = pd.DataFrame({"source_group": "news", "split": "in_sample",
                       "actionable_trading_date": rng.choice([f"2020-01-{i:02d}" for i in range(1, 29)], n),
                       "combined_z": rng.normal(size=n)})
    ev["car_ff_tr_1"] = 0.01 * ev["combined_z"] + rng.normal(0, 0.01, n)
    es = analysis.event_study(ev, [1], "combined_z")
    row = es[(es.model == "ff") & (es.window == "tr")].iloc[0]
    assert row.n_events == n and row.slope_per_z == pytest.approx(0.01, abs=0.003) and row.t_slope > 5
    assert row.spread_high_low > 0


def test_signal_construction_is_deterministic():
    """Identical inputs + config give identical events and panels (SRS reproducibility attribute)."""
    cfg = AppConfig.load()
    rng = np.random.default_rng(7)
    dates = [str(d.date()) for d in pd.bdate_range("2019-01-01", periods=300)]
    g = pd.DataFrame({"unit_id": [f"u{i}" for i in range(600)], "ticker": rng.choice(["AAA", "BBB", "CCC"], 600),
                      "unit_type": rng.choice(["headline", "mdna", "earnings_press_release"], 600),
                      "form": "10-Q", "actionable_trading_date": rng.choice(dates, 600),
                      "finbert_net": rng.normal(size=600), "lm_tone": rng.uniform(-1, 1, 600),
                      "lm_uncertainty_pct": rng.uniform(0, 3, 600)})
    e1, e2 = build_events(cfg, g), build_events(cfg, g.sample(frac=1, random_state=3))
    cols = ["unit_id", "combined_z", "finbert_z", "lm_z", "change_z"]
    pd.testing.assert_frame_equal(e1[cols].sort_values("unit_id").reset_index(drop=True),
                                  e2[cols].sort_values("unit_id").reset_index(drop=True))
    p1 = build_panel(cfg, e1, dates, ["AAA", "BBB", "CCC"])
    p2 = build_panel(cfg, e2, dates, ["AAA", "BBB", "CCC"])
    pd.testing.assert_frame_equal(p1, p2)
