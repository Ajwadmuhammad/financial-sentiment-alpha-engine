"""SEC EDGAR full filing index + document downloader (SRS FR-01, FR-02 proxy, FR-06, FR-07).

1. ``build_filing_index``: reads the company's complete submissions history (recent block plus
   every paginated file), keeps 10-K / 10-Q / 8-K filed in the configured window (no per-form
   caps), records the 8-K ``items`` field and classifies relevance. Writes an append-only Bronze
   snapshot ``<TICKER>_filings.<stamp>.json`` that the Silver cleaner picks up.
2. ``download_documents``: for in-scope filings, downloads the primary document and selected
   exhibits (EX-99.1 earnings press releases for Item 2.02 8-Ks; EX-13 annual-report exhibits
   for 10-Ks) into write-once Bronze storage:
       bronze/sec_edgar/documents/<TICKER>/<accession-no-dashes>/<filename>.gz
   A per-run manifest snapshot records every document, hash and status.

All HTTP goes through ``LedgeredHttpClient`` (ledger, raw cache, retry/backoff) at <= the
configured SEC rate limit with the SEC_USER_AGENT contact header.

8-K Item 2.02 press releases are *earnings releases*, NOT earnings-call transcripts.
"""

import gzip
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from alpha_engine.config.settings import AppConfig
from alpha_engine.engineering.entity_mapper import EntityMapper
from alpha_engine.utils.bronze_io import list_versions, utc_stamp, write_json_snapshot
from alpha_engine.utils.http_client import LedgeredHttpClient
from alpha_engine.utils.logging import setup_logger
from alpha_engine.utils.rate_limiter import RateLimiter

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
SUBMISSIONS_PAGE_URL = "https://data.sec.gov/submissions/{name}"
ARCHIVE_BASE = "https://www.sec.gov/Archives/edgar/data/{cik_int}/{acc_nodash}/"
INDEX_URL = ARCHIVE_BASE + "{acc}-index.htm"

PERIODIC_FORMS = {"10-K", "10-Q"}
# 8-K items treated as relevant for text signals (decision approved 2026-11-26)
RELEVANT_8K_ITEMS = {"2.02", "1.01", "2.01", "5.02", "7.01", "8.01"}
EARNINGS_ITEM = "2.02"

DOC_NATURE_8K_EARNINGS = "SEC_8K_Item_2.02_Earnings_Release (NOT an earnings-call transcript)"
DOC_NATURE_8K_OTHER = "SEC_8K_Current_Report"
DOC_NATURE_PERIODIC = "SEC_Periodic_Report"


def parse_items(items_field: Optional[str]) -> List[str]:
    if not items_field:
        return []
    return sorted({i.strip() for i in str(items_field).split(",") if i.strip()})


def classify_filing(form: str, items: List[str]) -> Tuple[str, bool]:
    """Returns (document_nature, is_relevant_for_text_signals)."""
    if form in PERIODIC_FORMS:
        return DOC_NATURE_PERIODIC, True
    if form == "8-K":
        nature = DOC_NATURE_8K_EARNINGS if EARNINGS_ITEM in items else DOC_NATURE_8K_OTHER
        return nature, bool(set(items) & RELEVANT_8K_ITEMS)
    return "SEC_Other", False


def parse_filing_index(html: str, base_url: str) -> List[Dict]:
    """Parses an EDGAR '<acc>-index.htm' page into [{seq, description, filename, url, type, size}]."""
    soup = BeautifulSoup(html, "lxml")
    docs = []
    for table in soup.find_all("table", class_="tableFile"):
        header = [th.get_text(strip=True).lower() for th in table.find_all("th")]
        if "type" not in header or "document" not in header:
            continue
        idx = {h: i for i, h in enumerate(header)}
        for tr in table.find_all("tr")[1:]:
            tds = tr.find_all("td")
            if len(tds) < len(header):
                continue
            a = tds[idx["document"]].find("a")
            if not a or not a.get("href"):
                continue
            href = a["href"]
            if href.startswith("/ix?doc="):
                href = href[len("/ix?doc="):]
            url = urljoin("https://www.sec.gov", href) if href.startswith("/") else urljoin(base_url, href)
            docs.append({
                "seq": tds[idx.get("seq", 0)].get_text(strip=True),
                "description": tds[idx["description"]].get_text(strip=True) if "description" in idx else "",
                "filename": url.rsplit("/", 1)[-1],
                "url": url,
                "type": tds[idx["type"]].get_text(strip=True).upper(),
                "size": tds[idx["size"]].get_text(strip=True) if "size" in idx else "",
            })
    return docs


