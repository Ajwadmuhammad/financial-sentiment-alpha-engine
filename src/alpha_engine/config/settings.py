"""Configuration models and loader using Pydantic and PyYAML.

Path resolution (portable, SRS §5.3):
  1. ``DATA_ROOT`` environment variable, if set.
  2. ``storage.data_root`` in the YAML config.
  3. Default: a ``FinancialSentimentData`` directory next to the project root
     (on the reference machine this is ``D:\\FinancialSentimentData``).

The config file is located via ``ALPHA_ENGINE_CONFIG`` or ``<project_root>/config/default.yaml``.
"""

import os
from pathlib import Path
from typing import List, Optional

import yaml
from pydantic import BaseModel, Field, model_validator

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "default.yaml"
DEFAULT_DATA_ROOT = PROJECT_ROOT.parent / "FinancialSentimentData"


class StorageConfig(BaseModel):
    data_root: Path = Field(default=DEFAULT_DATA_ROOT)
    bronze_dir: str = "bronze"
    silver_dir: str = "silver"
    gold_dir: str = "gold"
    cache_dir: str = "cache"
    logs_dir: str = "logs"

    @property
    def bronze_path(self) -> Path:
        return self.data_root / self.bronze_dir

    @property
    def silver_path(self) -> Path:
        return self.data_root / self.silver_dir

    @property
    def gold_path(self) -> Path:
        return self.data_root / self.gold_dir

    @property
    def cache_path(self) -> Path:
        return self.data_root / self.cache_dir

    @property
    def logs_path(self) -> Path:
        return self.data_root / self.logs_dir


class LoggingConfig(BaseModel):
    level: str = "INFO"
    format: str = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
    file_logging: bool = True


class HardwareConfig(BaseModel):
    device: str = "cpu"
    max_worker_threads: int = 2
    batch_size: int = 8
    quantization_enabled: bool = False


ROLLING = "rolling"


