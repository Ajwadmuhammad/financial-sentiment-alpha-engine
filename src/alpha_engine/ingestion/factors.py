"""Fama-French daily factor ingestion (SRS FR-05 "required factor series"; used by FR-16).

Source: Kenneth R. French Data Library (Dartmouth), freely downloadable for research.
  * F-F_Research_Data_Factors_daily  -> Mkt-RF, SMB, HML, RF
  * F-F_Momentum_Factor_daily        -> Mom

Raw ZIPs are preserved in Bronze (append-only snapshots). Values are published in PERCENT;
Silver converts them to decimal returns. The library is revised periodically, so each
snapshot records its retrieval time.
"""

import io
import zipfile
from datetime import datetime, timezone
from typing import Dict, Optional

import pandas as pd

from alpha_engine.config.settings import AppConfig
from alpha_engine.utils.bronze_io import list_versions, utc_stamp, write_bytes_snapshot
from alpha_engine.utils.http_client import LedgeredHttpClient
from alpha_engine.utils.logging import setup_logger
from alpha_engine.utils.rate_limiter import RateLimiter

BASE = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/"
DATASETS = {
    "ff3_daily": "F-F_Research_Data_Factors_daily_CSV.zip",
    "mom_daily": "F-F_Momentum_Factor_daily_CSV.zip",
}


def parse_french_daily_csv(raw_zip: bytes) -> pd.DataFrame:
    """Parses a French-library daily CSV ZIP into a DataFrame indexed by date (values in percent)."""
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
        name = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        text = zf.read(name).decode("latin-1")
    header, rows = None, []
    for line in text.splitlines():
        cells = [c.strip() for c in line.split(",")]
        if header is None:
            if len(cells) > 1 and cells[0] == "" and any(c for c in cells[1:]):
                header = cells[1:]
            continue
        if len(cells[0]) == 8 and cells[0].isdigit():
            rows.append([cells[0]] + cells[1:1 + len(header)])
        elif rows:  # data block ended (copyright footer etc.)
            break
    if header is None or not rows:
        raise ValueError("Unrecognised French-library CSV layout")
    df = pd.DataFrame(rows, columns=["date"] + header)
    df["date"] = pd.to_datetime(df["date"], format="%Y%m%d")
    for c in header:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


class FamaFrenchIngestor:
    def __init__(self, config: Optional[AppConfig] = None, client: Optional[LedgeredHttpClient] = None):
        self.config = config or AppConfig.load()
        self.logger = setup_logger("fama_french", config=self.config)
        self.bronze_dir = self.config.storage.bronze_path / "factors"
        cache = self.config.storage.cache_path
        self.client = client or LedgeredHttpClient(
            ledger_path=cache / "request_ledger" / "factors.jsonl", cache_dir=None,
            rate_limiter=RateLimiter(max_per_second=1.0))

    def ingest(self) -> Dict[str, str]:
        stamp = utc_stamp()
        out = {}
        for key, fname in DATASETS.items():
            r = self.client.get(BASE + fname, headers={"User-Agent": "AlphaEngineResearch/1.0"},
                                use_cache=False, source="fama_french")
            if not r.ok:
                self.logger.error(f"Fama-French download failed for {fname}: {r.error}")
                out[key] = f"failed: {r.error}"
                continue
            parse_french_daily_csv(r.content)  # validate before storing
            path = write_bytes_snapshot(self.bronze_dir, key, "zip", r.content, stamp)
            out[key] = str(path)
            self.logger.info(f"Stored {fname} -> {path.name}")
        return out

    def build_silver(self) -> pd.DataFrame:
        """Latest snapshot of each dataset -> silver_factors_daily.parquet (decimal returns)."""
        frames = []
        for key in DATASETS:
            versions = list_versions(self.bronze_dir, f"{key}.zip")
            if not versions:
                raise FileNotFoundError(f"No Bronze snapshot for {key}; run ingest() first")
            df = parse_french_daily_csv(versions[-1].read_bytes()).set_index("date")
            frames.append(df)
        f = pd.concat(frames, axis=1, join="inner")
        f.columns = [c.strip().replace("-", "_").replace(" ", "_").lower() for c in f.columns]
        f = f.rename(columns={"mkt_rf": "mkt_rf", "mom": "mom"}) / 100.0
        start = self.config.universe.research_period.start_date
        end = self.config.universe.extended_period.end_date
        f = f.loc[start:end].reset_index()
        f["trading_date"] = f["date"].dt.strftime("%Y-%m-%d")
        f["source"] = "Kenneth_French_Data_Library"
        f["units"] = "decimal_daily_return"
        f["built_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        out = self.config.storage.silver_path / "silver_factors_daily.parquet"
        f.to_parquet(out, engine="pyarrow", index=False)
        self.logger.info(f"Silver factors: {len(f)} days {f['trading_date'].min()}..{f['trading_date'].max()}")
        return f
