"""Read-only data access and readiness gating for the dashboard.

Rules:
  * Everything is read-only (DuckDB over Parquet, pandas for small CSV/JSON). Nothing is written.
  * Gold v2 is treated as FINAL only when its manifest says ``"complete": true``. While scoring runs,
    the Gold v2 Parquet is never opened.
  * Downstream outputs are FINAL only if they are newer than the final input they depend on
    (Gold v2 -> signals -> backtest -> report). Outputs left over from development runs on an
    incomplete Gold v2 are therefore never displayed as results.
  * Queries select only needed columns/rows and are cached (st.cache_data), so reopening is fast.
"""

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

import duckdb
import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from alpha_engine.config.settings import AppConfig  # noqa: E402

CFG = AppConfig.load()
DATA = CFG.storage.data_root
SILVER = CFG.storage.silver_path
GOLD = CFG.storage.gold_path
REPORTS = PROJECT_ROOT / "reports"
TABLES = REPORTS / "tables"
DOCS = PROJECT_ROOT / "docs"

P = {
    "prices": SILVER / "silver_market_prices.parquet",
    "news": SILVER / "silver_financial_news.parquet",
    "filings": SILVER / "silver_sec_filings.parquet",
    "coverage": SILVER / "silver_sec_section_coverage.parquet",
    "factors": SILVER / "silver_factors_daily.parquet",
    "gold_v2": GOLD / "sentiment" / "gold_sentiment_v2.parquet",
    "gold_v2_manifest": GOLD / "sentiment" / "gold_sentiment_v2_manifest.json",
    "events": GOLD / "signals" / "events_v2.parquet",
    "panel": GOLD / "signals" / "panel_signals_v2.parquet",
    "forward": GOLD / "signals" / "forward_returns_v2.parquet",
    "daily": GOLD / "backtest" / "daily_returns_v2.parquet",
    "report": REPORTS / "FINAL_RESEARCH_REPORT.md",
    "run_manifest": REPORTS / "run_manifest.json",
    "universe": PROJECT_ROOT / "config" / "universe_2019_top30.csv",
    "last_update": REPORTS / "monitoring" / "last_update.json",
}


# ----------------------------------------------------------------- readiness
@dataclass
class Readiness:
    gold_final: bool
    gold_rows: Optional[int]
    gold_built: Optional[str]
    signals_final: bool
    backtest_final: bool
    report_final: bool
    scored_so_far: Optional[int]


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return -1.0


def _read_json(p: Path) -> Optional[dict]:
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # missing, or mid-write: treat as not ready


@st.cache_data(ttl=120, show_spinner=False)
def scored_count() -> Optional[int]:
    """Number of texts in the Gold v2 scoring cache (directory listing only; files are not opened)."""
    root = CFG.storage.cache_path / "sentiment_v2"
    if not root.exists():
        return None
    n = 0
    for sub in os.scandir(root):
        if sub.is_dir():
            n += sum(1 for e in os.scandir(sub.path) if e.name.endswith(".json.gz"))
    return n


@st.cache_data(ttl=60, show_spinner=False)
def readiness() -> Readiness:
    man = _read_json(P["gold_v2_manifest"]) or {}
    gold_final = bool(man.get("complete")) and P["gold_v2"].exists()
    sig = gold_final and _mtime(P["events"]) > _mtime(P["gold_v2"]) and _mtime(P["panel"]) > _mtime(P["gold_v2"])
    bt = sig and _mtime(P["daily"]) > _mtime(P["events"]) and (TABLES / "backtest_summary.csv").exists()
    rep = bt and _mtime(P["report"]) > _mtime(P["daily"])
    return Readiness(gold_final, man.get("rows") if gold_final else None, man.get("built_at_utc") if gold_final else None,
                     sig, bt, rep, None if gold_final else scored_count())


# --------------------------------------------------- daily monitoring updates
_SEEN = {"version": None}


def data_version() -> tuple:
    """Modification times of the outputs a daily update rewrites (cheap: stat calls only)."""
    return (tuple(_mtime(path) for path in P.values()),
            tuple((path.name, _mtime(path)) for path in sorted(TABLES.glob("*.csv"))))


