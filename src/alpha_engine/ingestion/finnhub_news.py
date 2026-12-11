"""Finnhub company-news connector (free tier).

Endpoint: GET https://finnhub.io/api/v1/company-news?symbol=&from=&to=&token=
* Free tier: about one year of history, 60 calls/minute. A single call returns at most ~250 items,
  so a date window that comes back with >= SPLIT_AT items is split in half and re-queried until each
  window is under the cap (or is a single day; such days are reported as possibly truncated, never filled).
* Every item has a precise UNIX timestamp, so the 09:30 ET point-in-time rule applies at second precision.
* Records go to append-only Bronze: bronze/financial_news/<TICKER>_finnhub_news.<stamp>.json.
  Silver picks them up with the other *_news snapshots and de-duplicates across sources.
* The API key is read from FINNHUB_API_KEY in .env and is never written to Bronze, logs or manifests.
"""

import hashlib
import json
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import requests

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.bronze_io import list_versions, write_json_snapshot
from alpha_engine.utils.logging import setup_logger

API_URL = "https://finnhub.io/api/v1/company-news"
SOURCE = "Finnhub_Company_News"
LICENCE = ("Finnhub.io free API (https://finnhub.io/terms-of-service): headlines and links used for "
           "non-commercial academic research; not redistributed. Publisher shown per item.")
SPLIT_AT = 200          # below the ~250-item response cap, so a full window is never silently truncated
MIN_INTERVAL = 1.1      # seconds between calls (~55/min, under the 60/min free limit)
# Finnhub symbols differ from Yahoo-style tickers for share classes
SYMBOL_MAP = {"BRK-B": "BRK.B"}


def _load_key() -> str:
    key = os.environ.get("FINNHUB_API_KEY", "").strip()
    if not key:
        try:
            from dotenv import dotenv_values
            root = Path(__file__).resolve().parents[3]
            key = (dotenv_values(root / ".env").get("FINNHUB_API_KEY") or "").strip()
        except Exception:  # noqa: BLE001
            key = ""
    return key


def split_window(start: date, end: date) -> Tuple[Tuple[date, date], Tuple[date, date]]:
    mid = start + (end - start) // 2
    return (start, mid), (mid + timedelta(days=1), end)


