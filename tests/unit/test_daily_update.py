"""Daily monitoring mode: rolling window, price re-basing detection, lock, incremental SEC snapshots."""

import importlib.util
import json
import os
from pathlib import Path

import pandas as pd
import pytest

from alpha_engine.config.settings import AppConfig, DateWindow, us_market_today
from alpha_engine.ingestion.sec_documents import SecDocumentIngestor

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("daily_update", ROOT / "scripts" / "daily_update.py")
du = importlib.util.module_from_spec(spec)
spec.loader.exec_module(du)


def test_rolling_window_resolves_to_today_and_holdout_stays_fixed():
    w = DateWindow(start_date="2026-01-01", end_date="rolling")
    assert w.rolling and w.end_date == us_market_today()
    assert not DateWindow(start_date="2026-01-01", end_date="2026-11-21").rolling
    cfg = AppConfig.load()
    assert cfg.evaluation.final_holdout.end_date == "2026-11-21"  # pre-registered split never moves


def test_adjusted_ratio_detects_rebasing_after_a_dividend():
    old = pd.DataFrame({"date": ["2026-11-18", "2026-11-19"], "close": [100.0, 101.0], "adj_close": [99.0, 99.99]})
    same = pd.DataFrame({"date": ["2026-11-19", "2026-11-20"], "close": [101.0, 102.0], "adj_close": [99.99, 100.98]})
    rebased = pd.DataFrame({"date": ["2026-11-19", "2026-11-20"], "close": [101.0, 102.0], "adj_close": [99.5, 100.98]})
    a = du._adj_ratio(old)
    for new, expect in [(same, False), (rebased, True)]:
        b = du._adj_ratio(new)
        common = a.index.intersection(b.index)
        assert (float(((a[common] - b[common]).abs() / a[common]).max()) > 1e-6) is expect


def test_lock_blocks_a_second_live_run_and_clears_stale(tmp_path):
    p = tmp_path / "x.lock"
    p.write_text(json.dumps({"pid": os.getpid()}))
    with pytest.raises(SystemExit):
        with du.Lock(p):
            pass
    p.write_text(json.dumps({"pid": 999999}))  # stale (dead pid)
    with du.Lock(p):
        assert json.loads(p.read_text())["pid"] == os.getpid()
    assert not p.exists()


def test_sec_index_unchanged_and_stored_accessions(tmp_path, monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "Test test@example.com")
    ing = SecDocumentIngestor(AppConfig.load())
    ing.bronze_dir, ing.docs_dir = tmp_path / "idx", tmp_path / "docs"
    ing.bronze_dir.mkdir()
    ing.docs_dir.mkdir()
    f = [{"accession_number": "a1", "acceptance_datetime": "2026-11-20T21:00:00Z"}]
    assert not ing._index_unchanged("AAPL", f)
    (ing.bronze_dir / "AAPL_filings.20261120T000000Z.json").write_text(json.dumps({"filings": f}))
    assert ing._index_unchanged("AAPL", f)
    assert not ing._index_unchanged("AAPL", f + [{"accession_number": "a2", "acceptance_datetime": "x"}])
    (ing.docs_dir / "AAPL_documents_manifest.20261120T000000Z.json").write_text(json.dumps({"documents": [
        {"accession_number": "a1", "status": "stored"}, {"accession_number": "a3", "status": "failed: 404"}]}))
    assert ing.stored_accessions("AAPL") == {"a1"}