def invalidate_if_changed() -> bool:
    """Clears cached queries when a pipeline run has replaced the data since the last page view."""
    v = data_version()
    changed = _SEEN["version"] is not None and v != _SEEN["version"]
    if changed:
        st.cache_data.clear()
    _SEEN["version"] = v
    return changed


def last_update() -> Optional[dict]:
    return _read_json(P["last_update"])


@st.cache_data(show_spinner=False)
def recent_headlines(days: int = 7, limit: int = 200) -> pd.DataFrame:
    """Scored headlines published in the last ``days`` days of available news (all tickers)."""
    return q(f"WITH m AS (SELECT max(TRY_CAST(replace(published_at_utc, ' UTC', '') AS TIMESTAMP)) mx FROM '{pq('gold_v2')}' "
             f"WHERE unit_type='headline') "
             f"SELECT TRY_CAST(replace(g.published_at_utc, ' UTC', '') AS TIMESTAMP) AS published_utc, g.actionable_trading_date, g.ticker, "
             f"n.publisher, n.headline, g.finbert_label, g.finbert_net, g.lm_tone, n.document_url, "
             f"s.finbert_net AS summary_net "
             f"FROM '{pq('gold_v2')}' g JOIN '{pq('news')}' n ON g.unit_id = n.silver_hash "
             f"LEFT JOIN (SELECT unit_id, finbert_net FROM '{pq('gold_v2')}' "
             f"WHERE unit_type='news_summary') s ON s.unit_id = g.unit_id || ':summary', m "
             f"WHERE g.unit_type='headline' AND TRY_CAST(replace(g.published_at_utc, ' UTC', '') AS TIMESTAMP) >= m.mx - INTERVAL {int(days)} DAY "
             f"ORDER BY published_utc DESC LIMIT {int(limit)}")


# ------------------------------------------------------------------- queries
def q(sql: str, params: Optional[list] = None) -> pd.DataFrame:
    threads = str(max(1, min(2, CFG.hardware.max_worker_threads)))
    with duckdb.connect(":memory:", config={"threads": threads}) as con:
        return con.execute(sql, params or []).df()


def pq(name: str) -> str:
    return str(P[name]).replace("\\", "/")


@st.cache_data(show_spinner=False)
def universe() -> pd.DataFrame:
    return pd.read_csv(P["universe"], dtype={"cik": str})


@st.cache_data(show_spinner=False)
def price_bounds() -> Dict[str, str]:
    r = q(f"SELECT min(trading_date) lo, max(trading_date) hi, count(DISTINCT ticker) n FROM '{pq('prices')}'")
    return {"lo": r.lo[0], "hi": r.hi[0], "n": int(r.n[0])}


@st.cache_data(show_spinner=False)
def overview_dates(gold_final: bool, backtest_final: bool) -> Dict[str, Optional[str]]:
    """Use dates inside each dataset rather than the date recorded by the last updater."""
    def latest(name: str, column: str, condition: str = "") -> Optional[str]:
        if not P[name].is_file():
            return None
        value = q(f"SELECT max(left(CAST({column} AS VARCHAR), 10)) AS latest "
                  f"FROM '{pq(name)}' {condition}").latest.iloc[0]
        return None if pd.isna(value) else str(value)

    return {
        "prices": latest("prices", "trading_date"),
        "filings": latest("filings", "filing_date"),
        "headlines": latest("news", "publication_timestamp_utc", "WHERE link_status = 'validated'"),
        "scored_headlines": latest("gold_v2", "published_at_utc", "WHERE unit_type = 'headline'")
        if gold_final else None,
        "backtest": latest("daily", "trading_date") if backtest_final else None,
    }


@st.cache_data(show_spinner=False)
def headlines_after_score_date(score_date: str, limit: int = 20) -> pd.DataFrame:
    """A read-only preview of validated headlines newer than the scored date."""
    return q(f"SELECT left(CAST(publication_timestamp_utc AS VARCHAR), 10) AS date, "
             f"ticker, headline, publisher FROM '{pq('news')}' "
             "WHERE link_status = 'validated' "
             "AND left(CAST(publication_timestamp_utc AS VARCHAR), 10) > ? "
             "ORDER BY publication_timestamp_utc DESC LIMIT ?", [score_date, limit])


