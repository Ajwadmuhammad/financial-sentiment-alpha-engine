"""Phase 4R Stage B tests: SEC index/documents, text extraction, relevance, factors (all offline fixtures)."""

import gzip
import io
import json
import zipfile

import pandas as pd
import pytest

from alpha_engine.config.settings import AppConfig, LoggingConfig, SecConfig, StorageConfig
from alpha_engine.engineering.relevance import AMBIGUOUS, UNRELATED, VALIDATED, assess_link
from alpha_engine.engineering.sec_text import extract_sections, html_to_text
from alpha_engine.ingestion.factors import parse_french_daily_csv
from alpha_engine.ingestion.sec_documents import (
    DOC_NATURE_8K_EARNINGS,
    DOC_NATURE_8K_OTHER,
    SecDocumentIngestor,
    classify_filing,
    parse_filing_index,
    parse_items,
    select_exhibits,
)
from alpha_engine.utils.http_client import HttpResult


# ------------------------------------------------------------- SEC index logic
def test_parse_items_and_classification():
    assert parse_items("2.02,9.01") == ["2.02", "9.01"]
    assert parse_items("") == []
    assert classify_filing("8-K", ["2.02", "9.01"]) == (DOC_NATURE_8K_EARNINGS, True)
    assert classify_filing("8-K", ["5.07"]) == (DOC_NATURE_8K_OTHER, False)  # shareholder vote: not relevant
    assert classify_filing("8-K", ["8.01"])[1] is True
    assert classify_filing("10-Q", [])[1] is True
    assert "NOT an earnings-call transcript" in DOC_NATURE_8K_EARNINGS


INDEX_HTML = """<html><body><table class="tableFile" summary="Document Format Files">
<tr><th>Seq</th><th>Description</th><th>Document</th><th>Type</th><th>Size</th></tr>
<tr><td>1</td><td>8-K</td><td><a href="/ix?doc=/Archives/edgar/data/320193/000032019324000006/aapl-20240201.htm">aapl-20240201.htm</a></td><td>8-K</td><td>40000</td></tr>
<tr><td>2</td><td>PRESS RELEASE</td><td><a href="/Archives/edgar/data/320193/000032019324000006/a8-kex991q1202412302023.htm">a8-kex991.htm</a></td><td>EX-99.1</td><td>90000</td></tr>
<tr><td>3</td><td>GRAPHIC</td><td><a href="/Archives/edgar/data/320193/000032019324000006/logo.jpg">logo.jpg</a></td><td>GRAPHIC</td><td>9000</td></tr>
</table></body></html>"""


def test_parse_filing_index_and_select_exhibits():
    docs = parse_filing_index(INDEX_HTML, "https://www.sec.gov/Archives/edgar/data/320193/000032019324000006/")
    assert [d["type"] for d in docs] == ["8-K", "EX-99.1", "GRAPHIC"]
    assert docs[0]["url"] == "https://www.sec.gov/Archives/edgar/data/320193/000032019324000006/aapl-20240201.htm"
    ex = select_exhibits("8-K", ["2.02", "9.01"], docs)
    assert len(ex) == 1 and ex[0]["role"] == "earnings_press_release"
    assert select_exhibits("8-K", ["8.01"], docs) == []  # press release only for Item 2.02


class _FakeClient:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, headers=None, params=None, use_cache=True, source=""):
        self.calls.append(url)
        if url not in self.routes:
            return HttpResult(url, 404, b"", False, False, "HTTP 404")
        body = self.routes[url]
        return HttpResult(url, 200, body if isinstance(body, bytes) else json.dumps(body).encode(), False, True)


def _cfg(tmp_path):
    return AppConfig(storage=StorageConfig(data_root=tmp_path), logging=LoggingConfig(file_logging=False),
                     sec=SecConfig(user_agent="Test test@example.edu"))


