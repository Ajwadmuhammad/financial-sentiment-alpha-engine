"""Headless render tests for every dashboard page (Streamlit AppTest). Read-only; uses the real datasets.

Run:  python -m pytest tests/dashboard -q
"""

from pathlib import Path

import pytest

st_testing = pytest.importorskip("streamlit.testing.v1")
ROOT = Path(__file__).resolve().parents[2]
PAGES = ["overview", "market", "sentiment", "signals", "backtest", "sources", "discussion", "reports"]

SCRIPT = """
import sys
for _m in [m for m in list(sys.modules) if m in ("data", "ui") or m == "views" or m.startswith("views.")]:
    del sys.modules[_m]
sys.path.insert(0, r"{dash}")
sys.path.insert(0, r"{dash}/views")
import ui
ui.setup()
from views import {page}
{page}.render()
"""


@pytest.mark.parametrize("page", PAGES)
def test_page_renders_without_exceptions(page):
    at = st_testing.AppTest.from_string(SCRIPT.format(dash=str(ROOT / "dashboard"), page=page), default_timeout=240)
    at.run()
    assert not at.exception, f"{page}: {[e.value for e in at.exception]}"
    text = " ".join(m.value for m in at.markdown)
    assert "Something went wrong" not in text
    assert at.title and at.title[0].value


def test_app_entrypoint_runs():
    at = st_testing.AppTest.from_file(str(ROOT / "dashboard" / "app.py"), default_timeout=240)
    at.run()
    assert not at.exception, [e.value for e in at.exception]


def test_gating_never_marks_incomplete_gold_as_final():
    import sys
    sys.path.insert(0, str(ROOT / "dashboard"))
    for _m in [m for m in list(sys.modules) if m in ("data", "ui") or m == "views" or m.startswith("views.")]:
            del sys.modules[_m]
    import json
    import data
    man = json.loads(data.P["gold_v2_manifest"].read_text()) if data.P["gold_v2_manifest"].exists() else {}
    r = data.readiness.__wrapped__() if hasattr(data.readiness, "__wrapped__") else data.readiness()
    if not man.get("complete"):
        assert not r.gold_final and not r.signals_final and not r.backtest_final and not r.report_final
    if r.signals_final:
        assert r.gold_final
    if r.backtest_final:
        assert r.signals_final
