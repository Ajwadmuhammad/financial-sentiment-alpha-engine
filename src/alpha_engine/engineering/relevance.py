"""Document-to-security link validation (SRS FR-08).

A news item is *attached* to a ticker by its source (feed query, archive tag). That attachment
is not proof the text is about the company. This module validates the link from the text:

  validated  - the text names the company (alias match) and is not a multi-company roundup
  ambiguous  - the text names the company but also >= 2 other universe companies, or it is a
               multi-company list/roundup headline, so the sentiment cannot be attributed to
               one security
  unrelated  - the text does not name the company at all

Only ``validated`` records may feed signal generation; all records are kept in Silver for audit.
Aliases are deliberately conservative: words that are common English or refer to other entities
(e.g. "chase", "musk", "bezos") are excluded to avoid false links.
"""

import re
from typing import Dict, List, Tuple

# Conservative per-company aliases maintained in config/universe_2019_top30.csv
from alpha_engine.engineering.entity_mapper import load_universe  # noqa: E402

COMPANY_ALIASES: Dict[str, List[str]] = {t: e.aliases for t, e in load_universe().items() if e.aliases}
VALIDATED, AMBIGUOUS, UNRELATED = "validated", "ambiguous", "unrelated"
ROUNDUP_OTHER_COMPANIES = 2
# Multi-company list headlines (fund-holding reports, previews, roundups) even when the other
# companies are outside the universe, e.g. "X Buys iShares ..., JPMorgan Chase, Cisco ..."
_ROUNDUP_RE = re.compile(
    r"\b(roundup|round-up|highlights|blog|buys .+, .+|sells .+, .+|top \d+|\d+ stocks?|stocks to)\b"
    r"|\.\.\.\s*$|…\s*$",
    re.IGNORECASE,
)


def is_roundup(text: str) -> bool:
    return bool(text) and (text.count(",") >= 2 or bool(_ROUNDUP_RE.search(text)))


def _compile(aliases: List[str]) -> re.Pattern:
    parts = [re.escape(a) for a in sorted(aliases, key=len, reverse=True)]
    # word boundaries; allow a cashtag prefix and possessive suffix
    return re.compile(r"(?<![\w&])\$?(?:" + "|".join(parts) + r")(?![\w&])", re.IGNORECASE)


_PATTERNS = {t: _compile(a) for t, a in COMPANY_ALIASES.items()}


def matched_aliases(text: str, ticker: str) -> List[str]:
    pat = _PATTERNS.get(ticker.upper())
    if not pat or not text:
        return []
    return sorted({m.group(0).lower().lstrip("$") for m in pat.finditer(text)})


def assess_link(text: str, ticker: str) -> Tuple[str, int, List[str], List[str]]:
    """Returns (link_status, own_alias_hits, own_aliases, other_universe_tickers_mentioned)."""
    ticker = ticker.upper()
    own = matched_aliases(text, ticker)
    hits = len(_PATTERNS[ticker].findall(text)) if ticker in _PATTERNS and text else 0
    others = sorted(t for t in _PATTERNS if t != ticker and _PATTERNS[t].search(text or ""))
    if not own:
        status = UNRELATED
    elif len(others) >= ROUNDUP_OTHER_COMPANIES or is_roundup(text):
        status = AMBIGUOUS
    else:
        status = VALIDATED
    return status, hits, own, others
