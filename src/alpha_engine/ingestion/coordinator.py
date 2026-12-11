"""Ingestion Coordinator & Ingestion Pipeline Orchestrator.

All ingestors write append-only Bronze snapshots, so a coordinator run never overwrites
previously collected raw data. Date windows come from the configuration
(research period 2019-2025 plus the separately tagged extended period).
Every source is reported with a status, including unavailable ones (SRS §6, criterion 1).
"""

from datetime import date, timedelta
from typing import Dict, List, Optional

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger
from alpha_engine.ingestion.market_prices import MarketPriceIngestor
from alpha_engine.ingestion.financial_news import FinancialNewsIngestor
from alpha_engine.ingestion.reddit_discourse import RedditIngestor


class IngestionCoordinator:
    """Orchestrates multi-source ingestion into the Bronze lakehouse."""

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("ingestion_coordinator", config=self.config)
        self.sec_ingestor = None  # created lazily: needs SEC_USER_AGENT
        self.price_ingestor = MarketPriceIngestor(self.config)
        self.news_ingestor = FinancialNewsIngestor(self.config)
        self.reddit_ingestor = RedditIngestor(self.config)

    def run_development_ingestion(
        self,
        tickers: Optional[List[str]] = None,
        sources: Optional[List[str]] = None,
    ) -> Dict:
        """Runs ingestion for the configured universe and windows.

        Args:
            tickers: defaults to the configured universe.
            sources: subset of {"prices", "sec", "news", "reddit", "factors"}; defaults to all.
        """
        tickers = tickers or self.config.universe.tickers
        sources = set(sources or ["prices", "sec", "news", "reddit", "factors"])
        research = self.config.universe.research_period
        extended = self.config.universe.extended_period
        start_year = int(research.start_date[:4])
        end_year = int(extended.end_date[:4])
        # yfinance treats `end` as exclusive
        price_end = (date.fromisoformat(extended.end_date) + timedelta(days=1)).isoformat()

        self.logger.info("=" * 60)
        self.logger.info(f"INGESTION FOR {len(tickers)} TICKERS {tickers}; sources={sorted(sources)}")
        self.logger.info(f"Research {research.start_date}..{research.end_date}; extended {extended.start_date}..{extended.end_date}")
        self.logger.info("=" * 60)

        results: Dict[str, Dict] = {"market_prices": {}, "sec_filings": {}, "financial_news": {}, "reddit": {}, "factors": {}}
        status: Dict[str, str] = {}

        if "prices" in sources:
            price_results = self.price_ingestor.ingest_universe_and_benchmark(
                tickers=tickers,
                benchmark=self.config.universe.benchmark,
                start_date=research.start_date,
                end_date=price_end,
            )
            for t, df in price_results.items():
                results["market_prices"][t] = len(df)
            status["market_prices"] = "ok" if price_results else "failed"

        if "sec" in sources:
            # Full uncapped filing index + documents (Phase 4R B1); append-only and resumable
            if self.sec_ingestor is None and not self.config.sec.user_agent:
                status["sec_filings"] = "unavailable: SEC_USER_AGENT not configured"
            else:
                if self.sec_ingestor is None:
                    from alpha_engine.ingestion.sec_documents import SecDocumentIngestor
                    self.sec_ingestor = SecDocumentIngestor(self.config)
                sec_out = self.sec_ingestor.run(tickers, download=True)
                results["sec_filings"] = sec_out
                failed = [t for t, v in sec_out.items() if "error" in v]
                status["sec_filings"] = "ok" if not failed else f"partial: failed for {failed}"

        if "factors" in sources:
            from alpha_engine.ingestion.factors import FamaFrenchIngestor
            ff = FamaFrenchIngestor(self.config)
            res = ff.ingest()
            results["factors"] = res
            status["factors"] = "ok" if all(not str(v).startswith("failed") for v in res.values()) else f"failed: {res}"

        if "news" in sources:
            try:
                news_data = self.news_ingestor.ingest_news_for_tickers(target_tickers=tickers)
                for t, items in news_data.items():
                    results["financial_news"][t] = len(items)
                status["financial_news"] = "ok"
            except Exception as e:
                self.logger.error(f"Error ingesting financial news: {e}")
                status["financial_news"] = f"failed: {e}"

        if "reddit" in sources:
            if not self.reddit_ingestor.has_credentials():
                status["reddit"] = "unavailable: REDDIT_CLIENT_ID / REDDIT_CLIENT_SECRET not configured"
            else:
                for ticker in tickers:
                    items = self.reddit_ingestor.ingest_subreddit_discussions(ticker, limit=20)
                    results["reddit"][ticker] = len(items)
                status["reddit"] = "ok"

        status["earnings_call_transcripts"] = (
            "unavailable: no permitted transcript source configured (SRS FR-02 blocked; "
            "8-K Item 2.02 press releases are collected separately as a labelled proxy)"
        )
        results["source_status"] = status

        self.logger.info("INGESTION SUMMARY:")
        for k, v in results.items():
            self.logger.info(f"  {k}: {v}")
        return results
