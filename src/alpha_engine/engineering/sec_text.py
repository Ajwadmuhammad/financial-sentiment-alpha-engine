"""SEC filing text extraction (SRS FR-07 markup/boilerplate removal, FR-09 cleaned text).

* ``html_to_text``: strips scripts/styles, hidden inline-XBRL headers, hidden elements and
  predominantly numeric tables (financial statements), and returns normalised plain text
  with one logical block per line. Narrative tables (text-heavy) are kept.
* ``extract_sections``: locates MD&A and Risk Factors by their Item headings. Tables of
  contents create short spurious spans, so the longest span between a start heading and the
  next terminating heading is chosen. Falls back to bare headings (e.g. annual-report
  exhibits that have no "Item 7" labels).

Every section result carries a status so missing sections are reported, never invented.
"""

import re
import warnings
from typing import Dict, List, Optional, Tuple

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

MIN_SECTION_WORDS = 250
RUNNING_HEADER_MAX_CHARS = 60
RUNNING_HEADER_MIN_REPEATS = 3
_BLOCK_TAGS = ["p", "div", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "section",
               "article", "ul", "ol", "pre", "blockquote", "center"]
NUMERIC_TABLE_RATIO = 0.20  # digits / (letters + digits) above which a table is treated as numeric

_WS = re.compile(r"[ \t    ​]+")
_PAGE_LINE = re.compile(r"^(page\s*)?\d{1,3}$|^table of contents$|^\(?continued\)?$", re.I)
_QUOTES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
                         # Windows-1252 quote bytes left undecoded by some filings (e.g. 'Management\x92s')
                         "\x91": "'", "\x92": "'", "\x93": '"', "\x94": '"', "\x96": "-", "\x97": "-"})


# Prefix for running-header marker lines (never appears in output text). Must not contain a
# character that str.splitlines() treats as a line boundary (e.g. \x1c-\x1e, \x85,  ).
RH_MARK = "⟦RH⟧"


def strip_markers(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if not l.startswith(RH_MARK))