def to_record(ticker: str, item: Dict, retrieval: str) -> Optional[Dict]:
    """One Finnhub item -> Bronze news record (same shape as the RSS records). None if unusable."""
    headline = (item.get("headline") or "").strip()
    ts = item.get("datetime")
    if not headline or not isinstance(ts, (int, float)) or ts <= 0:
        return None
    pub = datetime.fromtimestamp(int(ts), timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    publisher = (item.get("source") or "").strip() or None
    return {
        "source": SOURCE,
        "ticker": ticker,
        "headline": headline,
        "publisher": publisher,
        "publisher_note": None if publisher else "not provided by Finnhub",
        "publication_timestamp": pub,
        "publication_raw": str(int(ts)),
        "timestamp_policy": "unix seconds (UTC) from Finnhub",
        "document_url": item.get("url") or None,
        "summary": (item.get("summary") or "").strip() or None,
        "finnhub_id": item.get("id"),
        "finnhub_category": item.get("category"),
        "finnhub_related": item.get("related"),
        "retrieval_timestamp": retrieval,
        "content_hash": hashlib.sha256(f"{ticker}:{pub}:{headline}".encode("utf-8")).hexdigest(),
        "licence": LICENCE,
        "is_authentic": True,
    }


class FinnhubNewsIngestor:
    def __init__(self, config: Optional[AppConfig] = None, api_key: Optional[str] = None,
                 session: Optional[requests.Session] = None, sleep: Callable[[float], None] = time.sleep):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("finnhub_news", config=self.config)
        self.bronze_dir = self.config.storage.bronze_path / "financial_news"
        self.bronze_dir.mkdir(parents=True, exist_ok=True)
        self.key = api_key if api_key is not None else _load_key()
        self.http = session or requests.Session()
        self._sleep = sleep
        self._last = 0.0
        self.calls = 0

    def has_key(self) -> bool:
        return bool(self.key)

    # ---- HTTP -------------------------------------------------------------------------------
    def _get(self, symbol: str, start: date, end: date) -> List[Dict]:
        params = {"symbol": symbol, "from": start.isoformat(), "to": end.isoformat(), "token": self.key}
        for attempt in range(6):
            wait = MIN_INTERVAL - (time.monotonic() - self._last)
            if wait > 0:
                self._sleep(wait)
            self._last = time.monotonic()
            self.calls += 1
            try:
                r = self.http.get(API_URL, params=params, timeout=30)
            except requests.RequestException as e:
                # never log the URL: it carries the token
                self.logger.warning(f"{symbol} {start}..{end}: network error ({type(e).__name__}); retry {attempt + 1}")
                self._sleep(min(60, 5 * 2 ** attempt))
                continue
            if r.status_code == 429:
                self._sleep(61)
                continue
            if r.status_code in (401, 403):
                raise PermissionError(f"Finnhub rejected the API key (HTTP {r.status_code})")
            if r.status_code >= 500:
                self._sleep(min(60, 5 * 2 ** attempt))
                continue
            r.raise_for_status()
            data = r.json()
            if not isinstance(data, list):
                raise ValueError(f"unexpected Finnhub response for {symbol}: {str(data)[:120]}")
            return data
        raise ConnectionError(f"Finnhub request failed repeatedly for {symbol} {start}..{end}")

    def fetch_range(self, ticker: str, start: date, end: date) -> Tuple[List[Dict], List[str]]:
        """All items for [start, end]; windows at the cap are split. Returns (items, truncated_days)."""
        symbol = SYMBOL_MAP.get(ticker, ticker)
        items: Dict[object, Dict] = {}
        truncated: List[str] = []
        stack = [(start, end)]
        while stack:
            a, b = stack.pop()
            got = self._get(symbol, a, b)
            if len(got) >= SPLIT_AT and a < b:
                left, right = split_window(a, b)
                stack.extend([right, left])
                continue
            if len(got) >= SPLIT_AT:
                truncated.append(a.isoformat())
            for it in got:
                key = it.get("id") or (it.get("datetime"), it.get("headline"))
                items[key] = it
        return list(items.values()), sorted(truncated)

    # ---- ingestion --------------------------------------------------------------------------
    def ingest(self, tickers: List[str], start: date, end: date, mode: str) -> Dict[str, Dict]:
        if not self.has_key():
            raise PermissionError("FINNHUB_API_KEY not configured")
        out: Dict[str, Dict] = {}
        for t in tickers:
            t = t.upper()
            retrieval = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            calls0 = self.calls
            raw, truncated = self.fetch_range(t, start, end)
            recs = [r for r in (to_record(t, it, retrieval) for it in raw) if r]
            recs.sort(key=lambda r: r["publication_timestamp"])
            path = write_json_snapshot(self.bronze_dir, f"{t}_finnhub_news", {
                "ticker": t, "source": SOURCE, "mode": mode, "licence": LICENCE,
                "query_from": start.isoformat(), "query_to": end.isoformat(),
                "retrieval_timestamp": retrieval, "record_count": len(recs),
                "possibly_truncated_days": truncated, "news": recs,
            })
            out[t] = {"records": len(recs), "calls": self.calls - calls0, "file": path.name,
                      "first": recs[0]["publication_timestamp"][:10] if recs else None,
                      "last": recs[-1]["publication_timestamp"][:10] if recs else None,
                      "possibly_truncated_days": truncated}
            self.logger.info(f"Finnhub {t}: {out[t]}")
        return out

    def backfilled_tickers(self) -> set:
        done = set()
        for p in list_versions(self.bronze_dir, "_finnhub_news.json"):
            try:
                if json.loads(p.read_text(encoding="utf-8")).get("mode") == "backfill":
                    done.add(p.name.split("_finnhub_news")[0])
            except Exception:  # noqa: BLE001
                continue
        return done

    def backfill(self, tickers: List[str], days: int = 400) -> Dict[str, Dict]:
        """One-time pull of the full free-tier history. Resumable: tickers already backfilled are skipped."""
        end = date.fromisoformat(self.config.universe.extended_period.end_date)
        start = end - timedelta(days=days)
        done = self.backfilled_tickers()
        todo = [t for t in tickers if t.upper() not in done]
        self.logger.info(f"Finnhub backfill {start}..{end}: {len(todo)} tickers to fetch, {len(done)} already done")
        return self.ingest(todo, start, end, "backfill")

    def daily(self, tickers: List[str], days: int = 7) -> Dict[str, Dict]:
        """Recent window for the daily update; overlaps with earlier pulls are de-duplicated in Silver."""
        end = date.fromisoformat(self.config.universe.extended_period.end_date)
        return self.ingest(tickers, end - timedelta(days=days), end, "daily")