@st.cache_data(show_spinner=False)
def prices(tickers: tuple, start: str, end: str) -> pd.DataFrame:
    ph = ",".join("?" * len(tickers))
    return q(f"SELECT ticker, trading_date, open, high, low, close, adj_close, volume FROM '{pq('prices')}' "
             f"WHERE ticker IN ({ph}) AND trading_date BETWEEN ? AND ? ORDER BY ticker, trading_date",
             list(tickers) + [start, end])


@st.cache_data(show_spinner=False)
def headlines(ticker: str, limit: int = 300) -> pd.DataFrame:
    return q(f"SELECT publication_timestamp_utc, actionable_trading_date, timestamp_precision, source, publisher, "
             f"headline, link_status, document_url, licence FROM '{pq('news')}' WHERE ticker = ? "
             f"ORDER BY publication_timestamp_utc DESC LIMIT {int(limit)}", [ticker])


@st.cache_data(show_spinner=False)
def news_coverage() -> pd.DataFrame:
    return q(f"SELECT source, link_status, substr(publication_timestamp_utc,1,4) yr, count(*) n FROM '{pq('news')}' "
             f"GROUP BY 1,2,3 ORDER BY 1,2,3")


@st.cache_data(show_spinner=False)
def news_by_ticker_year() -> pd.DataFrame:
    return q(f"SELECT ticker, substr(publication_timestamp_utc,1,4) yr, count(*) n FROM '{pq('news')}' "
             f"WHERE link_status='validated' GROUP BY 1,2")


@st.cache_data(show_spinner=False)
def filings_summary() -> pd.DataFrame:
    return q(f"SELECT ticker, form, substr(filing_date,1,4) yr, count(*) n, "
             f"sum(CASE WHEN items LIKE '%2.02%' THEN 1 ELSE 0 END) earnings_8k FROM '{pq('filings')}' GROUP BY 1,2,3")


@st.cache_data(show_spinner=False)
def section_coverage() -> pd.DataFrame:
    return q(f"SELECT ticker, form, section, status, count(*) n FROM '{pq('coverage')}' "
             f"WHERE role='primary' AND form IN ('10-K','10-Q') AND section IN ('mdna','risk_factors') GROUP BY 1,2,3,4")


@st.cache_data(show_spinner=False)
def factors_summary() -> pd.DataFrame:
    return q(f"SELECT count(*) AS n_days, min(trading_date) AS first_date, max(trading_date) AS last_date, "
             f"sum(CASE WHEN mkt_rf IS NULL OR smb IS NULL OR hml IS NULL OR rf IS NULL OR mom IS NULL THEN 1 ELSE 0 END) null_rows "
             f"FROM '{pq('factors')}'")


@st.cache_data(show_spinner=False)
def price_quality() -> pd.DataFrame:
    return q(f"SELECT ticker, count(*) AS sessions, min(trading_date) AS first_date, max(trading_date) AS last_date, "
             f"sum(CASE WHEN open IS NULL OR close IS NULL OR adj_close IS NULL THEN 1 ELSE 0 END) null_rows "
             f"FROM '{pq('prices')}' GROUP BY 1 ORDER BY 1")


# -------- final-only (callers must check readiness first)
@st.cache_data(show_spinner=False)
def gold_by_source(cols: tuple) -> pd.DataFrame:
    return q(f"SELECT unit_type, source, {', '.join(cols)} FROM '{pq('gold_v2')}'")


@st.cache_data(show_spinner=False)
def gold_ticker(ticker: str) -> pd.DataFrame:
    return q(f"SELECT unit_type, source, actionable_trading_date, published_at_utc, finbert_positive, finbert_negative, "
             f"finbert_neutral, finbert_net, lm_tone, lm_uncertainty_pct, word_count, document_ref, licence "
             f"FROM '{pq('gold_v2')}' WHERE ticker = ? ORDER BY actionable_trading_date", [ticker])


@st.cache_data(show_spinner=False)
def gold_headlines(ticker: str, limit: int = 300) -> pd.DataFrame:
    return q(f"SELECT left(g.published_at_utc, 10) AS published_date, g.actionable_trading_date, "
             f"g.source, n.publisher, n.headline, g.finbert_label, g.finbert_net, g.lm_tone, n.document_url "
             f"FROM '{pq('gold_v2')}' g JOIN '{pq('news')}' n ON g.unit_id = n.silver_hash "
             f"WHERE g.ticker = ? AND g.unit_type='headline' "
             f"ORDER BY g.published_at_utc DESC LIMIT ?", [ticker, limit])