def html_to_text(raw: bytes | str, mark_running_headers: bool = False) -> str:
    """HTML -> plain text. Running page headers are removed, or kept as marker lines
    (``RH_MARK + header``) when ``mark_running_headers`` is set, for section detection."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    soup = BeautifulSoup(raw, "lxml")
    for tag in soup(["script", "style", "head", "title"]):
        tag.decompose()
    for tag in soup.find_all(lambda t: t.name and t.name.lower() in ("ix:header", "xbrli:context")):
        tag.decompose()
    for tag in soup.find_all(style=re.compile(r"display\s*:\s*none", re.I)):
        tag.decompose()
    for table in soup.find_all("table"):
        txt = table.get_text(" ", strip=True)
        letters = sum(c.isalpha() for c in txt)
        digits = sum(c.isdigit() for c in txt)
        if letters + digits == 0 or digits / (letters + digits) > NUMERIC_TABLE_RATIO:
            table.decompose()
    # Line breaks only at block-level boundaries; inline spans (styled headings such as
    # "ITEM 1A. RIS" + "K FACTORS") are joined without inserting a break.
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for tag in soup.find_all(_BLOCK_TAGS):
        tag.insert_before("\n")
        tag.insert_after("\n")
    text = soup.get_text("")
    lines = []
    for line in text.splitlines():
        line = _WS.sub(" ", line).strip()
        if not line or _PAGE_LINE.match(line):
            continue
        lines.append(line)
    # Running page headers/footers: short lines repeated on many pages (e.g. "Item 1A", "PART I")
    counts: Dict[str, int] = {}
    for line in lines:
        if len(line) <= RUNNING_HEADER_MAX_CHARS:
            counts[line] = counts.get(line, 0) + 1
    is_rh = lambda l: counts.get(l, 0) >= RUNNING_HEADER_MIN_REPEATS  # noqa: E731
    if mark_running_headers:
        lines = [RH_MARK + l if is_rh(l) else l for l in lines]
    else:
        lines = [l for l in lines if not is_rh(l)]
    return "\n".join(lines)


# ----------------------------------------------------------------- sections
_SEP = r"[\s\.:\-]*"
SECTION_RULES: Dict[str, Dict[str, Dict[str, List[str]]]] = {
    "10-K": {
        "mdna": {
            "start": [rf"^item{_SEP}7{_SEP}management'?s?{_SEP}discussion"],
            "end": [rf"^item{_SEP}7a\b", rf"^item{_SEP}8\b"],
        },
        "risk_factors": {
            "start": [rf"^item{_SEP}1a{_SEP}risk{_SEP}factors"],
            "end": [rf"^item{_SEP}1b\b", rf"^item{_SEP}1c\b", rf"^item{_SEP}2\b"],
        },
    },
    "10-Q": {
        "mdna": {
            "start": [rf"^item{_SEP}2{_SEP}management'?s?{_SEP}discussion"],
            "end": [rf"^item{_SEP}3\b", rf"^item{_SEP}4\b"],
        },
        "risk_factors": {
            "start": [rf"^item{_SEP}1a{_SEP}risk{_SEP}factors"],
            "end": [rf"^item{_SEP}2\b", rf"^item{_SEP}3\b", rf"^item{_SEP}5\b", rf"^item{_SEP}6\b"],
        },
    },
}
# Heading-only fallback (annual-report exhibits, unconventional layouts)
FALLBACK_RULES = {
    "mdna": {
        "start": [r"^management'?s?\s+discussion\s+and\s+analysis\b",
                  # headingless MD&A opening with an introductory sentence (e.g. JPMorgan)
                  r"^the\s+following\s+is\s+management'?s?\s+discussion\s+and\s+analysis"],
        "end": [r"^quantitative\s+and\s+qualitative\s+disclosures?\s+about\s+market\s+risk",
                # exact statement headings only; MD&A subsections such as "Consolidated Balance
                # Sheets and Cash Flows Analysis" must NOT terminate the section
                r"^consolidated\s+statements?\s+of\s+income(\s*\(unaudited\))?$",
                r"^consolidated\s+balance\s+sheets?(\s*\(unaudited\))?$",
                r"^financial\s+statements\s+and\s+supplementary\s+data",
                r"^management'?s?\s+report\s+on\s+internal\s+control",
                r"^report\s+of\s+independent\s+registered\s+public\s+accounting\s+firm"],
    },
    "risk_factors": {
        "start": [r"^risk\s+factors$"],
        "end": [r"^unresolved\s+staff\s+comments", r"^properties$", r"^legal\s+proceedings$"],
    },
}


# Annual-report exhibits (EX-13) that title the MD&A "Financial Review" (e.g. Wells Fargo) and print
# Risk Factors between it and the financial statements. Tried last, for EX-13 only.
_EX13_TAIL_ENDS = [r"^controls\s+and\s+procedures$", r"^financial\s+statements$",
                   r"^consolidated\s+statements?\s+of\s+income(\s*\(unaudited\))?$",
                   r"^management'?s?\s+report\s+on\s+internal\s+control",
                   r"^report\s+of\s+independent\s+registered\s+public\s+accounting\s+firm"]
EX13_RULES = {
    "mdna": {"start": [r"^financial\s+review\s*\d*$"], "end": [r"^risk\s+factors$"] + _EX13_TAIL_ENDS,
             "exact": True, "require_end": True},
    "risk_factors": {"start": [r"^risk\s+factors$"], "end": _EX13_TAIL_ENDS, "exact": True, "require_end": True},
}


def _norm(line: str) -> str:
    return _WS.sub(" ", line.translate(_QUOTES).lower()).strip()


def _find_span(lines: List[str], starts: List[str], ends: List[str],
               exact: bool = False, require_end: bool = False) -> Optional[Tuple[int, int]]:
    norm = [_norm(l) for l in lines]
    # headings may wrap: test each line joined with the next two (``exact``: the heading line alone)
    joined = norm if exact else [" ".join(norm[i:i + 3]) for i in range(len(norm))]
    start_re = [re.compile(p) for p in starts]
    end_re = [re.compile(p) for p in ends]
    # Headings are short lines; an introductory-sentence pattern ("the following is ...") may
    # start a long paragraph line.
    start_idx = [i for i, j in enumerate(joined)
                 if any(r.match(j) and (len(norm[i]) < 200 or r.pattern.startswith("^the\\s+following"))
                        for r in start_re)]
    end_idx = [i for i, n in enumerate(norm) if len(n) < 200 and any(r.match(n) for r in end_re)]
    best = None
    for s in start_idx:
        # a span ends at the next terminating heading OR the next repeat of its own start heading
        # (so a table-of-contents entry cannot swallow the real section that follows it)
        e_end = next((e for e in end_idx if e > s), None)
        if require_end and e_end is None:
            continue  # unbounded span would run into the financial statements
        e = min(e_end if e_end is not None else len(lines),
                next((n for n in start_idx if n > s + 1), len(lines)))
        length = sum(len(l.split()) for l in lines[s + 1:e])
        if best is None or length > best[2]:
            best = (s, e, length)
    return (best[0], best[1]) if best else None


# Sections identified by the running page header printed on each of their pages (e.g. JPMorgan)
RUNNING_HEADER_RULES = {
    "mdna": re.compile(r"management'?s?\s+discussion\s+and\s+analysis"),
    "risk_factors": re.compile(r"^risk\s+factors$"),
}


def _running_header_span(marked: List[str], pattern: re.Pattern) -> Optional[str]:
    """Body text of the pages whose running header matches ``pattern`` (markers removed)."""
    idx = [i for i, l in enumerate(marked)
           if l.startswith(RH_MARK) and pattern.search(_norm(l[len(RH_MARK):]))]
    if len(idx) < RUNNING_HEADER_MIN_REPEATS:
        return None
    first, last = idx[0], idx[-1]
    end = next((i for i in range(last + 1, len(marked))
                if marked[i].startswith(RH_MARK) and not pattern.search(_norm(marked[i][len(RH_MARK):]))),
               len(marked))
    return "\n".join(l for l in marked[first:end] if not l.startswith(RH_MARK))


def extract_sections(text: str, form: str) -> Dict[str, Dict]:
    """Returns {section: {"status": "found"|"not_found"|"too_short", "text": str, "words": int, "method": str}}.

    ``text`` may contain running-header marker lines (``html_to_text(..., mark_running_headers=True)``);
    they are used only by the running-header method and never appear in returned text.
    """
    marked = text.splitlines()
    lines = [l for l in marked if not l.startswith(RH_MARK)]
    out: Dict[str, Dict] = {}
    rules = SECTION_RULES.get(form, {})
    for section in ("mdna", "risk_factors"):
        result = {"status": "not_found", "text": "", "words": 0, "method": None}
        attempts = []
        if section in rules:
            attempts.append(("item_heading", rules[section]))
        if form == "EX-13" and section == "risk_factors":
            # Bare "Risk Factors" in an annual report also appears in its contents list, so the generic
            # fallback could label the whole Financial Review as risk factors: use bounded rules only.
            attempts = [("ex13_financial_review", EX13_RULES[section])]
        else:
            attempts.append(("bare_heading", FALLBACK_RULES[section]))
            attempts.append(("running_header", None))
            if form == "EX-13":
                attempts.append(("ex13_financial_review", EX13_RULES[section]))
        for method, r in attempts:
            if method == "running_header":
                body = _running_header_span(marked, RUNNING_HEADER_RULES[section])
                if body is None:
                    continue
            else:
                span = _find_span(lines, r["start"], r["end"], exact=r.get("exact", False),
                                  require_end=r.get("require_end", False))
                if not span:
                    continue
                body = "\n".join(lines[span[0] + 1:span[1]])
            words = len(body.split())
            if words >= MIN_SECTION_WORDS:
                result = {"status": "found", "text": body, "words": words, "method": method}
                break
            if result["status"] != "too_short" or words > result["words"]:
                result = {"status": "too_short", "text": "", "words": words, "method": method}
        out[section] = result
    return out