def test_build_index_uncapped_window_and_pagination(tmp_path):
    def block(rows):
        keys = ["accessionNumber", "filingDate", "reportDate", "acceptanceDateTime", "form", "items",
                "primaryDocument", "primaryDocDescription", "size"]
        return {k: [r[i] for r in rows] for i, k in enumerate(keys)}
    recent = block([
        ("0000320193-25-000001", "2025-01-31", "2024-12-28", "2025-01-30T21:30:00.000Z", "10-Q", "", "a.htm", "10-Q", 1),
        ("0000320193-25-000002", "2025-01-30", "", "2025-01-30T21:30:00.000Z", "8-K", "2.02,9.01", "b.htm", "8-K", 1),
        ("0000320193-25-000003", "2025-02-25", "", "2025-02-25T21:30:00.000Z", "8-K", "5.07", "c.htm", "8-K", 1),
        ("0000320193-25-000004", "2025-02-26", "", "2025-02-26T21:30:00.000Z", "4", "", "d.xml", "", 1),
    ])
    older = block([
        ("0000320193-19-000001", "2019-01-30", "2018-12-29", "2019-01-29T21:30:00.000Z", "10-Q", "", "e.htm", "10-Q", 1),
        ("0000320193-18-000001", "2018-11-05", "2018-09-29", "2018-11-05T21:30:00.000Z", "10-K", "", "f.htm", "10-K", 1),
    ])
    client = _FakeClient({
        "https://data.sec.gov/submissions/CIK0000320193.json":
            {"filings": {"recent": recent, "files": [{"name": "CIK0000320193-submissions-001.json",
                                                      "filingFrom": "2018-01-01", "filingTo": "2019-06-30"}]}},
        "https://data.sec.gov/submissions/CIK0000320193-submissions-001.json": older,
    })
    ing = SecDocumentIngestor(_cfg(tmp_path), client=client)
    out = ing.build_filing_index("AAPL", stamp="20261126T000000Z")
    accs = {r["accession_number"]: r for r in out}
    assert set(accs) == {"0000320193-25-000001", "0000320193-25-000002", "0000320193-25-000003", "0000320193-19-000001"}
    assert accs["0000320193-25-000002"]["document_nature"] == DOC_NATURE_8K_EARNINGS
    assert accs["0000320193-25-000003"]["is_relevant_for_signals"] is False
    assert (tmp_path / "bronze" / "sec_edgar" / "AAPL_filings.20261126T000000Z.json").exists()
    assert (tmp_path / "bronze" / "sec_edgar" / "submissions" / "AAPL" / "AAPL_submissions.20261126T000000Z.json").exists()


