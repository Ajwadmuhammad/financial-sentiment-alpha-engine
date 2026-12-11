"""Generate docs/DATA_COVERAGE.md from the Silver layer (reproducible coverage reporting; SRS FR-24, §6).

Usage:
    python scripts/audit_coverage.py
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import pandas as pd  # noqa: E402

from alpha_engine.config.settings import AppConfig  # noqa: E402


def md(df: pd.DataFrame) -> str:
    df = df.copy()
    df.columns = [" / ".join(map(str, c)) if isinstance(c, tuple) else str(c) for c in df.columns]
    idx_name = df.index.name or ""
    head = "| " + " | ".join([idx_name] + list(df.columns)) + " |"
    sep = "|" + "---|" * (len(df.columns) + 1)
    rows = ["| " + " | ".join([str(i)] + [str(v) for v in r]) + " |" for i, r in zip(df.index, df.values)]
    return "\n".join([head, sep] + rows)


def main():
    cfg = AppConfig.load()
    S = cfg.storage.silver_path
    out = [f"# Data Coverage Report\n\nGenerated {datetime.now(timezone.utc):%Y-%m-%d %H:%M UTC} by "
           "`scripts/audit_coverage.py` from the Silver layer. Research window "
           f"{cfg.universe.research_period.start_date}..{cfg.universe.research_period.end_date}; "
           f"extended {cfg.universe.extended_period.start_date}..{cfg.universe.extended_period.end_date}.\n"]

    f = pd.read_parquet(S / "silver_sec_filings.parquet")
    f["year"] = f["filing_date"].str[:4]
    out += ["## SEC filings (index)\n", md(pd.crosstab(f["ticker"], f["form"])), "",
            md(pd.crosstab(f["year"], f["form"])), "",
            f"8-K Item 2.02 earnings releases: {int(f['items'].fillna('').str.contains('2.02').sum())}; "
            f"filings relevant for text signals: {int(f['is_relevant_for_signals'].fillna(False).sum())} of {len(f)}.\n"]

    d = pd.read_parquet(S / "silver_sec_documents.parquet", columns=["ticker", "section", "period_tag",
                                                                    "acceptance_timestamp_utc", "word_count"])
    d["year"] = d["acceptance_timestamp_utc"].str[:4]
    out += ["## SEC text sections (Silver documents)\n", md(pd.crosstab(d["section"], d["year"])), "",
            md(d.groupby("section")["word_count"].agg(["count", "median", "sum"]).astype(int)), ""]
    cov = pd.read_parquet(S / "silver_sec_section_coverage.parquet")
    p = cov[(cov.role == "primary") & cov.form.isin(["10-K", "10-Q"]) & cov.section.isin(["mdna", "risk_factors"])]
    rate = pd.crosstab(p["ticker"], [p["form"], p["section"]], values=(p["status"] == "found"), aggfunc="mean").round(2)
    out += ["Section found rate in primary 10-K/10-Q documents (not found = reported, never filled; "
            "10-Q Risk Factors are often a one-line 'no material changes' statement):\n", md(rate), ""]
    pr = d[(d.section == "earnings_press_release") & (d.period_tag == "historical_research_2019_2025")]
    out += ["Earnings press releases (8-K Item 2.02 EX-99.1; **proxy, not transcripts**) 2019–2025 by ticker:\n",
            md(pr.groupby("ticker").size().to_frame("releases")), ""]

    n = pd.read_parquet(S / "silver_financial_news.parquet")
    n["year"] = n["publication_timestamp_utc"].str[:4]
    out += ["## Financial news headlines\n", "Link status by source (FR-08; only `validated` may feed signals):\n",
            md(pd.crosstab(n["source"], n["link_status"])), "",
            "Validated headlines by ticker and year:\n",
            md(pd.crosstab(n[n.link_status == "validated"]["ticker"], n[n.link_status == "validated"]["year"])), "",
            f"Timestamp precision: {n['timestamp_precision'].value_counts().to_dict()}; "
            f"multi-ticker story rows: {int(n['is_multi_ticker'].sum())}; period tags: {n['period_tag'].value_counts().to_dict()}.\n"]

    fac = S / "silver_factors_daily.parquet"
    if fac.exists():
        ff = pd.read_parquet(fac)
        out += ["## Factors\n", f"Fama-French 3F + momentum daily: {len(ff)} days, "
                f"{ff['trading_date'].min()} .. {ff['trading_date'].max()}.\n"]
    pr_ = pd.read_parquet(S / "silver_market_prices.parquet", columns=["ticker", "trading_date"])
    out += ["## Prices\n", md(pr_.groupby("ticker")["trading_date"].agg(["count", "min", "max"])), ""]
    out += ["## Unavailable sources\n",
            "* Earnings-call transcripts (FR-02): **blocked** pending a licence decision (see `docs/SOURCE_DECISION_LOG.md`).",
            "* Reddit (FR-04): **unavailable** (no API credentials configured).", ""]

    target = ROOT / "docs" / "DATA_COVERAGE.md"
    target.write_text("\n".join(out), encoding="utf-8")
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
