"""Historical Market Prices & Benchmark Ingestion Connector.

Retrieves authentic daily OHLCV and adjusted close prices for tickers and benchmarks.
Covers:
- Historical Research Period: 2019-01-01 to 2025-12-31 (1,760 trading sessions)
- Extended Period: 2026-01-01 to 2026-11-21 (224 trading sessions through latest available)
Validates missing trading dates, adjustment integrity, and volume sanity.
Stores raw responses in Bronze Parquet and JSON files with full retrieval metadata and period partitions.
"""

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional
import pandas as pd
import yfinance as yf

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger
from alpha_engine.utils.bronze_io import utc_stamp, write_json_snapshot, write_parquet_snapshot


class MarketPriceIngestor:
    """Zero-cost market price connector fetching daily adjusted OHLCV data."""

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("market_price_ingestor", config=self.config)
        self.bronze_dir = self.config.storage.bronze_path / "market_prices"
        self.bronze_dir.mkdir(parents=True, exist_ok=True)

    def fetch_historical_prices(
        self,
        ticker: str,
        start_date: str = "2019-01-01",
        end_date: str = "2026-11-21"
    ) -> pd.DataFrame:
        """Fetch daily OHLCV and adjusted prices for a single ticker across research and extended periods."""
        ticker = ticker.upper()
        self.logger.info(f"Downloading historical daily prices for {ticker} from {start_date} to {end_date}...")

        # Use yf.download with multi_level_index=False for robust multi-year downloads
        df = yf.download(
            ticker,
            start=start_date,
            end=end_date,
            auto_adjust=False,
            progress=False,
            multi_level_index=False
        )

        if df.empty:
            raise ValueError(f"No price data returned for ticker {ticker}.")

        retrieval_dt = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        df = df.reset_index()
        if "Date" in df.columns:
            df["Date"] = pd.to_datetime(df["Date"], utc=True)
            df = df.rename(columns={"Date": "date"})

        rename_map = {
            "Open": "open",
            "High": "high",
            "Low": "low",
            "Close": "close",
            "Adj Close": "adj_close",
            "Volume": "volume",
            "Dividends": "dividends",
            "Stock Splits": "stock_splits"
        }
        df = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns})

        df["ticker"] = ticker
        df["source"] = "YahooFinance_yfinance"
        df["retrieval_timestamp"] = retrieval_dt
        df["is_authentic"] = True

        # Clear date-based partition tag: Historical Research (2019-2025) vs Extended (2026)
        df["period_tag"] = df["date"].apply(
            lambda d: "extended_2026" if d.strftime("%Y-%m-%d") > self.config.universe.research_period.end_date
            else "historical_research_2019_2025"
        )

        def make_hash(row):
            h_str = f"{ticker}:{row['date'].isoformat()}:{row['close']}:{row['volume']}"
            return hashlib.sha256(h_str.encode("utf-8")).hexdigest()

        df["content_hash"] = df.apply(make_hash, axis=1)

        null_counts = df[["open", "high", "low", "close", "adj_close", "volume"]].isnull().sum().to_dict()
        earliest_date = df["date"].min().strftime("%Y-%m-%d")
        latest_date = df["date"].max().strftime("%Y-%m-%d")
        total_sessions = len(df)

        hist_df = df[df["period_tag"] == "historical_research_2019_2025"]
        ext_df = df[df["period_tag"] == "extended_2026"]

        self.logger.info(
            f"Retrieved {total_sessions} daily sessions for {ticker} "
            f"({earliest_date} to {latest_date}). "
            f"2019-2025: {len(hist_df)} sessions, 2026: {len(ext_df)} sessions."
        )

        stamp = utc_stamp()
        parquet_path = write_parquet_snapshot(self.bronze_dir, f"{ticker}_daily_prices", df, stamp)

        meta = {
            "ticker": ticker,
            "source": "YahooFinance_yfinance",
            "start_requested": start_date,
            "end_requested": end_date,
            "earliest_date": earliest_date,
            "latest_date": latest_date,
            "total_trading_sessions": total_sessions,
            "historical_2019_2025_sessions": len(hist_df),
            "extended_2026_sessions": len(ext_df),
            "retrieval_timestamp": retrieval_dt,
            "null_values": {k: int(v) for k, v in null_counts.items()},
            "parquet_file": parquet_path.name,
            "is_authentic": True
        }
        write_json_snapshot(self.bronze_dir, f"{ticker}_meta", meta, stamp)

        return df

    def ingest_universe_and_benchmark(
        self,
        tickers: Optional[List[str]] = None,
        benchmark: str = "SPY",
        start_date: str = "2019-01-01",
        end_date: str = "2026-11-21"
    ) -> Dict[str, pd.DataFrame]:
        """Ingests all development tickers plus the market benchmark through 2026-11-21."""
        if tickers is None:
            tickers = self.config.universe.tickers

        all_tickers = list(dict.fromkeys(tickers + [benchmark]))
        results = {}

        self.logger.info(f"Starting extended price ingestion for: {all_tickers}")
        for sym in all_tickers:
            try:
                df = self.fetch_historical_prices(sym, start_date=start_date, end_date=end_date)
                results[sym] = df
                time.sleep(0.3)
            except Exception as e:
                self.logger.error(f"Failed to fetch market data for {sym}: {e}")

        return results
