"""Entity mapping directory for company and ticker identification (SRS FR-08).

The evaluation universe (decision U-1) is loaded from ``config/universe_2019_top30.csv``
(30 stocks: the 8-stock development subset + 22 selected by a pre-declared rule from S&P 500
membership on 2019-01-01). The market benchmark SPY is always included.

A company may have several SEC CIKs over the study period (e.g. reorganised into a new holding
company); ``ciks`` lists all of them, primary first.
"""

import csv
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional

from pydantic import BaseModel

UNIVERSE_FILE = Path(__file__).resolve().parents[3] / "config" / "universe_2019_top30.csv"


class CompanyEntity(BaseModel):
    ticker: str
    company_name: str
    cik: str
    sector: str
    asset_class: str = "equity"
    is_benchmark: bool = False
    ciks: List[str] = []
    aliases: List[str] = []
    dev_subset: bool = False
    ticker_2019: Optional[str] = None
    sp500_member_2019: Optional[bool] = None


BENCHMARK = CompanyEntity(ticker="SPY", company_name="SPDR S&P 500 ETF Trust", cik="0000884394",
                          sector="Market Benchmark", asset_class="etf", is_benchmark=True,
                          ciks=["0000884394"])


@lru_cache(maxsize=4)
def load_universe(path: Path = UNIVERSE_FILE) -> Dict[str, CompanyEntity]:
    out: Dict[str, CompanyEntity] = {}
    with open(path, "r", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            ciks = [c.strip().zfill(10) for c in str(r["cik"]).split(";") if c.strip()]
            out[r["ticker"].upper()] = CompanyEntity(
                ticker=r["ticker"].upper(), company_name=r["company_name"], cik=ciks[0], ciks=ciks,
                sector=r["sector"], aliases=[a.strip() for a in r.get("aliases", "").split("|") if a.strip()],
                dev_subset=str(r.get("dev_subset")).lower() == "true", ticker_2019=r.get("ticker_2019"),
                sp500_member_2019=str(r.get("sp500_member_2019_01_01")).lower() == "true")
    out["SPY"] = BENCHMARK
    return out


DEVELOPMENT_ENTITIES: Dict[str, CompanyEntity] = load_universe()
CIK_TO_ENTITY: Dict[str, CompanyEntity] = {c: e for e in DEVELOPMENT_ENTITIES.values() for c in (e.ciks or [e.cik])}


class EntityMapper:
    """Provides validated entity lookup by ticker or CIK."""

    @staticmethod
    def get_by_ticker(ticker: str) -> Optional[CompanyEntity]:
        return DEVELOPMENT_ENTITIES.get(ticker.upper())

    @staticmethod
    def get_by_cik(cik: str) -> Optional[CompanyEntity]:
        return CIK_TO_ENTITY.get(str(cik).strip().zfill(10))

    @staticmethod
    def is_valid_universe_ticker(ticker: str) -> bool:
        return ticker.upper() in DEVELOPMENT_ENTITIES

    @staticmethod
    def universe_tickers(dev_only: bool = False) -> List[str]:
        return [t for t, e in DEVELOPMENT_ENTITIES.items()
                if not e.is_benchmark and (e.dev_subset or not dev_only)]