@st.cache_data(show_spinner=False)
def panel_latest(family: str) -> pd.DataFrame:
    col = f"sig_{family}"
    return q(f"WITH d AS (SELECT max(trading_date) m FROM '{pq('panel')}' WHERE {col} IS NOT NULL) "
             f"SELECT p.trading_date, p.ticker, p.{col} AS signal, p.n_{family} AS n_events FROM '{pq('panel')}' p, d "
             f"WHERE p.trading_date = d.m AND p.{col} IS NOT NULL ORDER BY signal DESC")


@st.cache_data(show_spinner=False)
def panel_ticker(ticker: str) -> pd.DataFrame:
    return q(f"SELECT * FROM '{pq('panel')}' WHERE ticker = ? ORDER BY trading_date", [ticker])


@st.cache_data(show_spinner=False)
def forward_ticker(ticker: str) -> pd.DataFrame:
    return q(f"SELECT * FROM '{pq('forward')}' WHERE ticker = ? ORDER BY trading_date", [ticker])


@st.cache_data(show_spinner=False)
def daily_strategy(strategy: str) -> pd.DataFrame:
    return q(f"SELECT trading_date, gross_ret, net_ret, cost, borrow, turnover, n_long, n_short, invested "
             f"FROM '{pq('daily')}' WHERE strategy = ? ORDER BY trading_date", [strategy])


def benchmark_returns(trading_dates: pd.Series) -> pd.Series:
    previous_month = (pd.Timestamp(trading_dates.iloc[0]) - pd.Timedelta(days=30)).date().isoformat()
    price = prices((CFG.universe.benchmark,), previous_month, trading_dates.iloc[-1])
    return price.set_index("trading_date")["adj_close"].pct_change(fill_method=None).reindex(trading_dates)


@dataclass
class RollingBacktest:
    daily: pd.DataFrame
    strategy: dict
    benchmark: dict

    @property
    def year(self) -> str:
        return self.daily["trading_date"].iloc[-1][:4]


@st.cache_data(show_spinner=False)
def rolling_backtest(strategy: str) -> Optional[RollingBacktest]:
    """Compute year-to-date statistics from the strategy's latest daily simulation."""
    from alpha_engine.backtesting.engine import factor_regression, performance

    daily = daily_strategy(strategy).dropna(subset=["net_ret"])
    if daily.empty:
        return None
    year = daily["trading_date"].iloc[-1][:4]
    daily = daily[daily["trading_date"].str.startswith(year)]
    if len(daily) < 2:
        return None

    by_date = daily.set_index("trading_date")
    metrics = performance(by_date["net_ret"], by_date["turnover"])
    if P["factors"].is_file():
        factors = q(f"SELECT trading_date, mkt_rf, smb, hml, mom FROM '{pq('factors')}' "
                    "WHERE trading_date BETWEEN ? AND ?", [by_date.index[0], by_date.index[-1]])
        fit = factor_regression(by_date["net_ret"], factors.set_index("trading_date"))
        metrics.update({f"ff_{name}": value for name, value in fit.items()})
    market = benchmark_returns(daily["trading_date"]) if P["prices"].is_file() else pd.Series(dtype=float)
    market_metrics = performance(market) if not market.empty and market.notna().all() else {}
    return RollingBacktest(daily, metrics, market_metrics)


@st.cache_data(show_spinner=False)
def strategies() -> List[str]:
    return q(f"SELECT DISTINCT strategy FROM '{pq('daily')}' ORDER BY 1")["strategy"].tolist()


@st.cache_data(show_spinner=False)
def table(name: str) -> pd.DataFrame:
    p = TABLES / name
    return pd.read_csv(p) if p.exists() else pd.DataFrame()


@st.cache_data(ttl=300, show_spinner=False)
def reddit_files() -> int:
    d = CFG.storage.bronze_path / "reddit"
    return len(list(d.glob("*_reddit*.json"))) if d.exists() else 0


def read_text(p: Path) -> Optional[str]:
    try:
        return p.read_text(encoding="utf-8")
    except OSError:
        return None
