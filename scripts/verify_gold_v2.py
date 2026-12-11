"""Independent completeness audit of the final Gold v2 dataset (read-only).

Checks: checksum vs manifest; every eligible Silver unit present exactly once; per-ticker x unit-type counts;
exclusions with reasons; FinBERT/LM coverage and failures; missing sections per ticker.
Writes reports/tables/gold_v2_verification.json and docs/GOLD_V2_VERIFICATION.md.
"""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from alpha_engine.config.settings import AppConfig  # noqa: E402
from alpha_engine.sentiment.gold_v2 import FINBERT_SECTIONS, GoldV2Builder, sha256_text  # noqa: E402

PERIODS = {"historical_research_2019_2025", "extended_2026"}


def main() -> int:
    cfg = AppConfig.load()
    data = Path(cfg.storage.data_root)
    gdir = data / "gold" / "sentiment"
    gpath = gdir / "gold_sentiment_v2.parquet"
    man = json.loads((gdir / "gold_sentiment_v2_manifest.json").read_text())
    digest = hashlib.sha256(gpath.read_bytes()).hexdigest()
    g = pd.read_parquet(gpath)
    out = {"manifest": man, "checksum_matches_manifest": digest == man["sha256"],
           "sidecar_matches": (gdir / "gold_sentiment_v2.parquet.sha256").read_text().split()[0] == digest}

    # ---- eligible universe of units, rebuilt independently from Silver via the same builder rules
    units = GoldV2Builder(cfg).text_units()
    out["eligible_units"] = int(len(units))
    out["gold_rows"] = int(len(g))
    key = ["unit_id", "ticker", "unit_type"]
    dup = g.duplicated(key).sum()
    out["duplicate_rows"] = int(dup)
    missing = units.merge(g[key], on=key, how="left", indicator=True)
    missing = missing[missing["_merge"] == "left_only"]
    extra = g.merge(units[key], on=key, how="left", indicator=True)
    extra = extra[extra["_merge"] == "left_only"]
    out["eligible_missing_from_gold"] = int(len(missing))
    out["gold_rows_not_in_eligible"] = int(len(extra))
    out["unique_texts_scored"] = int(units["text_sha256"].nunique())

    # ---- exclusions with reasons (Silver rows that are not eligible)
    docs = pd.read_parquet(data / "silver" / "silver_sec_documents.parquet",
                           columns=["form", "section", "period_tag", "actionable_trading_date", "text"])
    news = pd.read_parquet(data / "silver" / "silver_financial_news.parquet",
                           columns=["link_status", "period_tag", "actionable_trading_date", "headline"])
    excl = {
        "sec_form_not_10k_10q_8k": int((~docs["form"].isin(["10-K", "10-Q", "8-K"])).sum()),
        "sec_outside_research_periods": int((docs["form"].isin(["10-K", "10-Q", "8-K"]) &
                                             ~docs["period_tag"].isin(PERIODS)).sum()),
        "sec_empty_text": int((docs["form"].isin(["10-K", "10-Q", "8-K"]) & docs["period_tag"].isin(PERIODS) &
                               ~docs["text"].fillna("").str.strip().astype(bool)).sum()),
        "news_link_status": news["link_status"].value_counts().to_dict(),
        "news_validated_outside_periods": int(((news["link_status"] == "validated") &
                                               ~news["period_tag"].isin(PERIODS)).sum()),
        "news_validated_no_actionable_date": int(((news["link_status"] == "validated") &
                                                  news["period_tag"].isin(PERIODS) &
                                                  news["actionable_trading_date"].isna()).sum()),
    }
    out["exclusions"] = excl

    # ---- scoring outcomes
    fin_expected = g["unit_type"].isin(FINBERT_SECTIONS) & ~((g["unit_type"] == "full_text_8k"))
    out["finbert_expected"] = int(fin_expected.sum())
    out["finbert_scored"] = int((fin_expected & g["finbert_net"].notna()).sum())
    out["finbert_failed"] = int((fin_expected & g["finbert_net"].isna()).sum())
    lm_col = "lm_tone" if "lm_tone" in g.columns else None
    out["lm_tone_nan_no_polarity_words"] = int(g[lm_col].isna().sum()) if lm_col else None
    out["lm_tone_nan_by_unit_type"] = (g[g[lm_col].isna()].groupby("unit_type").size().to_dict() if lm_col else {})
    for c in ["finbert_positive", "finbert_negative", "finbert_neutral"]:
        s = g.loc[g[c].notna(), c]
        assert s.between(0, 1).all(), c
    probsum = g[["finbert_positive", "finbert_negative", "finbert_neutral"]].dropna().sum(axis=1)
    out["finbert_prob_sum_max_abs_err"] = float((probsum - 1).abs().max()) if len(probsum) else None
    out["text_hash_consistency_sample_ok"] = bool(
        units.sample(min(500, len(units)), random_state=0).apply(lambda r: sha256_text(r["text"]) == r["text_sha256"],
                                                                 axis=1).all())

    # ---- per ticker x unit type
    ct = g.pivot_table(index="ticker", columns="unit_type", values="unit_id", aggfunc="count", fill_value=0)
    universe = cfg.universe.tickers
    ct = ct.reindex(universe, fill_value=0)
    out["by_ticker_unit_type"] = ct.astype(int).to_dict(orient="index")
    gaps = {}
    for t, row in ct.iterrows():
        z = [c for c in ["headline", "earnings_press_release", "mdna", "risk_factors", "full_text", "full_text_8k"]
             if c in ct.columns and row[c] == 0]
        if z:
            gaps[t] = z
    out["zero_count_sections_by_ticker"] = gaps
    cov_path = data / "silver" / "silver_sec_section_coverage.parquet"
    if cov_path.exists():
        cov = pd.read_parquet(cov_path)
        out["section_coverage_columns"] = list(cov.columns)
    out["date_range"] = [str(g["actionable_trading_date"].min()), str(g["actionable_trading_date"].max())]
    out["by_period_tag"] = g["period_tag"].value_counts().to_dict()

    out["verdict_complete"] = bool(out["checksum_matches_manifest"] and out["eligible_missing_from_gold"] == 0
                                   and out["gold_rows_not_in_eligible"] == 0 and dup == 0
                                   and out["finbert_failed"] == 0)
    tables = ROOT / "reports" / "tables"
    tables.mkdir(parents=True, exist_ok=True)
    (tables / "gold_v2_verification.json").write_text(json.dumps(out, indent=2, default=str), encoding="utf-8")

    md = ["# Gold v2 verification", "",
          f"Generated by `scripts/verify_gold_v2.py` from the final dataset (sha256 `{digest[:16]}…`).", "",
          "| Check | Result |", "|---|---|",
          f"| Checksum matches manifest and sidecar | {out['checksum_matches_manifest'] and out['sidecar_matches']} |",
          f"| Eligible units (rebuilt from Silver) | {out['eligible_units']:,} |",
          f"| Gold v2 rows | {out['gold_rows']:,} |",
          f"| Unique texts scored | {out['unique_texts_scored']:,} |",
          f"| Eligible units missing from Gold | {out['eligible_missing_from_gold']} |",
          f"| Gold rows not traceable to an eligible unit | {out['gold_rows_not_in_eligible']} |",
          f"| Duplicate rows | {out['duplicate_rows']} |",
          f"| FinBERT expected / scored / failed | {out['finbert_expected']:,} / {out['finbert_scored']:,} / "
          f"{out['finbert_failed']} |",
          f"| LM tone NaN (no polarity words; by design) | {out['lm_tone_nan_no_polarity_words']} "
          f"{out['lm_tone_nan_by_unit_type']} |",
          f"| Actionable date range | {out['date_range'][0]} → {out['date_range'][1]} |",
          f"| **Verdict: complete** | **{out['verdict_complete']}** |", "",
          "## Exclusions (not scored, by rule)", "", "```", json.dumps(excl, indent=2, default=str), "```", "",
          "## Rows by ticker and unit type", "", "| ticker | " + " | ".join(ct.columns) + " |",
          "|---|" + "---|" * len(ct.columns)]
    md += [f"| {t} | " + " | ".join(str(int(v)) for v in row) + " |" for t, row in ct.iterrows()]
    md += ["", "## Sections with zero units by ticker", ""]
    md += [f"- **{t}**: {', '.join(v)}" for t, v in gaps.items()] or ["- none"]
    (ROOT / "docs" / "GOLD_V2_VERIFICATION.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k not in ("by_ticker_unit_type", "manifest")}, indent=1,
                     default=str))
    return 0 if out["verdict_complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
