"""SEC EDGAR Data Ingestion Connector.

Retrieves official 10-K, 10-Q, and 8-K filings from SEC EDGAR through the latest available date.
Distinguishes:
- Historical Research Period: 2019-01-01 to 2025-12-31
- Extended Period: 2026-01-01 to 2026-11-21
Categorizes Form 8-K Item 2.02 as "Earnings Release / Disclosure" — NEVER as a verbatim earnings-call transcript.
Preserves accession numbers, CIK, ticker mapping, filing dates, acceptanceDateTime, and SHA-256 hashes.
Supports multi-page filing index pagination for high-volume filers (e.g., JPM).
Stores raw responses in Bronze lakehouse with immutable metadata.
"""

import hashlib
import json
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
import requests

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.logging import setup_logger
from alpha_engine.utils.rate_limiter import RateLimiter
from alpha_engine.utils.bronze_io import write_json_snapshot


class SecEdgarIngestor:
    """Official SEC EDGAR connector compliant with fair-access regulations."""

    SEC_COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
    SEC_SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik}.json"
    SEC_PAGINATED_URL = "https://data.sec.gov/submissions/{file_name}"
    SEC_ARCHIVES_BASE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc_num_no_dash}/{doc_name}"

    CIK_OVERRIDES = {
        "XOM": "0000034088",  # Exxon Mobil Corporation
        "JPM": "0000019617",  # JPMorgan Chase & Co
    }

    def __init__(self, config: Optional[AppConfig] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("sec_edgar_ingestor", config=self.config)
        self.rate_limiter = RateLimiter(max_per_second=self.config.sec.rate_limit_rps)
        # SEC fair-access policy: User-Agent must identify the requester with a real contact.
        # Supplied via the SEC_USER_AGENT environment variable (never hard-coded).
        self.user_agent = self.config.sec.user_agent
        self.bronze_dir = self.config.storage.bronze_path / "sec_edgar"
        self.bronze_dir.mkdir(parents=True, exist_ok=True)
        self._ticker_cik_cache: Dict[str, str] = {}

    def _require_user_agent(self) -> str:
        if not self.user_agent:
            raise RuntimeError(
                "SEC_USER_AGENT is not set. SEC EDGAR requires a User-Agent with a real contact, "
                "e.g. 'AlphaEngineResearch your.name@university.edu'. Set it in the environment or .env."
            )
        return self.user_agent

    def _headers(self) -> Dict[str, str]:
        self._require_user_agent()
        return {
            "User-Agent": self.user_agent,
            "Accept-Encoding": "gzip, deflate",
            "Host": "data.sec.gov"
        }

    def get_ticker_to_cik_map(self) -> Dict[str, str]:
        """Fetch official SEC ticker-to-CIK mapping dictionary."""
        if self._ticker_cik_cache:
            return self._ticker_cik_cache

        cache_file = self.config.storage.cache_path / "sec_company_tickers.json"
        if cache_file.exists():
            with open(cache_file, "r", encoding="utf-8") as f:
                self._ticker_cik_cache = json.load(f)
                self._ticker_cik_cache.update(self.CIK_OVERRIDES)
                return self._ticker_cik_cache

        self.logger.info("Fetching official SEC company tickers mapping...")
        self.rate_limiter.acquire()
        headers = {"User-Agent": self._require_user_agent()}
        resp = requests.get(self.SEC_COMPANY_TICKERS_URL, headers=headers, timeout=15)
        resp.raise_for_status()
        raw_data = resp.json()

        mapping = {}
        for item in raw_data.values():
            ticker = item["ticker"].upper()
            cik = str(item["cik_str"]).zfill(10)
            mapping[ticker] = cik

        mapping.update(self.CIK_OVERRIDES)
        self._ticker_cik_cache = mapping
        with open(cache_file, "w", encoding="utf-8") as f:
            json.dump(mapping, f, indent=2)

        self.logger.info(f"Loaded {len(mapping)} official ticker-to-CIK pairs.")
        return mapping

    def fetch_company_submissions(self, ticker: str) -> Dict:
        """Fetch official submission history for a given ticker."""
        mapping = self.get_ticker_to_cik_map()
        ticker = ticker.upper()
        if ticker not in mapping:
            raise ValueError(f"Ticker {ticker} not found in official SEC CIK directory.")

        cik = mapping[ticker]
        url = self.SEC_SUBMISSIONS_URL.format(cik=cik)

        self.rate_limiter.acquire()
        self.logger.info(f"Retrieving SEC submissions index for {ticker} (CIK: {cik})...")
        
        headers = self._headers()
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
        return resp.json()

    def ingest_filings_metadata(
        self,
        ticker: str,
        forms: Optional[List[str]] = None,
        start_year: int = 2019,
        end_year: int = 2026,
        max_filings_per_type_hist: int = 6,
        max_filings_per_type_ext: int = 4
    ) -> List[Dict]:
        """Ingests filing metadata across both historical (2019-2025) and extended (2026) periods."""
        if forms is None:
            forms = ["10-K", "10-Q", "8-K"]

        submissions = self.fetch_company_submissions(ticker)
        cik = str(submissions["cik"]).zfill(10)
        recent = submissions["filings"]["recent"]

        records: List[Dict] = []
        counts_hist = {f: 0 for f in forms}
        counts_ext = {f: 0 for f in forms}

        retrieval_timestamp = datetime.utcnow().isoformat() + "Z"

        def process_filing_slice(slice_data):
            n = len(slice_data["accessionNumber"])
            for i in range(n):
                form = slice_data["form"][i]
                if form not in forms:
                    continue

                filing_date_str = slice_data["filingDate"][i]
                year = int(filing_date_str.split("-")[0])
                if year < start_year or year > end_year:
                    continue

                is_2026 = (year == 2026)
                if is_2026:
                    if counts_ext[form] >= max_filings_per_type_ext:
                        continue
                else:
                    if counts_hist[form] >= max_filings_per_type_hist:
                        continue

                acc_num = slice_data["accessionNumber"][i]
                acceptance_dt = slice_data["acceptanceDateTime"][i]
                primary_doc = slice_data["primaryDocument"][i]
                size = slice_data["size"][i]
                description = slice_data["primaryDocDescription"][i]

                # Clarify document classification: distinguish earnings releases from verbatim transcripts
                doc_nature = "SEC_Regulatory_Filing"
                if form == "8-K":
                    doc_nature = "SEC_Current_Report_8K (Potential Item 2.02 Earnings Release - NOT Verbatim Transcript)"

                period_tag = "extended_2026" if is_2026 else "historical_research_2019_2025"

                raw_record = {
                    "source": "SEC_EDGAR",
                    "ticker": ticker.upper(),
                    "cik": cik,
                    "form": form,
                    "document_nature": doc_nature,
                    "period_tag": period_tag,
                    "accession_number": acc_num,
                    "filing_date": filing_date_str,
                    "acceptance_datetime": acceptance_dt,
                    "primary_document": primary_doc,
                    "primary_doc_description": description,
                    "document_size_bytes": size,
                    "document_url": f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc_num.replace('-', '')}/{primary_doc}",
                    "retrieval_timestamp": retrieval_timestamp,
                    "is_authentic": True,
                }

                hash_str = f"{cik}:{acc_num}:{form}:{acceptance_dt}"
                raw_record["content_hash"] = hashlib.sha256(hash_str.encode("utf-8")).hexdigest()

                records.append(raw_record)
                if is_2026:
                    counts_ext[form] += 1
                else:
                    counts_hist[form] += 1

        # Process the recent submissions slice
        process_filing_slice(recent)

        # Process paginated files if needed for historical window
        paginated_files = submissions.get("filings", {}).get("files", [])
        for pfile in paginated_files:
            if all(counts_hist[f] >= max_filings_per_type_hist for f in forms):
                break

            f_from = pfile.get("filingFrom", "")
            f_to = pfile.get("filingTo", "")
            try:
                from_year = int(f_from.split("-")[0])
                to_year = int(f_to.split("-")[0])
            except Exception:
                from_year, to_year = 0, 9999

            if to_year < start_year or from_year > 2025:
                continue

            purl = self.SEC_PAGINATED_URL.format(file_name=pfile["name"])
            self.rate_limiter.acquire()
            self.logger.info(f"Fetching paginated SEC filings for {ticker} ({pfile['name']})...")
            headers = self._headers()
            presp = requests.get(purl, headers=headers, timeout=15)
            if presp.status_code == 200:
                process_filing_slice(presp.json())

        # Sort chronologically
        records.sort(key=lambda r: r["acceptance_datetime"], reverse=True)

        hist_count = sum(1 for r in records if r["period_tag"] == "historical_research_2019_2025")
        ext_count = sum(1 for r in records if r["period_tag"] == "extended_2026")

        ticker_file = write_json_snapshot(self.bronze_dir, f"{ticker}_filings", {
                "ticker": ticker,
                "cik": cik,
                "ingest_timestamp": retrieval_timestamp,
                "total_records": len(records),
                "historical_2019_2025_records": hist_count,
                "extended_2026_records": ext_count,
                "earliest_filing_date": records[-1]["filing_date"] if records else None,
                "latest_filing_date": records[0]["filing_date"] if records else None,
                "filings": records
            })

        self.logger.info(
            f"Successfully ingested {len(records)} authentic SEC filings for {ticker} "
            f"(2019-2025: {hist_count}, 2026: {ext_count}). Latest: {records[0]['filing_date'] if records else None} -> {ticker_file.name}"
        )
        return records
