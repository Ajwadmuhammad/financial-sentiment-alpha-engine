"""Annual-report exhibit (EX-13) sections: "Financial Review" MD&A and bounded Risk Factors (extractor 1.5)."""

from alpha_engine.engineering.sec_silver import SecDocumentSilverBuilder
from alpha_engine.engineering.sec_text import _norm, extract_sections

BODY = " ".join(["word"] * 300)


def _doc(*parts):
    return "\n".join(parts)


def test_financial_review_mdna_and_risk_factors_skip_contents_list():
    text = _doc("Contents", "Financial Review", "Overview", "Risk Factors", "Controls and Procedures",
                "Financial Statements",
                "Financial Review1", "Overview", BODY, "Earnings Performance", BODY,
                "Risk Factors", "An investment involves risk.", BODY,
                "Controls and Procedures", "Disclosure controls...",
                "Financial Statements", "Consolidated Statement of Income", "1 2 3")
    s = extract_sections(text, "EX-13")
    assert s["mdna"]["status"] == "found" and s["mdna"]["method"] == "ex13_financial_review"
    assert "Earnings Performance" in s["mdna"]["text"] and "An investment involves risk" not in s["mdna"]["text"]
    rf = s["risk_factors"]
    assert rf["status"] == "found" and rf["text"].startswith("An investment involves risk")
    assert "Disclosure controls" not in rf["text"]


def test_ex13_risk_factors_need_an_end_heading_and_exact_line():
    unbounded = _doc("Risk Factors", BODY, BODY)
    assert extract_sections(unbounded, "EX-13")["risk_factors"]["status"] == "not_found"
    sentence = _doc("Risk factors described elsewhere may matter " + BODY, "Controls and Procedures")
    assert extract_sections(sentence, "EX-13")["risk_factors"]["status"] == "not_found"
    # 10-K primaries are unaffected by the EX-13 rules
    assert extract_sections(_doc("Financial Review", BODY, "Financial Statements"), "10-K")["mdna"]["method"] != \
        "ex13_financial_review"


def test_cp1252_apostrophe_is_normalised():
    assert _norm("Management\x92s Discussion and Analysis") == "management's discussion and analysis"


def test_exhibit_section_dropped_when_primary_has_it():
    rows = [{"accession_number": "a", "role": "primary", "section": "mdna"},
            {"accession_number": "a", "role": "annual_report_exhibit", "section": "mdna"},
            {"accession_number": "a", "role": "annual_report_exhibit", "section": "risk_factors"},
            {"accession_number": "a", "role": "annual_report_exhibit", "section": "full_text"}]
    kept = SecDocumentSilverBuilder._drop_redundant_exhibit_sections(rows)
    assert [(r["role"], r["section"]) for r in kept] == [
        ("primary", "mdna"), ("annual_report_exhibit", "risk_factors"), ("annual_report_exhibit", "full_text")]
