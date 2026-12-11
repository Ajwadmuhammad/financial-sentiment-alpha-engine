"""Extended and incremental market price ingestion.

Downloads daily OHLCV and adjusted prices from 2019-01-01 through 2026-11-21.
Separates:
- Historical Research Period: 2019-01-01 to 2025-12-31
- Extended / Recent Period: 2026-01-01 to 2026-11-21
Preserves Bronze storage with clear partition tags.
"""

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional
import pandas as pd
import yfinance as yf

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger
from alpha_engine.utils.bronze_io import utc_stamp, write_json_snapshot, write_parquet_snapshot


class ExtendedMarketPriceIngestor:
    """Historical and extended daily market price ingestor."""

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("extended_market_price_ingestor", config=self.config)
        self.bronze_dir = self.config.storage.bronze_path / "market_prices"
        self.bronze_dir.mkdir(parents=True, exist_ok=True)

    def fetch_full_history(
        self,
        ticker: str,
        start_date: str = "2019-01-01",
        end_date: str = "2026-11-21"
    ) -> pd.DataFrame:
        """Downloads full continuous daily series up to the current date (2026-11-21)."""
        ticker = ticker.upper()
        self.logger.info(f"Fetching complete daily price series for {ticker} ({start_date} to {end_date})...")

        t = yf.Ticker(ticker)
        df = t.history(start=start_date, end=end_date, auto_adjust=False)

        if df.empty:
            raise ValueError(f"No price data returned for {ticker}.")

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

        # Tag period partitions: 'historical_research_2019_2025' vs 'extended_2026'
        df["period_tag"] = df["date"].apply(
            lambda d: "extended_2026" if d.strftime("%Y-%m-%d") > self.config.universe.research_period.end_date
            else "historical_research_2019_2025"
        )

        def make_hash(row):
            h_str = f"{ticker}:{row['date'].isoformat()}:{row['close']}:{row['volume']}"
            return hashlib.sha256(h_str.encode("utf-8")).hexdigest()

        df["content_hash"] = df.apply(make_hash, axis=1)

        # Save unified bronze parquet
        stamp = utc_stamp()
        parquet_path = write_parquet_snapshot(self.bronze_dir, f"{ticker}_daily_prices", df, stamp)

        # Summary statistics
        hist_df = df[df["period_tag"] == "historical_research_2019_2025"]
        ext_df = df[df["period_tag"] == "extended_2026"]

        meta = {
            "ticker": ticker,
            "source": "YahooFinance_yfinance",
            "start_requested": start_date,
            "end_requested": end_date,
            "earliest_date": df["date"].min().strftime("%Y-%m-%d"),
            "latest_date": df["date"].max().strftime("%Y-%m-%d"),
            "total_trading_sessions": len(df),
            "historical_2019_2025_sessions": len(hist_df),
            "extended_2026_sessions": len(ext_df),
            "retrieval_timestamp": retrieval_dt,
            "parquet_file": parquet_path.name,
            "is_authentic": True
        }
        write_json_snapshot(self.bronze_dir, f"{ticker}_meta", meta, stamp)

        self.logger.info(
            f"{ticker} ingestion complete: {len(df)} total sessions "
            f"({len(hist_df)} in 2019-2025, {len(ext_df)} in 2026). Latest: {meta['latest_date']}"
        )
        return df

    def run_all(self, tickers: Optional[List[str]] = None, benchmark: str = "SPY") -> Dict[str, pd.DataFrame]:
        if tickers is None:
            tickers = self.config.universe.tickers
        all_syms = list(dict.fromkeys(tickers + [benchmark]))
        results = {}
        for sym in all_syms:
            try:
                results[sym] = self.fetch_full_history(sym)
            except Exception as e:
                self.logger.error(f"Failed to fetch extended prices for {sym}: {e}")
        return results
