"""Silver Layer ETL & Data Cleaning Pipeline.

Reads raw immutable records from Bronze lakehouse, validates integrity, removes duplicates,
performs entity mapping, normalizes timestamps, calculates Point-in-Time (PIT) trading dates,
and serializes cleaned data into partitioned Apache Parquet tables in Silver lakehouse.
"""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple
import duckdb
import pandas as pd

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger
from alpha_engine.engineering.entity_mapper import EntityMapper
from alpha_engine.engineering.pit_aligner import (
    PRECISION_SECOND,
    PointInTimeAligner,
    detect_timestamp_precision,
)
from alpha_engine.engineering.relevance import assess_link
from alpha_engine.utils.bronze_io import list_versions


LEGACY_PLACEHOLDER_PUBLISHERS = {"Yahoo Finance / Media Partner", "Financial Media"}


class SilverDataCleaner:
    """Cleans, normalizes, and aligns raw Bronze data into Silver Parquet lakehouse."""

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("silver_data_cleaner", config=self.config)
        self.bronze_dir = self.config.storage.bronze_path
        self.silver_dir = self.config.storage.silver_path
        self.silver_dir.mkdir(parents=True, exist_ok=True)
        self.pit_aligner = PointInTimeAligner()

        # Cache of valid trading days from SPY benchmark prices
        self._trading_calendar: List[str] = []

    def period_tag_for(self, date_str: str) -> str:
        """Tags a 'YYYY-MM-DD' date with the configured study window."""
        u = self.config.universe
        if u.research_period.contains(date_str):
            return "historical_research_2019_2025"
        if u.extended_period.contains(date_str):
            return "extended_2026"
        return "outside_study_window"

    def clean_text(self, text: str) -> str:
        """Cleans and standardizes textual content."""
        if not text or pd.isna(text):
            return ""
        s = str(text).strip()
        # Remove multiple whitespaces and control characters
        s = re.sub(r"[\r\n\t]+", " ", s)
        s = re.sub(r"\s+", " ", s)
        return s

    def get_trading_calendar(self) -> List[str]:
        """Loads sorted list of verified historical trading days from Bronze SPY prices."""
        if self._trading_calendar:
            return self._trading_calendar

        spy_files = list_versions(self.bronze_dir / "market_prices", "SPY_daily_prices.parquet")
        if spy_files:
            df = pd.concat([pd.read_parquet(f, columns=["date"]) for f in spy_files], ignore_index=True)
            dates = sorted(df["date"].dt.strftime("%Y-%m-%d").unique().tolist())
            self._trading_calendar = dates
            self.logger.info(f"Loaded trading calendar with {len(dates)} active market sessions.")
            return self._trading_calendar

        return []

    # -------------------------------------------------------------
    # 1. Market Price Cleaning (Bronze -> Silver)
    # -------------------------------------------------------------
    def process_market_prices(self) -> Tuple[pd.DataFrame, Dict]:
        """Cleans and validates market price records for all tickers."""
        price_dir = self.bronze_dir / "market_prices"
        parquet_files = list_versions(price_dir, "_daily_prices.parquet")
        by_ticker: Dict[str, List[pd.DataFrame]] = {}
        for pf in parquet_files:  # oldest first
            part = pd.read_parquet(pf)
            if part.empty:
                continue
            by_ticker.setdefault(str(part["ticker"].iloc[0]).upper(), []).append(part)

        metrics = {
            "bronze_records": 0,
            "silver_records": 0,
            "duplicates_removed": 0,
            "invalid_records_rejected": 0,
            "tickers_processed": 0
        }

        all_cleaned_dfs = []
        trading_calendar = self.get_trading_calendar()

        for ticker, parts in sorted(by_ticker.items()):
            if not EntityMapper.is_valid_universe_ticker(ticker):
                self.logger.warning(f"Skipping price data with unknown ticker: {ticker}")
                continue

            df = pd.concat(parts, ignore_index=True)  # later snapshots come last -> keep="last" wins
            bronze_count = len(df)
            metrics["bronze_records"] += bronze_count

            # 1. Deduplication on (ticker, date)
            df = df.drop_duplicates(subset=["ticker", "date"], keep="last")
            dupes = bronze_count - len(df)
            metrics["duplicates_removed"] += dupes

            # 2. Validation: prices > 0, volume >= 0, zero nulls in OHLC
            valid_mask = (
                (df["open"] > 0) &
                (df["high"] >= df["low"]) &
                (df["close"] > 0) &
                (df["volume"] >= 0) &
                df["adj_close"].notnull()
            )
            invalid_count = len(df) - valid_mask.sum()
            metrics["invalid_records_rejected"] += invalid_count
            df = df[valid_mask].copy()

            # 3. Add Entity mapping fields
            entity = EntityMapper.get_by_ticker(ticker)
            df["company_name"] = entity.company_name
            df["cik"] = entity.cik
            df["sector"] = entity.sector

            # 4. Standardize dates
            df["trading_date"] = df["date"].dt.strftime("%Y-%m-%d")

            # 5. Clean silver record hash
            def row_hash(row):
                return hashlib.sha256(f"{ticker}:{row['trading_date']}:{row['close']}:{row['volume']}".encode("utf-8")).hexdigest()

            df["silver_hash"] = df.apply(row_hash, axis=1)

            all_cleaned_dfs.append(df)
            metrics["tickers_processed"] += 1

        if all_cleaned_dfs:
            combined_df = pd.concat(all_cleaned_dfs, ignore_index=True)
            combined_df.sort_values(by=["ticker", "date"], inplace=True)
            metrics["silver_records"] = len(combined_df)

            # Save to Silver lakehouse
            silver_out = self.silver_dir / "silver_market_prices.parquet"
            combined_df.to_parquet(silver_out, engine="pyarrow", index=False)
            self.logger.info(f"Saved cleaned market prices -> {silver_out.name} ({len(combined_df)} records)")
            return combined_df, metrics

        return pd.DataFrame(), metrics

    # -------------------------------------------------------------
    # 2. SEC EDGAR Filings Cleaning (Bronze -> Silver)
    # -------------------------------------------------------------
    def process_sec_filings(self) -> Tuple[pd.DataFrame, Dict]:
        """Cleans, normalizes timestamps, and applies PIT alignment to SEC filings."""
        sec_dir = self.bronze_dir / "sec_edgar"
        json_files = list_versions(sec_dir, "_filings.json")

        metrics = {
            "bronze_records": 0,
            "silver_records": 0,
            "duplicates_removed": 0,
            "invalid_records_rejected": 0,
            "tickers_processed": 0
        }

        records_list = []
        trading_calendar = self.get_trading_calendar()

        filings_by_ticker: Dict[str, Dict[str, Dict]] = {}
        for jf in json_files:  # oldest first, so newer snapshots replace older metadata
            try:
                data = json.loads(jf.read_text(encoding="utf-8"))
            except Exception as e:
                self.logger.error(f"Failed to read {jf.name}: {e}")
                continue

            ticker = data.get("ticker", "").upper()
            if not EntityMapper.is_valid_universe_ticker(ticker):
                continue

            filings = data.get("filings", [])
            metrics["bronze_records"] += len(filings)
            bucket = filings_by_ticker.setdefault(ticker, {})
            for f in filings:
                acc_num = f.get("accession_number")
                if not acc_num:
                    metrics["invalid_records_rejected"] += 1
                    continue
                if acc_num in bucket:
                    metrics["duplicates_removed"] += 1
                bucket[acc_num] = f

        for ticker, bucket in sorted(filings_by_ticker.items()):
            entity = EntityMapper.get_by_ticker(ticker)

            for acc_num, f in bucket.items():

                form = f.get("form", "")
                acceptance_dt_raw = f.get("acceptance_datetime")
                filing_date_raw = f.get("filing_date")

                # Parse exact acceptance datetime UTC
                acceptance_utc = self.pit_aligner.parse_to_utc_datetime(acceptance_dt_raw)
                if not acceptance_utc:
                    metrics["invalid_records_rejected"] += 1
                    continue

                # Compute Point-in-Time actionable trading date
                actionable_date = self.pit_aligner.calculate_actionable_trading_date(
                    event_utc=acceptance_utc,
                    valid_trading_days_sorted=trading_calendar
                )

                doc_desc = self.clean_text(f.get("primary_doc_description", ""))
                primary_doc = f.get("primary_document", "")
                doc_nature = f.get("document_nature", "SEC_Regulatory_Filing")
                period_tag = f.get("period_tag", "historical_research_2019_2025")

                silver_hash = hashlib.sha256(
                    f"{ticker}:{acc_num}:{acceptance_utc.isoformat()}".encode("utf-8")
                ).hexdigest()

                records_list.append({
                    "ticker": ticker,
                    "company_name": entity.company_name,
                    "cik": entity.cik,
                    "sector": entity.sector,
                    "form": form,
                    "document_nature": doc_nature,
                    "period_tag": period_tag,
                    "accession_number": acc_num,
                    "filing_date": filing_date_raw,
                    "acceptance_timestamp_utc": acceptance_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "actionable_trading_date": actionable_date,
                    "primary_document": primary_doc,
                    "primary_doc_description": doc_desc,
                    "document_size_bytes": f.get("document_size_bytes", 0),
                    "document_url": f.get("document_url", ""),
                    # Phase 4R index fields (absent in legacy pre-4R records -> null)
                    "items": ",".join(f["items"]) if isinstance(f.get("items"), list) else None,
                    "is_relevant_for_signals": f.get("is_relevant_for_signals"),
                    "report_date": f.get("report_date"),
                    "silver_hash": silver_hash,
                    "source": "SEC_EDGAR",
                    "timestamp_precision": PRECISION_SECOND,
                })

            metrics["tickers_processed"] += 1

        if records_list:
            df = pd.DataFrame(records_list)
            df.sort_values(by=["ticker", "acceptance_timestamp_utc"], inplace=True)
            metrics["silver_records"] = len(df)

            silver_out = self.silver_dir / "silver_sec_filings.parquet"
            df.to_parquet(silver_out, engine="pyarrow", index=False)
            self.logger.info(f"Saved cleaned SEC filings -> {silver_out.name} ({len(df)} records)")
            return df, metrics

        return pd.DataFrame(), metrics

    # -------------------------------------------------------------
    # 3. Financial News Cleaning (Bronze -> Silver)
    # -------------------------------------------------------------
    def process_financial_news(self) -> Tuple[pd.DataFrame, Dict]:
        """Cleans, normalizes timestamps, and applies PIT alignment to financial news."""
        news_dir = self.bronze_dir / "financial_news"
        json_files = list_versions(news_dir, "_news.json")

        metrics = {
            "bronze_records": 0,
            "silver_records": 0,
            "duplicates_removed": 0,
            "invalid_records_rejected": 0,
            "tickers_processed": 0
        }

        records_list = []
        trading_calendar = self.get_trading_calendar()
        seen_by_ticker: Dict[str, Dict[str, int]] = {}  # chash -> index in records_list

        for jf in json_files:  # oldest first; all snapshots are unioned, duplicates dropped
            try:
                data = json.loads(jf.read_text(encoding="utf-8"))
            except Exception as e:
                self.logger.error(f"Failed to read {jf.name}: {e}")
                continue

            ticker = data.get("ticker", "").upper()
            if not EntityMapper.is_valid_universe_ticker(ticker):
                continue

            news_items = data.get("news", [])
            metrics["bronze_records"] += len(news_items)
            seen_hashes = seen_by_ticker.setdefault(ticker, {})
            entity = EntityMapper.get_by_ticker(ticker)

            for n in news_items:
                headline_raw = n.get("headline", "")
                headline_clean = self.clean_text(headline_raw)
                if not headline_clean or len(headline_clean) < 5:
                    metrics["invalid_records_rejected"] += 1
                    continue

                pub_ts_raw = n.get("publication_timestamp") or n.get("publication_raw")
                # Precision is judged on the source's own raw value (archive fields are date-only)
                precision = detect_timestamp_precision(n.get("publication_raw") or pub_ts_raw)
                pub_utc = self.pit_aligner.parse_to_utc_datetime(pub_ts_raw)
                if not pub_utc:
                    metrics["invalid_records_rejected"] += 1
                    continue

                # Cross-source dedup key: ticker + publication DAY + normalised headline.
                # The day is the source's own date for date-only stamps, and the US Eastern date for
                # precise stamps, so an archive copy and a precisely-timed copy of one story collide.
                pub_day = (pub_utc.strftime("%Y-%m-%d") if precision != PRECISION_SECOND
                           else pub_utc.astimezone(self.pit_aligner.EASTERN_TZ).strftime("%Y-%m-%d"))
                norm_key = f"{ticker}:{pub_day}:{headline_clean.lower()}"
                chash = hashlib.sha256(norm_key.encode("utf-8")).hexdigest()

                replace_idx = None
                if chash in seen_hashes:
                    metrics["duplicates_removed"] += 1
                    prev_idx = seen_hashes[chash]
                    # keep the copy with the more precise timestamp (second beats date-only)
                    if precision == PRECISION_SECOND and records_list[prev_idx]["timestamp_precision"] != PRECISION_SECOND:
                        replace_idx = prev_idx
                    else:
                        # keep a summary the first copy lacked (e.g. RSS copy of a Finnhub item)
                        if not records_list[prev_idx].get("summary"):
                            records_list[prev_idx]["summary"] = self.clean_text(n.get("summary")) or None
                        continue

                actionable_date = self.pit_aligner.calculate_actionable_trading_date(
                    event_utc=pub_utc,
                    valid_trading_days_sorted=trading_calendar,
                    timestamp_precision=precision,
                )

                period_tag = self.period_tag_for(pub_utc.strftime("%Y-%m-%d"))
                source = n.get("source", "Unknown_News_Source")
                # Never invent a publisher: missing stays null
                publisher = self.clean_text(n.get("publisher")) or None
                if publisher in LEGACY_PLACEHOLDER_PUBLISHERS:  # pre-4R hard-coded label, not a real publisher
                    publisher = None
                link_status, alias_hits, own_aliases, other_tickers = assess_link(headline_clean, ticker)

                record = {
                    "ticker": ticker,
                    "company_name": entity.company_name,
                    "cik": entity.cik,
                    "sector": entity.sector,
                    "headline": headline_clean,
                    "publisher": publisher,
                    "source": source,
                    "period_tag": period_tag,
                    "publication_timestamp_utc": pub_utc.strftime("%Y-%m-%d %H:%M:%S UTC"),
                    "actionable_trading_date": actionable_date,
                    "document_url": n.get("document_url", ""),
                    "silver_hash": chash,
                    "timestamp_precision": precision,
                    # FR-08 link validation (only 'validated' rows may feed signals)
                    "link_status": link_status,
                    "alias_hits": alias_hits,
                    "matched_aliases": ",".join(own_aliases),
                    "other_universe_tickers": ",".join(other_tickers),
                    # Article body where the source provides one (e.g. FNSPID); headlines satisfy FR-03
                    "article_text": self.clean_text(n.get("article_text")) or None,
                    # Short publisher summary where the source provides one (Finnhub); scored separately
                    "summary": self.clean_text(n.get("summary")) or None,
                    "licence": n.get("licence") or data.get("licence"),
                }
                if replace_idx is not None:
                    record["summary"] = record["summary"] or records_list[replace_idx].get("summary")
                    records_list[replace_idx] = record
                else:
                    seen_hashes[chash] = len(records_list)
                    records_list.append(record)

            metrics["tickers_processed"] += 1

        if records_list:
            df = pd.DataFrame(records_list)
            # Same story attached to several tickers: flag it (counted once per ticker, never silently)
            df["story_key"] = df["headline"].str.lower().str.replace(r"[^a-z0-9 ]", "", regex=True) \
                .str.replace(r"\s+", " ", regex=True).str.strip() \
                .map(lambda h: hashlib.sha256(h.encode("utf-8")).hexdigest()[:16])
            df["story_ticker_count"] = df.groupby("story_key")["ticker"].transform("nunique")
            df["is_multi_ticker"] = df["story_ticker_count"] > 1
            df.sort_values(by=["ticker", "publication_timestamp_utc"], inplace=True)
            metrics["silver_records"] = len(df)
            metrics["link_status"] = df["link_status"].value_counts().to_dict()

            silver_out = self.silver_dir / "silver_financial_news.parquet"
            df.to_parquet(silver_out, engine="pyarrow", index=False)
            self.logger.info(f"Saved cleaned financial news -> {silver_out.name} ({len(df)} records)")
            return df, metrics

        return pd.DataFrame(), metrics

    def run_all(self) -> Dict:
        """Executes full cleaning pipeline across all sources."""
        self.logger.info("=" * 60)
        self.logger.info("STARTING PHASE 3 SILVER LAYER ETL & POINT-IN-TIME ALIGNMENT")
        self.logger.info("=" * 60)

        _, price_metrics = self.process_market_prices()
        sec_df, sec_metrics = self.process_sec_filings()
        if not sec_df.empty:
            from alpha_engine.engineering.sec_silver import SecDocumentSilverBuilder
            _, _, sec_metrics["documents"] = SecDocumentSilverBuilder(self.config).build(sec_df)
        _, news_metrics = self.process_financial_news()

        summary = {
            "market_prices": price_metrics,
            "sec_filings": sec_metrics,
            "financial_news": news_metrics,
            "earnings_transcripts": {
                "bronze_records": 0,
                "silver_records": 0,
                "status": "UNAVAILABLE / RESTRICTED (Commercial transcripts paywalled; 8-K disclosures in sec_filings)"
            },
            "reddit": {
                "bronze_records": 0,
                "silver_records": 0,
                "status": "GATED (OAuth credentials not supplied)"
            }
        }

        self.logger.info("Phase 3 Silver Processing Complete.")
        return summary
