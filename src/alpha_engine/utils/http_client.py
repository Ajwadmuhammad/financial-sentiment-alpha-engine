"""HTTP client with a request ledger, raw-response cache and retry/backoff (SRS FR-06, §3.4).

* Every attempt is appended to a JSON-Lines ledger (url, status, attempt, error, cache key).
* Successful responses can be cached on disk (gzip, content-addressed), so an interrupted
  ingestion resumes without repeating calls.
* Transient failures (connection errors, 429, 5xx) are retried with exponential backoff,
  honouring ``Retry-After``. Permanent failures (other 4xx) are recorded and not retried.
"""

import gzip
import hashlib
import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional

import requests

from alpha_engine.utils.rate_limiter import RateLimiter

RETRYABLE_STATUS = {429, 500, 502, 503, 504}


@dataclass
class HttpResult:
    url: str
    status: Optional[int]
    content: bytes
    from_cache: bool
    ok: bool
    error: Optional[str] = None

    def json(self):
        return json.loads(self.content.decode("utf-8"))

    def text(self, encoding: str = "utf-8") -> str:
        return self.content.decode(encoding, errors="replace")


def cache_key(url: str, params: Optional[Dict] = None) -> str:
    p = json.dumps(params or {}, sort_keys=True)
    return hashlib.sha256(f"{url}|{p}".encode("utf-8")).hexdigest()


class LedgeredHttpClient:
    def __init__(
        self,
        ledger_path: Path,
        cache_dir: Optional[Path] = None,
        rate_limiter: Optional[RateLimiter] = None,
        max_retries: int = 4,
        backoff_base: float = 1.0,
        timeout: float = 30.0,
        session: Optional[requests.Session] = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.ledger_path = Path(ledger_path)
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_dir = Path(cache_dir) if cache_dir else None
        if self.cache_dir:
            self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.rate_limiter = rate_limiter
        self.max_retries = max_retries
        self.backoff_base = backoff_base
        self.timeout = timeout
        self.session = session or requests.Session()
        self.sleep = sleep
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ cache
    def _cache_file(self, key: str) -> Optional[Path]:
        if not self.cache_dir:
            return None
        return self.cache_dir / key[:2] / f"{key}.gz"

    def cached(self, url: str, params: Optional[Dict] = None) -> Optional[bytes]:
        f = self._cache_file(cache_key(url, params))
        if f and f.exists():
            with gzip.open(f, "rb") as fh:
                return fh.read()
        return None

    def _store(self, key: str, content: bytes) -> None:
        f = self._cache_file(key)
        if not f:
            return
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".partial")
        with gzip.open(tmp, "wb") as fh:
            fh.write(content)
        tmp.replace(f)

    # ----------------------------------------------------------------- ledger
    def _log(self, **entry) -> None:
        entry["ts_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        line = json.dumps(entry, ensure_ascii=False)
        with self._lock, open(self.ledger_path, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def failed_requests(self, source: Optional[str] = None) -> List[Dict]:
        """Requests whose most recent ledger entry is a failure (candidates for resume)."""
        if not self.ledger_path.exists():
            return []
        last: Dict[str, Dict] = {}
        with open(self.ledger_path, "r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if source and e.get("source") != source:
                    continue
                last[e["cache_key"]] = e
        return [e for e in last.values() if not e.get("ok")]

    # -------------------------------------------------------------------- get
    def get(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None,
        params: Optional[Dict] = None,
        use_cache: bool = True,
        source: str = "",
    ) -> HttpResult:
        key = cache_key(url, params)
        if use_cache:
            hit = self.cached(url, params)
            if hit is not None:
                self._log(source=source, url=url, params=params, cache_key=key, status=200,
                          attempt=0, ok=True, from_cache=True, bytes=len(hit), error=None)
                return HttpResult(url, 200, hit, True, True)

        last_error: Optional[str] = None
        status: Optional[int] = None
        for attempt in range(1, self.max_retries + 2):
            if self.rate_limiter:
                self.rate_limiter.acquire()
            retry_after = None
            try:
                resp = self.session.get(url, headers=headers, params=params, timeout=self.timeout)
                status = resp.status_code
                if status == 200:
                    content = resp.content
                    if use_cache:
                        self._store(key, content)
                    self._log(source=source, url=url, params=params, cache_key=key, status=status,
                              attempt=attempt, ok=True, from_cache=False, bytes=len(content), error=None)
                    return HttpResult(url, status, content, False, True)
                last_error = f"HTTP {status}"
                retry_after = resp.headers.get("Retry-After") if hasattr(resp, "headers") else None
                retryable = status in RETRYABLE_STATUS
            except requests.RequestException as e:
                last_error = f"{type(e).__name__}: {e}"
                retryable = True

            self._log(source=source, url=url, params=params, cache_key=key, status=status,
                      attempt=attempt, ok=False, from_cache=False, bytes=0, error=last_error)
            if not retryable or attempt > self.max_retries:
                break
            delay = self.backoff_base * (2 ** (attempt - 1))
            if retry_after:
                try:
                    delay = max(delay, float(retry_after))
                except ValueError:
                    pass
            self.sleep(min(delay, 120.0))

        return HttpResult(url, status, b"", False, False, last_error)
