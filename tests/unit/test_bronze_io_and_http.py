"""Phase 4R tests: append-only Bronze snapshots and the ledgered HTTP client (SRS FR-06, FR-07)."""

import json

import pandas as pd
import pytest
import requests

from alpha_engine.utils.bronze_io import (
    list_versions,
    snapshot_path,
    write_json_snapshot,
    write_parquet_snapshot,
)
from alpha_engine.utils.http_client import LedgeredHttpClient


# ------------------------------------------------------------------ bronze_io
def test_snapshot_never_overwrites(tmp_path):
    p = write_json_snapshot(tmp_path, "AAPL_news", {"a": 1}, stamp="20261126T100000Z")
    assert p.name == "AAPL_news.20261126T100000Z.json"
    with pytest.raises(FileExistsError):
        write_json_snapshot(tmp_path, "AAPL_news", {"a": 2}, stamp="20261126T100000Z")
    assert json.loads(p.read_text(encoding="utf-8")) == {"a": 1}


def test_snapshot_rejects_bad_stamp(tmp_path):
    with pytest.raises(ValueError):
        snapshot_path(tmp_path, "AAPL_news", "json", stamp="latest")


def test_list_versions_orders_legacy_first_then_by_stamp(tmp_path):
    (tmp_path / "AAPL_news.json").write_text("{}", encoding="utf-8")
    write_json_snapshot(tmp_path, "AAPL_news", {}, stamp="20261201T000000Z")
    write_json_snapshot(tmp_path, "AAPL_news", {}, stamp="20261126T000000Z")
    (tmp_path / "AAPL_meta.json").write_text("{}", encoding="utf-8")  # other stem: excluded
    (tmp_path / "AAPL_news.20261127T000000Z.json.partial").write_text("{}", encoding="utf-8")
    names = [p.name for p in list_versions(tmp_path, "_news.json")]
    assert names == ["AAPL_news.json", "AAPL_news.20261126T000000Z.json", "AAPL_news.20261201T000000Z.json"]


def test_parquet_snapshot_roundtrip(tmp_path):
    df = pd.DataFrame({"x": [1, 2]})
    p = write_parquet_snapshot(tmp_path, "SPY_daily_prices", df, stamp="20261126T000000Z")
    assert pd.read_parquet(p).equals(df)
    assert list_versions(tmp_path, "_daily_prices.parquet") == [p]


# ---------------------------------------------------------------- http client
class _Resp:
    def __init__(self, status, content=b"", headers=None):
        self.status_code = status
        self.content = content
        self.headers = headers or {}


class _FakeSession:
    def __init__(self, script):
        self.script = list(script)
        self.calls = 0

    def get(self, url, headers=None, params=None, timeout=None):
        self.calls += 1
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def _client(tmp_path, script, cache=True):
    sess = _FakeSession(script)
    c = LedgeredHttpClient(tmp_path / "ledger.jsonl", tmp_path / "cache" if cache else None,
                           max_retries=3, backoff_base=0.01, session=sess, sleep=lambda s: None)
    return c, sess


def test_retry_then_success_and_cache_hit(tmp_path):
    c, sess = _client(tmp_path, [_Resp(503), requests.ConnectionError("boom"), _Resp(200, b"OK")])
    r = c.get("https://example.test/a", source="t")
    assert r.ok and r.content == b"OK" and not r.from_cache and sess.calls == 3
    r2 = c.get("https://example.test/a", source="t")
    assert r2.ok and r2.from_cache and sess.calls == 3  # no new network call
    entries = [json.loads(line) for line in (tmp_path / "ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [e["ok"] for e in entries] == [False, False, True, True]
    assert c.failed_requests() == []


def test_permanent_error_not_retried_and_listed_as_failed(tmp_path):
    c, sess = _client(tmp_path, [_Resp(404)])
    r = c.get("https://example.test/missing", source="t")
    assert not r.ok and r.status == 404 and sess.calls == 1
    failed = c.failed_requests(source="t")
    assert len(failed) == 1 and failed[0]["url"].endswith("/missing")


def test_retries_exhausted(tmp_path):
    c, sess = _client(tmp_path, [_Resp(429)] * 4)
    r = c.get("https://example.test/busy")
    assert not r.ok and sess.calls == 4


def test_cache_disabled_for_live_feeds(tmp_path):
    c, sess = _client(tmp_path, [_Resp(200, b"1"), _Resp(200, b"2")])
    assert c.get("https://example.test/rss", use_cache=False).content == b"1"
    assert c.get("https://example.test/rss", use_cache=False).content == b"2"
