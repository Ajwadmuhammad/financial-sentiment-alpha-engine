"""Financial News Ingestion Connector.

Retrieves authentic financial headlines and articles mapped by ticker using two verified sources:
1. Direct Financial RSS Feeds (Yahoo Finance / Media Feeds) for authentic, publisher-attributed news.
2. The Ashraq Financial News Parquet Archive for historical news.

Preserves publication dates, publisher, headline, URL, and generates SHA-256 content hashes.
Stores records in Bronze lakehouse under bronze/financial_news/{ticker}_news.json.
"""

import hashlib
import json
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Dict, List, Optional
import duckdb

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger
from alpha_engine.utils.rate_limiter import RateLimiter
from alpha_engine.utils.bronze_io import utc_stamp, write_json_snapshot


class FinancialNewsIngestor:
    """Multi-source authentic financial news connector with ticker mapping."""

    RSS_FEED_URL = "https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"
    HF_PARQUET_URL = "https://huggingface.co/api/datasets/ashraq/financial-news/parquet/default/train/0.parquet"

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("financial_news_ingestor", config=self.config)
        self.bronze_dir = self.config.storage.bronze_path / "financial_news"
        self.bronze_dir.mkdir(parents=True, exist_ok=True)
        self.rate_limiter = RateLimiter(max_per_second=3.0)

    def fetch_rss_news_for_ticker(self, ticker: str) -> List[Dict]:
        """Fetches authentic financial news headlines from ticker-specific RSS feeds."""
        ticker = ticker.upper()
        url = self.RSS_FEED_URL.format(ticker=ticker)
        self.rate_limiter.acquire()
        retrieval_dt = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        records: List[Dict] = []
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                xml_content = resp.read()
                root = ET.fromstring(xml_content)
                items = root.findall("./channel/item")

                for item in items:
                    title_elem = item.find("title")
                    link_elem = item.find("link")
                    pub_elem = item.find("pubDate")
                    # Real publisher if the feed provides <source>; otherwise unknown (never invented)
                    src_elem = item.find("source")
                    publisher = src_elem.text.strip() if src_elem is not None and src_elem.text else None

                    title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""
                    link = link_elem.text.strip() if link_elem is not None and link_elem.text else ""
                    pub_date_raw = pub_elem.text.strip() if pub_elem is not None and pub_elem.text else ""

                    # Parse to standard ISO UTC timestamp
                    pub_iso = ""
                    if pub_date_raw:
                        try:
                            dt = parsedate_to_datetime(pub_date_raw)
                            pub_iso = dt.strftime("%Y-%m-%d %H:%M:%S UTC")
                        except Exception:
                            pub_iso = pub_date_raw

                    if not title:
                        continue

                    chash = hashlib.sha256(f"{ticker}:{pub_iso}:{title}".encode("utf-8")).hexdigest()

                    records.append({
                        "source": "Yahoo_Finance_RSS",
                        "ticker": ticker,
                        "headline": title,
                        "publisher": publisher,
                        "publisher_note": None if publisher else "not provided by RSS feed",
                        "publication_timestamp": pub_iso,
                        "publication_raw": pub_date_raw,
                        "document_url": link,
                        "retrieval_timestamp": retrieval_dt,
                        "content_hash": chash,
                        "is_authentic": True
                    })
        except Exception as e:
            self.logger.warning(f"Error fetching RSS news for {ticker}: {e}")

        return records

    def fetch_archive_news_all(self, tickers: List[str]) -> Dict[str, List[Dict]]:
        """Full pull from the Ashraq financial-news archive for all tickers in ONE scan.

        No row limit (the pre-4R version kept only the newest 50 rows per ticker). Restricted to
        the configured research + extended windows. The archive records publication DATES only,
        and its newest record is 2020-06-04; coverage gaps are reported, never filled.
        """
        tickers = [t.upper() for t in tickers]
        # The archive uses the symbol in force at publication (e.g. FB for META, BRK.B for BRK-B)
        from alpha_engine.engineering.entity_mapper import load_universe
        uni = load_universe()
        sym_to_ticker = {}
        for t in tickers:
            e = uni.get(t)
            for s in {t, t.replace("-", "."), ((e.ticker_2019 if e else None) or t).upper()}:
                sym_to_ticker[s] = t
        start = self.config.universe.research_period.start_date
        end = self.config.universe.extended_period.end_date
        retrieval_dt = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out: Dict[str, List[Dict]] = {t: [] for t in tickers}
        con = duckdb.connect()
        try:
            con.execute(f"SET threads={self.config.hardware.max_worker_threads}")
            df = con.execute(
                f"SELECT stock, headline, publisher, date, url FROM read_parquet('{self.HF_PARQUET_URL}') "
                "WHERE stock IN (SELECT unnest(?::VARCHAR[])) AND date >= ? AND date <= ? "
                "ORDER BY stock, date",
                [sorted(sym_to_ticker), start, end + " 23:59:59"],
            ).df()
        except Exception as e:
            self.logger.warning(f"Error fetching archive news: {e}")
            return out
        finally:
            con.close()
        for row in df.itertuples(index=False):
            ticker, headline, pub_date = sym_to_ticker[str(row.stock)], str(row.headline), str(row.date)
            out[ticker].append({
                "source": "Ashraq_Financial_News_Archive",
                "ticker": ticker,
                "headline": headline,
                "publisher": None if row.publisher is None else str(row.publisher),
                "publication_timestamp": pub_date,
                "publication_raw": pub_date,
                "timestamp_precision_note": "archive records publication date only",
                "document_url": None if row.url is None else str(row.url),
                "retrieval_timestamp": retrieval_dt,
                "content_hash": hashlib.sha256(f"{ticker}:{pub_date}:{headline}".encode("utf-8")).hexdigest(),
                "is_authentic": True,
            })
        self.logger.info("Archive rows by ticker: " + str({t: len(v) for t, v in out.items()}))
        return out

    def ingest_news_for_tickers(
        self,
        target_tickers: Optional[List[str]] = None,
        include_rss: bool = True,
        include_archive: bool = True,
    ) -> Dict[str, List[Dict]]:
        """Combines authentic RSS and historical news for target tickers and saves to Bronze."""
        if target_tickers is None:
            target_tickers = self.config.universe.tickers

        results: Dict[str, List[Dict]] = {}
        retrieval_dt = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        archive = self.fetch_archive_news_all(target_tickers) if include_archive else {}
        for ticker in target_tickers:
            ticker = ticker.upper()
            self.logger.info(f"Ingesting authentic news for {ticker}...")

            # Combine live RSS (recent items only) and the historical archive
            rss_news = self.fetch_rss_news_for_ticker(ticker) if include_rss else []
            arch_news = archive.get(ticker, [])

            all_news = rss_news + arch_news
            results[ticker] = all_news

            # Append-only Bronze: new timestamped snapshot, never overwrite earlier pulls
            out_file = write_json_snapshot(self.bronze_dir, f"{ticker}_news", {
                "ticker": ticker,
                "retrieval_timestamp": retrieval_dt,
                "record_count": len(all_news),
                "news": all_news
            })

            self.logger.info(f"Saved {len(all_news)} authentic news records for {ticker} -> {out_file.name}")

        return results
