"""Exercise the dashboard's 'final data' branches against SYNTHETIC test fixtures in a temp folder.

The real Gold v2 / signal / backtest outputs are never opened here (Gold v2 may still be scoring).
Fixture values are arbitrary test data with the production schemas; they are never shown in the app.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def fixtures(tmp_path_factory):
    d = tmp_path_factory.mktemp("dash_fixture")
    rng = np.random.default_rng(0)
    dates = [str(x.date()) for x in pd.bdate_range("2023-01-02", periods=120)]
    tickers = ["AAPL", "MSFT", "JPM", "XOM", "AMZN", "NVDA", "JNJ", "TSLA"]
    rows = []
    for t in tickers:
        for i in range(20):
            rows.append({"ticker": t, "unit_type": ["headline", "mdna", "earnings_press_release"][i % 3],
                         "source": "FNSPID" if i % 3 == 0 else "SEC_EDGAR", "unit_id": f"{t}{i}",
                         "actionable_trading_date": dates[i * 5], "published_at_utc": dates[i * 5] + " 12:00:00 UTC",
                         "finbert_positive": 0.5, "finbert_negative": 0.2, "finbert_neutral": 0.3, "finbert_net": 0.3, "finbert_label": "positive",
                         "lm_tone": 0.1, "lm_uncertainty_pct": 1.0, "word_count": 100, "document_ref": "x", "licence": "test"})
    pd.DataFrame(rows).to_parquet(d / "gold.parquet")
    pd.DataFrame([{"silver_hash": f"{t}{i}", "headline": f"headline {t} {i}", "publisher": "p", "document_url": "u"}
                  for t in tickers for i in range(20)]).to_parquet(d / "news.parquet")
    panel = pd.DataFrame([{"trading_date": dt, "ticker": t, **{f"sig_{f}": rng.normal() for f in
                          ["combined", "news", "sec", "finbert", "lm", "uncertainty", "tone_change"]},
                           **{f"n_{f}": 1 for f in ["combined", "news", "sec", "finbert", "lm", "uncertainty", "tone_change"]},
                           "split": "out_of_sample"} for dt in dates for t in tickers])
    panel.to_parquet(d / "panel.parquet")
    pd.DataFrame([{"trading_date": dt, "ticker": t, **{f"car_ff_tr_{h}": rng.normal(0, .01) for h in (1, 3, 5, 10)}}
                  for dt in dates for t in tickers]).to_parquet(d / "forward.parquet")
    daily = pd.concat([pd.DataFrame({"trading_date": dates, "gross_ret": rng.normal(0, .005, len(dates)),
                                     "net_ret": rng.normal(0, .005, len(dates)), "cost": 1e-4, "borrow": 1e-5,
                                     "turnover": .1, "n_long": 3, "n_short": 3, "invested": True, "strategy": s})
                       for s in ["combined_h5", "walk_forward"]])
    daily.to_parquet(d / "daily.parquet")
    tables = d / "tables"
    tables.mkdir()
    pd.DataFrame([{"family": "combined", "horizon": h, "split": "out_of_sample", "mean_ic": 0.01, "t_nw": 1.0,
                   "ic_positive_share": .5, "n_dates": 100, "avg_names": 8} for h in (1, 3, 5, 10)]).to_csv(tables / "panel_ic.csv", index=False)
    pd.DataFrame([{"family": "combined", "horizon": 5, "split": "out_of_sample", "spread_per_day": 0.0}]).to_csv(tables / "panel_terciles.csv", index=False)
    summ = [{"strategy": s, "split": sp, "returns": k, "annual_return": .01, "sharpe": .2, "max_drawdown": -.1,
             "hit_rate": .5, "annual_turnover": 10.0, "ff_alpha_annual": .01, "ff_t_alpha": .5}
            for s in ["combined_h5", "walk_forward"] for sp in ["full_2019_2025", "out_of_sample"] for k in ["net", "gross"]]
    summ += [{"strategy": "SPY_buy_and_hold", "split": sp, "returns": "benchmark", "annual_return": .1, "sharpe": .8,
              "max_drawdown": -.2} for sp in ["full_2019_2025", "out_of_sample"]]
    pd.DataFrame(summ).to_csv(tables / "backtest_summary.csv", index=False)
    pd.DataFrame([{"one_way_cost_bps": c, "split": "out_of_sample", "sharpe": .2 - c / 100} for c in (0, 6, 15)]).to_csv(tables / "cost_sensitivity.csv", index=False)
    pd.DataFrame([{"test_period": "2024", "chosen_spec": "combined_h5"}]).to_csv(tables / "walk_forward_choices.csv", index=False)
    (d / "report.md").write_text("# Test report\n\nSome text.\n", encoding="utf-8")
    (d / "run_manifest.json").write_text(json.dumps({"generated_utc": "test", "data_files": []}), encoding="utf-8")
    return d


SCRIPT = """
import sys
for _m in [m for m in list(sys.modules) if m in ("data", "ui") or m == "views" or m.startswith("views.")]:
    del sys.modules[_m]
from pathlib import Path
sys.path.insert(0, r"{dash}")
sys.path.insert(0, r"{dash}/views")
import data, ui
F = Path(r"{fx}")
data.P.update({{"gold_v2": F/"gold.parquet", "news": F/"news.parquet", "panel": F/"panel.parquet",
               "forward": F/"forward.parquet", "daily": F/"daily.parquet", "report": F/"report.md",
               "run_manifest": F/"run_manifest.json"}})
data.TABLES = F/"tables"
data.readiness = lambda: data.Readiness(True, 160, "test", True, True, True, None)
ui.setup()
from views import {page}
{page}.render()
"""


@pytest.mark.parametrize("page", ["overview", "sentiment", "signals", "backtest", "reports"])
def test_final_branch_renders(fixtures, page):
    at = st_testing.AppTest.from_string(SCRIPT.format(dash=str(ROOT / "dashboard"), fx=str(fixtures), page=page),
                                        default_timeout=300)
    at.run()
    assert not at.exception, f"{page}: {[e.value for e in at.exception]}"
    assert "processing" not in " ".join(m.value for m in at.markdown).lower()
