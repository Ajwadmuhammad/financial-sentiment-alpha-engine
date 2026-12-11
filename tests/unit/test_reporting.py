"""Reporting helpers: tables, mechanical interpretation statements, limitations (FR-24, §5.4)."""

import numpy as np
import pandas as pd

from alpha_engine.config.settings import AppConfig
from alpha_engine.reporting.report import interpretation, limitations, md_table


def test_md_table_formats_and_handles_nan():
    t = md_table(pd.DataFrame({"a": ["x", "y"], "b": [0.123456, np.nan]}))
    lines = t.splitlines()
    assert lines[0] == "| a | b |" and lines[2] == "| x | 0.1235 |" and lines[3] == "| y |  |"
    assert md_table(pd.DataFrame()) == "_(no rows)_"


def test_interpretation_counts_significance_and_warns_on_multiple_tests():
    ic = pd.DataFrame({"family": ["a", "a", "b"], "horizon": [5, 5, 5], "split": ["in_sample", "out_of_sample", "in_sample"],
                       "mean_ic": [0.05, 0.01, -0.02], "t_nw": [2.5, 0.4, -1.0], "n_dates": [700, 700, 700]})
    summ = pd.DataFrame({"strategy": ["combined_h5"], "returns": ["net"], "split": ["out_of_sample"],
                         "sharpe": [0.31], "ff_alpha_annual": [0.012], "ff_t_alpha": [0.8]})
    out = "\n".join(interpretation(pd.DataFrame(), ic, summ, "combined_h5"))
    assert "1 have |t| ≥ 1.96" in out and "by chance" in out
    assert "out_of_sample: +0.31" in out
    assert "does not imply a profitable strategy" in out


def test_limitations_mention_blocked_sources_and_news_years():
    ev = pd.DataFrame({"source_group": ["news", "news", "sec_mdna"],
                       "actionable_trading_date": ["2019-03-01", "2020-05-01", "2023-01-01"]})
    text = "\n".join(limitations(AppConfig.load(), pd.DataFrame(), ev))
    assert "2019, 2020" in text
    assert "transcripts" in text.lower() and "reddit" in text.lower() and "survivorship" in text.lower()
