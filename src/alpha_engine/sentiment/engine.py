"""Gold Layer Financial Sentiment Processing Engine.

Processes Silver-layer financial texts (News and SEC filings):
- FinBERT classification (probabilities, label, confidence)
- Loughran-McDonald classification (positive, negative, uncertainty, litigious, constraining counts, sentiment score)
- Strict preservation of source, ticker, timestamps, actionable dates, and IDs
- Incremental and resumable: skips already-processed records
- Serializes results to Gold Parquet under <data_root>/gold/sentiment/
"""

import hashlib
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
import pandas as pd

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger
from alpha_engine.sentiment.loughran_mcdonald import LoughranMcDonaldClassifier
from alpha_engine.sentiment.finbert_model import FinBertClassifier


class SentimentProcessingEngine:
    """Orchestrates FinBERT and Loughran-McDonald scoring into Gold lakehouse."""

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("sentiment_engine", config=self.config)

        self.silver_dir = self.config.storage.silver_path
        self.gold_sentiment_dir = self.config.storage.gold_path / "sentiment"
        self.gold_sentiment_dir.mkdir(parents=True, exist_ok=True)

        self.lm_classifier = LoughranMcDonaldClassifier(self.config)
        self.finbert = FinBertClassifier(self.config, batch_size=8)

    def load_existing_gold_hashes(self) -> set:
        """Loads record_ids / hashes of already processed gold sentiment records to resume safely."""
        existing_file = self.gold_sentiment_dir / "gold_financial_sentiment.parquet"
        if existing_file.exists():
            try:
                df = pd.read_parquet(existing_file, columns=["record_id"])
                return set(df["record_id"].tolist())
            except Exception as e:
                self.logger.warning(f"Could not load existing gold hashes: {e}")
        return set()

    def process_records(
        self,
        max_news_records: Optional[int] = None,
        max_sec_records: Optional[int] = None
    ) -> Dict:
        """Runs sentiment scoring on Silver financial news and SEC filings."""
        self.logger.info("=" * 60)
        self.logger.info("STARTING PHASE 4 SENTIMENT ANALYSIS ENGINE")
        self.logger.info("=" * 60)

        existing_gold_hashes = self.load_existing_gold_hashes()
        self.logger.info(f"Existing Gold records detected: {len(existing_gold_hashes)}")

        gold_records: List[Dict] = []
        metrics = {
            "news_processed": 0,
            "news_skipped": 0,
            "sec_processed": 0,
            "sec_skipped": 0,
            "total_gold_records": 0,
            "duration_seconds": 0.0
        }

        t0 = time.time()
        processed_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S UTC")

        # ---------------------------------------------------------
        # 1. Process Financial News
        # ---------------------------------------------------------
        news_file = self.silver_dir / "silver_financial_news.parquet"
        if news_file.exists():
            df_news = pd.read_parquet(news_file)
            if max_news_records:
                df_news = df_news.head(max_news_records)

            self.logger.info(f"Loaded {len(df_news)} Silver news records for sentiment analysis.")

            # Filter for uncached records
            to_process = []
            for _, row in df_news.iterrows():
                rec_id = row.get("silver_hash")
                if rec_id in existing_gold_hashes:
                    metrics["news_skipped"] += 1
                else:
                    to_process.append(row)

            if to_process:
                headlines = [r["headline"] for r in to_process]
                finbert_results = self.finbert.classify_batch(headlines)

                for row, fb_res in zip(to_process, finbert_results):
                    headline = row["headline"]
                    lm_res = self.lm_classifier.classify_text(headline)

                    gold_records.append({
                        "record_id": row.get("silver_hash"),
                        "source": row.get("source"),
                        "ticker": row.get("ticker"),
                        "period_tag": row.get("period_tag"),
                        "published_at": row.get("publication_timestamp_utc"),
                        "actionable_date": row.get("actionable_trading_date"),
                        "text_snippet": headline[:200],
                        "finbert_positive": fb_res["finbert_positive"],
                        "finbert_negative": fb_res["finbert_negative"],
                        "finbert_neutral": fb_res["finbert_neutral"],
                        "finbert_label": fb_res["finbert_label"],
                        "finbert_confidence": fb_res["finbert_confidence"],
                        "lm_positive_count": lm_res["lm_positive_count"],
                        "lm_negative_count": lm_res["lm_negative_count"],
                        "lm_uncertainty_count": lm_res["lm_uncertainty_count"],
                        "lm_litigious_count": lm_res["lm_litigious_count"],
                        "lm_constraining_count": lm_res["lm_constraining_count"],
                        "lm_superfluous_count": None,  # Not present in official 1993-2025 dictionary
                        "lm_sentiment_score": lm_res["lm_sentiment_score"],
                        "model_name": "ProsusAI/finbert + LoughranMcDonald",
                        "model_version": "1.0",
                        "processed_at": processed_at
                    })
                    metrics["news_processed"] += 1

        # ---------------------------------------------------------
        # 2. Process SEC Filings
        # ---------------------------------------------------------
        sec_file = self.silver_dir / "silver_sec_filings.parquet"
        if sec_file.exists():
            df_sec = pd.read_parquet(sec_file)
            if max_sec_records:
                df_sec = df_sec.head(max_sec_records)

            self.logger.info(f"Loaded {len(df_sec)} Silver SEC filings for sentiment analysis.")

            to_process_sec = []
            for _, row in df_sec.iterrows():
                rec_id = row.get("silver_hash")
                if rec_id in existing_gold_hashes:
                    metrics["sec_skipped"] += 1
                else:
                    to_process_sec.append(row)

            if to_process_sec:
                # Text for SEC is synthesized from primary document description & form nature
                texts = [
                    f"{r.get('document_nature', '')}. Form {r.get('form', '')}: {r.get('primary_doc_description', '')}"
                    for r in to_process_sec
                ]
                finbert_sec_results = self.finbert.classify_batch(texts)

                for row, fb_res, text_str in zip(to_process_sec, finbert_sec_results, texts):
                    lm_res = self.lm_classifier.classify_text(text_str)

                    gold_records.append({
                        "record_id": row.get("silver_hash"),
                        "source": row.get("source"),
                        "ticker": row.get("ticker"),
                        "period_tag": row.get("period_tag"),
                        "published_at": row.get("acceptance_timestamp_utc"),
                        "actionable_date": row.get("actionable_trading_date"),
                        "text_snippet": text_str[:200],
                        "finbert_positive": fb_res["finbert_positive"],
                        "finbert_negative": fb_res["finbert_negative"],
                        "finbert_neutral": fb_res["finbert_neutral"],
                        "finbert_label": fb_res["finbert_label"],
                        "finbert_confidence": fb_res["finbert_confidence"],
                        "lm_positive_count": lm_res["lm_positive_count"],
                        "lm_negative_count": lm_res["lm_negative_count"],
                        "lm_uncertainty_count": lm_res["lm_uncertainty_count"],
                        "lm_litigious_count": lm_res["lm_litigious_count"],
                        "lm_constraining_count": lm_res["lm_constraining_count"],
                        "lm_superfluous_count": None,
                        "lm_sentiment_score": lm_res["lm_sentiment_score"],
                        "model_name": "ProsusAI/finbert + LoughranMcDonald",
                        "model_version": "1.0",
                        "processed_at": processed_at
                    })
                    metrics["sec_processed"] += 1

        # ---------------------------------------------------------
        # Save to Gold Parquet
        # ---------------------------------------------------------
        if gold_records:
            df_new = pd.DataFrame(gold_records)
            gold_file = self.gold_sentiment_dir / "gold_financial_sentiment.parquet"

            if gold_file.exists():
                df_existing = pd.read_parquet(gold_file)
                df_combined = pd.concat([df_existing, df_new], ignore_index=True)
                df_combined.drop_duplicates(subset=["record_id"], keep="last", inplace=True)
            else:
                df_combined = df_new

            df_combined.to_parquet(gold_file, engine="pyarrow", index=False)
            metrics["total_gold_records"] = len(df_combined)
            self.logger.info(f"Saved Gold Sentiment Dataset -> {gold_file.name} ({len(df_combined)} records)")

        metrics["duration_seconds"] = round(time.time() - t0, 2)
        self.logger.info(f"Phase 4 Processing Finished in {metrics['duration_seconds']}s: {metrics}")
        return metrics
