"""Reddit Financial Discussion Ingestion Connector.

Connects to Reddit via the official OAuth2 API or public feeds.
Preserves post IDs, created_utc timestamps, subreddit, score, num_comments, and text.
Adheres strictly to zero-budget and API compliance policies.
Gracefully reports when credentials are not configured or when historical limits apply.
"""

import hashlib
import json
import os
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
import requests

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger
from alpha_engine.utils.rate_limiter import RateLimiter
from alpha_engine.utils.bronze_io import write_json_snapshot


class RedditIngestor:
    """Official Reddit API connector preserving discourse timestamps and metadata."""

    OAUTH_TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
    OAUTH_API_BASE = "https://oauth.reddit.com"

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("reddit_ingestor", config=self.config)
        self.bronze_dir = self.config.storage.bronze_path / "reddit"
        self.bronze_dir.mkdir(parents=True, exist_ok=True)
        self.rate_limiter = RateLimiter(max_per_second=1.0) # Reddit free tier: 60-100 req/min

        self.client_id = os.getenv("REDDIT_CLIENT_ID")
        self.client_secret = os.getenv("REDDIT_CLIENT_SECRET")
        self.user_agent = os.getenv("REDDIT_USER_AGENT", "AlphaEngineResearch/1.0 by researcher")
        self._access_token: Optional[str] = None
        self._token_expiry: float = 0.0

    def has_credentials(self) -> bool:
        """Checks if Reddit OAuth credentials are provided via environment variables."""
        return bool(self.client_id and self.client_secret)

    def _authenticate(self) -> bool:
        """Requests OAuth2 application-only bearer token."""
        if not self.has_credentials():
            self.logger.warning(
                "REDDIT_CLIENT_ID or REDDIT_CLIENT_SECRET not set. "
                "Reddit ingestion requires registered Reddit API app credentials."
            )
            return False

        if self._access_token and time.time() < self._token_expiry:
            return True

        try:
            auth = requests.auth.HTTPBasicAuth(self.client_id, self.client_secret)
            data = {"grant_type": "client_credentials"}
            headers = {"User-Agent": self.user_agent}
            resp = requests.post(self.OAUTH_TOKEN_URL, auth=auth, data=data, headers=headers, timeout=10)
            if resp.status_code == 200:
                t_json = resp.json()
                self._access_token = t_json["access_token"]
                self._token_expiry = time.time() + t_json.get("expires_in", 3600) - 60
                self.logger.info("Successfully authenticated with Reddit OAuth2 API.")
                return True
            else:
                self.logger.error(f"Reddit OAuth authentication failed: HTTP {resp.status_code}")
                return False
        except Exception as e:
            self.logger.error(f"Reddit OAuth authentication exception: {e}")
            return False

    def ingest_subreddit_discussions(
        self,
        ticker: str,
        subreddits: Optional[List[str]] = None,
        limit: int = 50
    ) -> List[Dict]:
        """Queries Reddit for discussions mentioning the ticker."""
        if not self._authenticate():
            self.logger.info(
                f"Skipping live Reddit API query for {ticker} (OAuth credentials not configured). "
                "Classified as FREE WITH LIMITATIONS in feasibility report."
            )
            return []

        if subreddits is None:
            subreddits = ["stocks", "wallstreetbets", "investing"]

        ticker = ticker.upper()
        records: List[Dict] = []
        retrieval_dt = datetime.utcnow().isoformat() + "Z"

        headers = {
            "Authorization": f"bearer {self._access_token}",
            "User-Agent": self.user_agent
        }

        for sub in subreddits:
            try:
                self.rate_limiter.acquire()
                url = f"{self.OAUTH_API_BASE}/r/{sub}/search"
                params = {"q": ticker, "restrict_sr": 1, "sort": "relevance", "limit": limit}
                resp = requests.get(url, headers=headers, params=params, timeout=10)
                if resp.status_code == 200:
                    data = resp.json()
                    children = data.get("data", {}).get("children", [])
                    for child in children:
                        pdata = child.get("data", {})
                        post_id = pdata.get("id")
                        title = pdata.get("title", "")
                        selftext = pdata.get("selftext", "")
                        created_utc = pdata.get("created_utc")
                        score = pdata.get("score", 0)
                        num_comments = pdata.get("num_comments", 0)
                        url_post = pdata.get("url", "")

                        dt_iso = datetime.utcfromtimestamp(created_utc).isoformat() + "Z" if created_utc else ""
                        chash = hashlib.sha256(f"{post_id}:{created_utc}:{title}".encode("utf-8")).hexdigest()

                        records.append({
                            "source": "Reddit_API",
                            "ticker": ticker,
                            "post_id": post_id,
                            "subreddit": sub,
                            "title": title,
                            "body_text": selftext,
                            "created_utc_timestamp": dt_iso,
                            "created_utc_raw": created_utc,
                            "score": score,
                            "num_comments": num_comments,
                            "document_url": url_post,
                            "retrieval_timestamp": retrieval_dt,
                            "content_hash": chash,
                            "is_authentic": True
                        })
            except Exception as e:
                self.logger.warning(f"Error querying Reddit r/{sub} for {ticker}: {e}")

        if records:
            out_file = write_json_snapshot(self.bronze_dir, f"{ticker}_reddit", {
                "ticker": ticker,
                "retrieval_timestamp": retrieval_dt,
                "record_count": len(records),
                "discussions": records
            })
            self.logger.info(f"Ingested {len(records)} Reddit discussions for {ticker} -> {out_file.name}")

        return records