def us_market_today() -> str:
    """Today's date in New York (the market's calendar), as YYYY-MM-DD."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d")


class DateWindow(BaseModel):
    start_date: str
    end_date: str
    rolling: bool = False  # True when the YAML said end_date: "rolling" (monitoring mode)

    @model_validator(mode="after")
    def _resolve_rolling(self):
        if self.end_date == ROLLING:
            self.rolling = True
            self.end_date = us_market_today()
        return self

    def contains(self, date_str: str) -> bool:
        """True if a 'YYYY-MM-DD...' string falls inside the inclusive window."""
        d = str(date_str)[:10]
        return self.start_date <= d <= self.end_date


DEV_TICKERS = ["AAPL", "MSFT", "NVDA", "JPM", "AMZN", "XOM", "JNJ", "TSLA"]


def _universe_file_tickers(path: Path) -> List[str]:
    import csv
    with open(path, "r", encoding="utf-8") as fh:
        return [r["ticker"].upper() for r in csv.DictReader(fh)]


class UniverseConfig(BaseModel):
    # "development": the 8-stock subset; "evaluation": the 30-stock universe file (decision U-1)
    mode: str = "development"
    tickers: List[str] = list(DEV_TICKERS)
    universe_file: str = "config/universe_2019_top30.csv"
    benchmark: str = "SPY"

    @model_validator(mode="after")
    def _apply_mode(self):
        if self.mode == "evaluation":
            path = Path(self.universe_file)
            path = path if path.is_absolute() else PROJECT_ROOT / path
            self.tickers = _universe_file_tickers(path)
        return self

    @property
    def dev_tickers(self) -> List[str]:
        return list(DEV_TICKERS)
    # SRS §2.6: historical research period
    research_period: DateWindow = Field(
        default_factory=lambda: DateWindow(start_date="2019-01-01", end_date="2025-12-31")
    )
    # Data collected after the research period; never used for in-sample work
    extended_period: DateWindow = Field(
        default_factory=lambda: DateWindow(start_date="2026-01-01", end_date="2026-11-21")
    )

    @property
    def start_date(self) -> str:
        return self.research_period.start_date

    @property
    def end_date(self) -> str:
        return self.research_period.end_date


class EvaluationConfig(BaseModel):
    """Pre-registered evaluation design (SRS FR-23). Fixed before any results are produced."""
    seed: int = 42
    registered_on: str = "2026-11-26"
    in_sample: DateWindow = Field(default_factory=lambda: DateWindow(start_date="2019-01-01", end_date="2022-12-31"))
    out_of_sample: DateWindow = Field(default_factory=lambda: DateWindow(start_date="2023-01-01", end_date="2025-12-31"))
    final_holdout: DateWindow = Field(default_factory=lambda: DateWindow(start_date="2026-01-01", end_date="2026-11-21"))
    walk_forward_scheme: str = "expanding_yearly"
    horizons_trading_days: List[int] = [1, 3, 5, 10]


class SignalConfig(BaseModel):
    """Pre-declared signal construction (fixed 2026-11-27 before any signal result; not tuned)."""
    zscore_min_history: int = 30          # prior events per (source group, measure) before z-scores exist
    half_life_trading_days: float = 5.0   # exponential decay of event influence in the daily panel
    max_age_trading_days: int = 21        # events older than this no longer contribute (-> NaN, not 0)
    estimation_window: List[int] = [-250, -11]  # trading days relative to the event, for model betas
    min_estimation_obs: int = 120
    min_names_cross_section: int = 6      # minimum tickers with a signal for IC / quantiles / portfolios


class BacktestConfig(BaseModel):
    """Pre-declared backtest design (FR-19..FR-23). Primary specification fixed before results."""
    primary_signal: str = "combined"
    primary_holding_days: int = 5
    quantile: float = 1.0 / 3.0           # long top third, short bottom third
    gross_exposure: float = 1.0           # 0.5 long + 0.5 short, dollar neutral
    commission_bps: float = 1.0           # per unit of traded notional
    slippage_bps: float = 5.0             # per unit of traded notional
    borrow_bps_per_year: float = 50.0     # on short notional (general-collateral large caps)
    cost_sensitivity_bps: List[float] = [0.0, 6.0, 15.0, 30.0]  # total one-way cost scenarios
    walk_forward_grid_signals: List[str] = ["combined", "news", "sec"]
    walk_forward_grid_holding: List[int] = [1, 5, 10]


class SecConfig(BaseModel):
    forms: List[str] = ["10-K", "10-Q", "8-K"]
    rate_limit_rps: float = 6.0
    # SEC fair-access policy requires a real contact in the User-Agent.
    # Supplied via the SEC_USER_AGENT environment variable; never hard-coded.
    user_agent: Optional[str] = None


def load_dotenv(path: Path = PROJECT_ROOT / ".env") -> None:
    """Minimal .env reader (KEY=VALUE lines). Existing environment variables always win.

    Keeps credentials out of source code (SRS §3.4, NFR-03) without an extra dependency.
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


class AppConfig(BaseModel):
    environment: str = "development"
    storage: StorageConfig = Field(default_factory=StorageConfig)
    logging: LoggingConfig = Field(default_factory=LoggingConfig)
    hardware: HardwareConfig = Field(default_factory=HardwareConfig)
    universe: UniverseConfig = Field(default_factory=UniverseConfig)
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)
    signals: SignalConfig = Field(default_factory=SignalConfig)
    backtest: BacktestConfig = Field(default_factory=BacktestConfig)
    sec: SecConfig = Field(default_factory=SecConfig)

    @classmethod
    def load(cls, config_path: Optional[Path] = None) -> "AppConfig":
        """Load configuration from YAML, then apply environment-variable overrides."""
        load_dotenv()
        if config_path is None:
            env_cfg = os.getenv("ALPHA_ENGINE_CONFIG")
            config_path = Path(env_cfg) if env_cfg else DEFAULT_CONFIG_PATH

        loaded_dict: dict = {}
        if config_path and Path(config_path).exists():
            with open(config_path, "r", encoding="utf-8") as f:
                loaded_dict = yaml.safe_load(f) or {}

        data_root_env = os.getenv("DATA_ROOT")
        if data_root_env:
            loaded_dict.setdefault("storage", {})["data_root"] = data_root_env

        env_level = os.getenv("LOG_LEVEL")
        if env_level:
            loaded_dict.setdefault("logging", {})["level"] = env_level

        sec_ua = os.getenv("SEC_USER_AGENT")
        if sec_ua:
            loaded_dict.setdefault("sec", {})["user_agent"] = sec_ua

        return cls(**loaded_dict)
