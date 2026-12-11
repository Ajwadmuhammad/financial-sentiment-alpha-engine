"""Bronze SEC documents -> Silver text tables (SRS FR-07, FR-09; FR-02 labelled proxy).

Outputs (Silver):
  silver_sec_documents.parquet   one row per (accession, document, section) with cleaned text
  silver_sec_section_coverage.parquet   status of every expected section, including not-found ones

Sections: full_text (every document), mdna and risk_factors (10-K/10-Q primary + 10-K EX-13),
earnings_press_release (EX-99.1 of Item 2.02 8-Ks; a PROXY, never a transcript).

Extraction results are cached under cache/sec_text/<raw sha256>.json.gz, so re-runs are
incremental and deterministic. At most ``max_workers`` (<= 2) processes are used.
"""

import gzip
import hashlib
import json
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.bronze_io import list_versions

TEXT_ROLES = {"primary", "earnings_press_release", "annual_report_exhibit"}
EXTRACTOR_VERSION = "sec_text-1.5"


def _extract_one(args: Tuple[str, str, str, str]) -> Dict:
    """Worker: (raw_path, cache_path, form, role) -> {full_text, sections}."""
    raw_path, cache_path, form, role = args
    cache = Path(cache_path)
    if cache.exists():
        with gzip.open(cache, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    from bs4 import XMLParsedAsHTMLWarning
    warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)
    from alpha_engine.engineering.sec_text import extract_sections, html_to_text, strip_markers

    with gzip.open(raw_path, "rb") as fh:
        raw = fh.read()
    marked = html_to_text(raw, mark_running_headers=True)  # markers used only for section detection
    text = strip_markers(marked)
    sections = {}
    if role == "primary" and form in ("10-K", "10-Q"):
        sections = extract_sections(marked, form)
    elif role == "annual_report_exhibit":
        sections = extract_sections(marked, "EX-13")
    result = {"extractor": EXTRACTOR_VERSION, "full_text": text, "sections": sections}
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_name(cache.name + ".partial")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump(result, fh)
    tmp.replace(cache)
    return result


class SecDocumentSilverBuilder:
    def __init__(self, config: Optional[AppConfig] = None, max_workers: Optional[int] = None):
        self.config = config or AppConfig.load()
        self.data_root = self.config.storage.data_root
        self.docs_dir = self.config.storage.bronze_path / "sec_edgar" / "documents"
        self.cache_dir = self.config.storage.cache_path / "sec_text"
        self.silver_dir = self.config.storage.silver_path
        self.max_workers = min(max_workers or self.config.hardware.max_worker_threads, 2)

    def _manifest_entries(self) -> List[Dict]:
        """Union of all manifest snapshots; latest entry per (accession, filename) wins."""
        latest: Dict[Tuple[str, str], Dict] = {}
        for mf in list_versions(self.docs_dir, "_documents_manifest.json"):
            for e in json.loads(mf.read_text(encoding="utf-8")).get("documents", []):
                if "filename" in e:
                    latest[(e["accession_number"], e["filename"])] = e
        return [e for e in latest.values()
                if e.get("status") in ("stored", "already_stored") and e.get("role") in TEXT_ROLES
                and (self.data_root / e["bronze_path"]).exists()]

    @staticmethod
    def _drop_redundant_exhibit_sections(rows: List[Dict]) -> List[Dict]:
        """An EX-13 MD&A / Risk Factors section is kept only when the filing's primary document lacks it,
        so one filing never contributes the same section twice."""
        primary = {(r["accession_number"], r["section"]) for r in rows if r["role"] == "primary"}
        return [r for r in rows if not (r["role"] == "annual_report_exhibit" and r["section"] in ("mdna", "risk_factors")
                                        and (r["accession_number"], r["section"]) in primary)]

    def build(self, filings_meta: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, Dict]:
        """filings_meta: Silver SEC filings (one row per accession) for timestamps / PIT dates."""
        entries = self._manifest_entries()
        meta = filings_meta.set_index("accession_number")
        jobs, keep = [], []
        for e in entries:
            if e["accession_number"] not in meta.index:
                continue
            raw = self.data_root / e["bronze_path"]
            sha = e.get("sha256") or hashlib.sha256(gzip.open(raw).read()).hexdigest()
            cache = self.cache_dir / sha[:2] / f"{sha}.{EXTRACTOR_VERSION}.json.gz"
            jobs.append((str(raw), str(cache), e["form"], e["role"]))
            keep.append((e, sha))

        if self.max_workers > 1 and len(jobs) > 1:
            with ProcessPoolExecutor(max_workers=self.max_workers) as ex:
                results = list(ex.map(_extract_one, jobs, chunksize=4))
        else:
            results = [_extract_one(j) for j in jobs]

        rows, coverage = [], []
        for (e, sha), res in zip(keep, results):
            m = meta.loc[e["accession_number"]]
            base = {
                "ticker": m["ticker"], "accession_number": e["accession_number"], "form": e["form"],
                "items": ",".join(e.get("items") or []), "document_nature": m["document_nature"],
                "role": e["role"], "exhibit_type": e.get("exhibit_type"), "filename": e["filename"],
                "period_tag": m["period_tag"], "acceptance_timestamp_utc": m["acceptance_timestamp_utc"],
                "actionable_trading_date": m["actionable_trading_date"],
                "timestamp_precision": m.get("timestamp_precision", "second"),
                "raw_sha256": sha, "bronze_path": e["bronze_path"], "extractor_version": EXTRACTOR_VERSION,
            }
            full_section = "earnings_press_release" if e["role"] == "earnings_press_release" else "full_text"
            parts = [(full_section, {"status": "found", "text": res["full_text"], "method": "whole_document"})]
            parts += list(res["sections"].items())
            for name, sec in parts:
                coverage.append({**{k: base[k] for k in ("ticker", "accession_number", "form", "role", "filename",
                                                         "period_tag")},
                                 "section": name, "status": sec["status"],
                                 "words": len(sec.get("text", "").split()) if sec["status"] == "found" else sec.get("words", 0),
                                 "method": sec.get("method")})
                if sec["status"] != "found" or not sec["text"].strip():
                    continue
                text = sec["text"]
                rows.append({**base, "section": name, "extraction_method": sec.get("method"),
                             "text": text, "word_count": len(text.split()),
                             "document_id": hashlib.sha256(
                                 f"{e['accession_number']}:{e['filename']}:{name}".encode()).hexdigest()})

        rows = self._drop_redundant_exhibit_sections(rows)
        docs = pd.DataFrame(rows).sort_values(["ticker", "acceptance_timestamp_utc", "filename", "section"]) \
            if rows else pd.DataFrame()
        cov = pd.DataFrame(coverage)
        self.silver_dir.mkdir(parents=True, exist_ok=True)
        if not docs.empty:
            docs.to_parquet(self.silver_dir / "silver_sec_documents.parquet", engine="pyarrow", index=False)
            cov.to_parquet(self.silver_dir / "silver_sec_section_coverage.parquet", engine="pyarrow", index=False)
        metrics = {"documents": len(jobs), "silver_rows": len(docs),
                   "sections_found": int((cov["status"] == "found").sum()) if len(cov) else 0,
                   "sections_missing": int((cov["status"] != "found").sum()) if len(cov) else 0}
        return docs, cov, metrics