def select_exhibits(form: str, items: List[str], index_docs: List[Dict]) -> List[Dict]:
    """Exhibits to download in addition to the primary document."""
    wanted = []
    for d in index_docs:
        t = d["type"]
        if not d["filename"].lower().endswith((".htm", ".html", ".txt")):
            continue
        if form == "8-K" and EARNINGS_ITEM in items and t in {"EX-99.1", "EX-99", "EX-99.01"}:
            wanted.append(dict(d, role="earnings_press_release"))
        elif form == "10-K" and t.startswith("EX-13"):
            wanted.append(dict(d, role="annual_report_exhibit"))
    return wanted


class SecDocumentIngestor:
    def __init__(self, config: Optional[AppConfig] = None, client: Optional[LedgeredHttpClient] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("sec_documents", config=self.config)
        if not self.config.sec.user_agent:
            raise RuntimeError("SEC_USER_AGENT is not set (SEC fair-access policy). Add it to .env.")
        self.headers = {"User-Agent": self.config.sec.user_agent, "Accept-Encoding": "gzip, deflate"}
        self.bronze_dir = self.config.storage.bronze_path / "sec_edgar"
        self.docs_dir = self.bronze_dir / "documents"
        self.submissions_dir = self.bronze_dir / "submissions"
        cache = self.config.storage.cache_path
        self.client = client or LedgeredHttpClient(
            ledger_path=cache / "request_ledger" / "sec_edgar.jsonl",
            cache_dir=cache / "http" / "sec_edgar",
            rate_limiter=RateLimiter(max_per_second=self.config.sec.rate_limit_rps),
        )

    # ------------------------------------------------------------ index
    def _get_json(self, url: str) -> Dict:
        # submissions change over time: always fetch fresh; raw response is preserved in Bronze
        r = self.client.get(url, headers=self.headers, source="sec_edgar", use_cache=False)
        if not r.ok:
            raise RuntimeError(f"SEC request failed {url}: {r.error}")
        return r.json()

    def build_filing_index(self, ticker: str, stamp: Optional[str] = None,
                           skip_if_unchanged: bool = False) -> List[Dict]:
        ticker = ticker.upper()
        entity = EntityMapper.get_by_ticker(ticker)
        if entity is None:
            raise ValueError(f"{ticker} not in universe")
        ciks = entity.ciks or [entity.cik]  # a company may have several registrants over time
        cik = ciks[0]
        start = self.config.universe.research_period.start_date
        end = self.config.universe.extended_period.end_date
        research_end = self.config.universe.research_period.end_date
        stamp = stamp or utc_stamp()

        blocks, pages_meta = [], []
        for c in ciks:
            main = self._get_json(SUBMISSIONS_URL.format(cik=c))
            blocks.append((c, "recent", main["filings"]["recent"]))
            for page in main["filings"].get("files", []):
                pages_meta.append(dict(page, cik=c))
                if page.get("filingTo", "9999") < start:
                    continue
                blocks.append((c, page["name"], self._get_json(SUBMISSIONS_PAGE_URL.format(name=page["name"]))))

        # Preserve the raw submission responses in Bronze (append-only)
        write_json_snapshot(self.submissions_dir / ticker, f"{ticker}_submissions",
                            {"ticker": ticker, "ciks": ciks, "blocks": {f"{c}:{n}": b for c, n, b in blocks},
                             "files": pages_meta}, stamp)

        retrieval = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        records: Dict[str, Dict] = {}
        for cik, _, b in blocks:
            n = len(b.get("accessionNumber", []))
            for i in range(n):
                form = b["form"][i]
                fdate = b["filingDate"][i]
                if form not in {"10-K", "10-Q", "8-K"} or not (start <= fdate <= end):
                    continue
                acc = b["accessionNumber"][i]
                items = parse_items(b.get("items", [""] * n)[i])
                nature, relevant = classify_filing(form, items)
                primary = b["primaryDocument"][i]
                acc_nodash = acc.replace("-", "")
                rec = {
                    "source": "SEC_EDGAR",
                    "ticker": ticker,
                    "cik": cik,
                    "form": form,
                    "items": items,
                    "document_nature": nature,
                    "is_relevant_for_signals": relevant,
                    "period_tag": "historical_research_2019_2025" if fdate <= research_end else "extended_2026",
                    "accession_number": acc,
                    "filing_date": fdate,
                    "report_date": b.get("reportDate", [""] * n)[i],
                    "acceptance_datetime": b["acceptanceDateTime"][i],
                    "primary_document": primary,
                    "primary_doc_description": b.get("primaryDocDescription", [""] * n)[i],
                    "document_size_bytes": b.get("size", [0] * n)[i],
                    "document_url": ARCHIVE_BASE.format(cik_int=int(cik), acc_nodash=acc_nodash) + primary,
                    "retrieval_timestamp": retrieval,
                    "is_authentic": True,
                }
                rec["content_hash"] = hashlib.sha256(
                    f"{cik}:{acc}:{form}:{rec['acceptance_datetime']}".encode("utf-8")).hexdigest()
                records[acc] = rec

        out = sorted(records.values(), key=lambda r: r["acceptance_datetime"])
        if skip_if_unchanged and self._index_unchanged(ticker, out):
            self.logger.info(f"{ticker}: filing index unchanged ({len(out)} filings); no new snapshot")
            return out
        write_json_snapshot(self.bronze_dir, f"{ticker}_filings", {
            "ticker": ticker,
            "cik": ciks[0],
            "ciks": ciks,
            "ingest_timestamp": retrieval,
            "window": [start, end],
            "selection": "all 10-K, 10-Q, 8-K in window (no per-form caps); 8-K relevance by items",
            "relevant_8k_items": sorted(RELEVANT_8K_ITEMS),
            "total_records": len(out),
            "filings": out,
        }, stamp)
        self.logger.info(f"{ticker}: indexed {len(out)} filings "
                         f"({sum(r['form'] == '8-K' for r in out)} 8-K, "
                         f"{sum(r['is_relevant_for_signals'] for r in out)} relevant)")
        return out

    def _index_unchanged(self, ticker: str, filings: List[Dict]) -> bool:
        """True when the latest stored index snapshot has exactly the same (accession, acceptance) set."""
        versions = list_versions(self.bronze_dir, f"{ticker}_filings.json")
        if not versions:
            return False
        prev = json.loads(versions[-1].read_text(encoding="utf-8")).get("filings", [])
        key = lambda rs: {(r["accession_number"], r.get("acceptance_datetime")) for r in rs}  # noqa: E731
        return key(prev) == key(filings)

    def stored_accessions(self, ticker: str) -> set:
        """Accessions already covered by an earlier document manifest (any snapshot)."""
        done = set()
        for mf in list_versions(self.docs_dir, f"{ticker.upper()}_documents_manifest.json"):
            for e in json.loads(mf.read_text(encoding="utf-8")).get("documents", []):
                if e.get("status") in ("stored", "already_stored"):
                    done.add(e["accession_number"])
        return done

    # -------------------------------------------------------- documents
    def _doc_path(self, ticker: str, acc: str, filename: str) -> Path:
        return self.docs_dir / ticker / acc.replace("-", "") / f"{filename}.gz"

    def _store_once(self, path: Path, content: bytes) -> str:
        sha = hashlib.sha256(content).hexdigest()
        if path.exists():
            return sha  # write-once: never overwrite an existing raw document
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".partial")
        with gzip.open(tmp, "wb") as fh:
            fh.write(content)
        tmp.replace(path)
        return sha

    def download_documents(self, ticker: str, filings: List[Dict], stamp: Optional[str] = None) -> List[Dict]:
        ticker = ticker.upper()
        manifest: List[Dict] = []
        todo = [f for f in filings if f["is_relevant_for_signals"]]
        self.logger.info(f"{ticker}: downloading documents for {len(todo)} relevant filings")
        for n, f in enumerate(todo, 1):
            acc = f["accession_number"]
            base = ARCHIVE_BASE.format(cik_int=int(f["cik"]), acc_nodash=acc.replace("-", ""))
            targets = [{"role": "primary", "url": f["document_url"], "filename": f["primary_document"], "type": f["form"]}]

            needs_index = f["form"] == "10-K" or (f["form"] == "8-K" and EARNINGS_ITEM in f["items"])
            if needs_index:
                r = self.client.get(INDEX_URL.format(cik_int=int(f["cik"]), acc_nodash=acc.replace("-", ""), acc=acc),
                                    headers=self.headers, source="sec_edgar")
                if r.ok:
                    targets += select_exhibits(f["form"], f["items"], parse_filing_index(r.text(), base))
                else:
                    manifest.append({"accession_number": acc, "role": "filing_index", "status": f"failed: {r.error}"})

            for t in targets:
                path = self._doc_path(ticker, acc, t["filename"])
                entry = {"ticker": ticker, "accession_number": acc, "form": f["form"], "items": f["items"],
                         "role": t["role"], "exhibit_type": t["type"], "filename": t["filename"],
                         "url": t["url"], "bronze_path": str(path.relative_to(self.config.storage.data_root))}
                if path.exists():
                    with gzip.open(path, "rb") as fh:
                        entry.update(status="already_stored", sha256=hashlib.sha256(fh.read()).hexdigest())
                    manifest.append(entry)
                    continue
                # Bronze is the store for documents (write-once), so no duplicate HTTP cache copy
                r = self.client.get(t["url"], headers=self.headers, source="sec_edgar", use_cache=False)
                if r.ok:
                    entry.update(status="stored", bytes=len(r.content), sha256=self._store_once(path, r.content))
                else:
                    entry.update(status=f"failed: {r.error}")
                manifest.append(entry)
            if n % 25 == 0:
                self.logger.info(f"{ticker}: {n}/{len(todo)} filings processed")

        write_json_snapshot(self.docs_dir, f"{ticker}_documents_manifest", {
            "ticker": ticker, "documents": manifest,
            "stored": sum(e.get("status") in ("stored", "already_stored") for e in manifest),
            "failed": sum(str(e.get("status", "")).startswith("failed") for e in manifest),
        }, stamp)
        return manifest

    def run(self, tickers: Optional[List[str]] = None, download: bool = True,
            incremental: bool = False) -> Dict[str, Dict]:
        """incremental (daily mode): no index snapshot when nothing changed, and documents are fetched
        only for filings not covered by an earlier manifest (no re-reading of stored documents)."""
        out = {}
        for t in tickers or self.config.universe.tickers:
            stamp = utc_stamp()
            try:
                filings = self.build_filing_index(t, stamp, skip_if_unchanged=incremental)
                todo = filings
                if incremental:
                    done = self.stored_accessions(t)
                    todo = [f for f in filings if f["is_relevant_for_signals"] and f["accession_number"] not in done]
                man = self.download_documents(t, todo, stamp) if download and todo else []
                out[t] = {"filings": len(filings), "new_or_pending": len(todo),
                          "relevant": sum(f["is_relevant_for_signals"] for f in filings),
                          "documents_ok": sum(e.get("status") in ("stored", "already_stored") for e in man),
                          "documents_failed": sum(str(e.get("status", "")).startswith("failed") for e in man)}
            except Exception as e:
                self.logger.error(f"{t}: SEC ingestion failed: {e}")
                out[t] = {"error": str(e)}
            self.logger.info(f"{t}: {out[t]}")
        return out
