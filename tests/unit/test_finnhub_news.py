"""Finnhub connector: window splitting at the response cap, record mapping, Bronze snapshot, resume, key safety."""

import json
from datetime import date

import pytest

from alpha_engine.config.settings import AppConfig
from alpha_engine.ingestion import finnhub_news as fh


class FakeResp:
    def __init__(self, status, data):
        self.status_code, self._data = status, data

    def json(self):
        return self._data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeSession:
    """Serves `per_day` items for every day in the requested window, capped like the real API."""

    def __init__(self, per_day, cap=250, status=200):
        self.per_day, self.cap, self.status, self.calls = per_day, cap, status, []

    def get(self, url, params, timeout):
        self.calls.append(dict(params))
        if self.status != 200:
            return FakeResp(self.status, {"error": "x"})
        a, b = date.fromisoformat(params["from"]), date.fromisoformat(params["to"])
        items = []
        for o in range((b - a).days + 1):
            d = date.fromordinal(a.toordinal() + o)
            base = int(__import__("datetime").datetime(d.year, d.month, d.day, 15, tzinfo=__import__("datetime").timezone.utc).timestamp())
            for i in range(self.per_day.get(d.isoformat(), 0)):
                items.append({"id": f"{d}-{i}", "datetime": base + i, "headline": f"{params['symbol']} story {d} {i}",
                              "source": "Benzinga", "url": f"https://x/{d}/{i}", "summary": "s", "category": "company",
                              "related": params["symbol"]})
        return FakeResp(200, items[: self.cap])


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    c = AppConfig.load()
    c.storage.data_root = tmp_path  # isolated DATA_ROOT: real Bronze is never touched
    return c


def make(cfg, sess):
    return fh.FinnhubNewsIngestor(cfg, api_key="TESTKEY", session=sess, sleep=lambda s: None)


def test_dense_windows_are_split_until_under_the_cap(cfg):
    per_day = {f"2026-11-{d:02d}": 60 for d in range(1, 11)}          # 600 items in 10 days
    per_day["2026-11-05"] = 300                                         # one day above the cap
    ing = make(cfg, FakeSession(per_day))
    items, truncated = ing.fetch_range("AAPL", date(2026, 11, 1), date(2026, 11, 10))
    assert truncated == ["2026-11-05"]                                   # reported, never filled
    assert len(items) == 9 * 60 + 250
    assert len({i["id"] for i in items}) == len(items)


def test_record_mapping_and_snapshot(cfg):
    sess = FakeSession({"2026-11-20": 3})
    ing = make(cfg, sess)
    res = ing.ingest(["BRK-B"], date(2026, 11, 19), date(2026, 11, 21), "backfill")
    assert sess.calls[0]["symbol"] == "BRK.B"                          # share-class symbol mapped
    snap = json.loads((ing.bronze_dir / res["BRK-B"]["file"]).read_text(encoding="utf-8"))
    assert snap["record_count"] == 3 and snap["mode"] == "backfill"
    r = snap["news"][0]
    assert r["publication_timestamp"] == "2026-11-20 15:00:00 UTC" and r["source"] == fh.SOURCE
    assert r["publisher"] == "Benzinga" and r["ticker"] == "BRK-B"
    assert "TESTKEY" not in json.dumps(snap)                            # key never stored
    assert ing.backfilled_tickers() == {"BRK-B"}


def test_unusable_items_are_dropped():
    assert fh.to_record("AAPL", {"headline": "", "datetime": 1}, "r") is None
    assert fh.to_record("AAPL", {"headline": "x y z", "datetime": 0}, "r") is None
    assert fh.to_record("AAPL", {"headline": "Apple up", "datetime": 1700000000}, "r")["publisher"] is None


def test_rejected_key_raises(cfg):
    with pytest.raises(PermissionError):
        make(cfg, FakeSession({}, status=401)).fetch_range("AAPL", date(2026, 11, 1), date(2026, 11, 2))
    with pytest.raises(PermissionError):
        fh.FinnhubNewsIngestor(cfg, api_key="", session=FakeSession({})).ingest(["AAPL"], date(2026, 1, 1),
                                                                                 date(2026, 1, 2), "daily")


def test_silver_reads_finnhub_snapshots_as_news():
    from alpha_engine.utils.bronze_io import list_versions
    import tempfile, pathlib
    d = pathlib.Path(tempfile.mkdtemp())
    (d / "AAPL_finnhub_news.20261128T000000Z.json").write_text("{}")
    (d / "AAPL_news.20261128T000000Z.json").write_text("{}")
    assert len(list_versions(d, "_news.json")) == 2