def test_sec_documents_requires_user_agent(tmp_path, monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    cfg = AppConfig(storage=StorageConfig(data_root=tmp_path), logging=LoggingConfig(file_logging=False))
    with pytest.raises(RuntimeError):
        SecDocumentIngestor(cfg, client=_FakeClient({}))


def test_download_documents_write_once(tmp_path):
    filing = {"accession_number": "0000320193-24-000006", "cik": "0000320193", "form": "8-K", "items": ["2.02", "9.01"],
              "is_relevant_for_signals": True, "primary_document": "aapl-20240201.htm",
              "document_url": "https://www.sec.gov/Archives/edgar/data/320193/000032019324000006/aapl-20240201.htm"}
    base = "https://www.sec.gov/Archives/edgar/data/320193/000032019324000006/"
    client = _FakeClient({
        base + "0000320193-24-000006-index.htm": INDEX_HTML.encode(),
        base + "aapl-20240201.htm": b"<html><body>Item 2.02 Results</body></html>",
        base + "a8-kex991q1202412302023.htm": b"<html><body>Apple reports first quarter results</body></html>",
    })
    ing = SecDocumentIngestor(_cfg(tmp_path), client=client)
    man = ing.download_documents("AAPL", [filing], stamp="20261126T000000Z")
    assert sorted(e["role"] for e in man) == ["earnings_press_release", "primary"]
    assert all(e["status"] == "stored" for e in man)
    n_calls = len(client.calls)
    man2 = ing.download_documents("AAPL", [filing], stamp="20261126T000001Z")
    assert all(e["status"] == "already_stored" for e in man2)
    assert len(client.calls) == n_calls + 1  # only the index page again, no document re-download
    p = tmp_path / "bronze" / "sec_edgar" / "documents" / "AAPL" / "000032019324000006" / "aapl-20240201.htm.gz"
    assert gzip.open(p).read() == b"<html><body>Item 2.02 Results</body></html>"


# ------------------------------------------------------------- text extraction
def test_html_to_text_removes_markup_numeric_tables_and_hidden_xbrl():
    html = """<html><head><style>p{}</style></head><body>
    <div style="display:none"><ix:header>hidden xbrl facts 123</ix:header></div>
    <p>Revenue grew strongly&nbsp;this year.</p>
    <table><tr><td>Net sales</td><td>$ 383,285</td><td>$ 394,328</td><td>(2.8)%</td></tr></table>
    <table><tr><td>We face intense competition in all markets in which we operate and expect this to continue.</td></tr></table>
    <p>12</p><p>Table of Contents</p></body></html>"""
    text = html_to_text(html)
    assert "Revenue grew strongly this year." in text
    assert "383,285" not in text and "hidden xbrl" not in text
    assert "intense competition" in text
    assert "Table of Contents" not in text and "\n12\n" not in f"\n{text}\n"


def test_html_to_text_joins_split_inline_heading_and_drops_running_headers():
    page = "<div><p>Item 1A</p><p>Body paragraph number {i} about demand.</p></div>"
    html = ("<html><body><p><span>ITEM 1A. RIS</span><span>K FACTORS</span></p>"
            + "".join(page.format(i=i) for i in range(4)) + "</body></html>")
    text = html_to_text(html)
    assert "ITEM 1A. RISK FACTORS" in text.splitlines()
    assert "Item 1A" not in text.splitlines()  # repeated running header removed
    assert "Body paragraph number 3 about demand." in text


def _filler(n, word="text"):
    return " ".join([word] * n)


def test_extract_sections_skips_table_of_contents():
    text = "\n".join([
        "PART I", "Item 1A. Risk Factors", "10", "Item 7. Management's Discussion and Analysis", "20", "Item 8.",
        "Item 1A. Risk Factors", _filler(400, "risk"),
        "Item 1B. Unresolved Staff Comments", "None.",
        "Item 7. Management’s Discussion and Analysis of Financial Condition", _filler(600, "growth"),
        "Item 7A. Quantitative and Qualitative Disclosures About Market Risk", _filler(50, "rates"),
    ])
    s = extract_sections(text, "10-K")
    assert s["mdna"]["status"] == "found" and s["mdna"]["words"] == 600
    assert s["risk_factors"]["status"] == "found" and s["risk_factors"]["words"] == 400


def test_extract_sections_reports_missing_and_short():
    s = extract_sections("Item 1A. Risk Factors\nNo material changes.\nItem 2. Unregistered Sales", "10-Q")
    assert s["risk_factors"]["status"] == "too_short"
    assert s["mdna"]["status"] == "not_found" and s["mdna"]["text"] == ""


def test_extract_sections_wrapped_heading():
    text = "\n".join(["Item 2.", "Management's Discussion and Analysis", _filler(300), "Item 3. Quantitative"])
    assert extract_sections(text, "10-Q")["mdna"]["status"] == "found"


# ------------------------------------------------------------------- relevance
@pytest.mark.parametrize("headline,ticker,expected", [
    ("Apple unveils new iPhone lineup", "AAPL", VALIDATED),
    ("$TSLA jumps after delivery beat", "TSLA", VALIDATED),
    ("JPMorgan Chase raises dividend", "JPM", VALIDATED),
    ("Bulls chase rally as yields fall", "JPM", UNRELATED),          # 'chase' alone is not an alias
    ("Is Dell Stock Really Cheap?", "AAPL", UNRELATED),
    ("Apple, Microsoft and Nvidia lead Nasdaq higher", "AAPL", AMBIGUOUS),
    ("Microsoft and Amazon battle for cloud share", "MSFT", VALIDATED),  # one other company only
    ("Johnson & Johnson wins talc appeal", "JNJ", VALIDATED),
    ("Pineapple prices surge", "AAPL", UNRELATED),                  # no substring false positive
    ("Abundance Wealth Counselors Buys iShares Core Bond ETF, JPMorgan Chase, Cisco ...", "JPM", AMBIGUOUS),
    ("JPMorgan, Wells Fargo, Citigroup, Bank of America and Goldman Sachs are part of Zacks Earnings Preview",
     "JPM", AMBIGUOUS),
    ("JPMorgan (JPM) Q1 Earnings Lag on Coronavirus Credit Costs", "JPM", VALIDATED),
    ("JPMorgan Surges: Expecting New Highs (And Liking The Sector)", "JPM", VALIDATED),
])
def test_assess_link(headline, ticker, expected):
    assert assess_link(headline, ticker)[0] == expected


# --------------------------------------------------------------------- factors
def _french_zip(body: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("F-F_Research_Data_Factors_daily.CSV", body)
    return buf.getvalue()


def test_parse_french_daily_csv():
    body = ("This file was created by CMPT_ME_BEME_RETS_DAILY\n\n"
            ",Mkt-RF,SMB,HML,RF\n"
            "20190102,    0.22,    0.57,    1.12,    0.01\n"
            "20190103,   -2.45,    0.36,    1.19,    0.01\n\n"
            "Copyright 2026 Kenneth R. French\n")
    df = parse_french_daily_csv(_french_zip(body))
    assert list(df.columns) == ["date", "Mkt-RF", "SMB", "HML", "RF"]
    assert len(df) == 2 and df.iloc[1]["Mkt-RF"] == -2.45


def test_silver_factors_and_sec_documents_if_built():
    cfg = AppConfig.load()
    f = cfg.storage.silver_path / "silver_factors_daily.parquet"
    if not f.exists():
        pytest.skip("factors not built")
    df = pd.read_parquet(f)
    assert {"mkt_rf", "smb", "hml", "rf", "mom"} <= set(df.columns)
    assert df["trading_date"].is_unique and df[["mkt_rf", "smb", "hml", "rf", "mom"]].abs().max().max() < 0.5


def test_running_header_section_detection_and_markers_never_leak():
    from alpha_engine.engineering.sec_text import RH_MARK, strip_markers
    page = ("<div><p>MD&amp;A: Management's discussion and analysis</p>"
            "<p>" + " ".join(["credit"] * 120) + " page {i}.</p></div>")
    html = ("<html><body><p>Item 2. Management's Discussion and Analysis ..... 5</p><p>Item 3. Market risk</p>"
            + "".join(page.format(i=i) for i in range(4))
            + "<div><p>Consolidated statements of income</p><p>Statement narrative page.</p></div></body></html>")
    marked = html_to_text(html, mark_running_headers=True)
    s = extract_sections(marked, "10-Q")
    assert s["mdna"]["status"] == "found" and s["mdna"]["method"] == "running_header"
    assert RH_MARK not in s["mdna"]["text"] and "page 3." in s["mdna"]["text"]
    assert RH_MARK not in strip_markers(marked)
    assert RH_MARK not in html_to_text(html)


def test_headingless_mdna_intro_sentence():
    text = "\n".join(["Item 2. Management's Discussion and Analysis 5", "Item 3. Market risk 90",
                      "The following is Management's discussion and analysis of the financial condition.",
                      _filler(400, "loans"), "Consolidated statements of income", _filler(30, "x")])
    s = extract_sections(text, "10-Q")
    assert s["mdna"]["status"] == "found" and s["mdna"]["words"] == 400


def test_mdna_subsection_named_like_a_statement_does_not_truncate():
    text = "\n".join(["The following is Management's discussion and analysis of results.",
                      _filler(300, "a"), "Consolidated Balance Sheets and Cash Flows Analysis", _filler(300, "b"),
                      "Consolidated balance sheets (unaudited)", _filler(20, "c")])
    s = extract_sections(text, "10-Q")
    assert s["mdna"]["words"] == 300 + 7 + 300  # 7-word subsection heading kept; statements excluded
