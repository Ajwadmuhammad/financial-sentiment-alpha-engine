"""Unit tests for configuration and logging."""

import os
from pathlib import Path
import pytest
from alpha_engine.config.settings import AppConfig, StorageConfig, UniverseConfig
from alpha_engine.utils.logging import setup_logger


def test_default_config_loading():
    config = AppConfig.load()
    assert config.environment == "development"
    assert config.hardware.device == "cpu"
    assert config.hardware.max_worker_threads == 2
    # Decision U-1: evaluation universe of 30 stocks; the 8-stock development subset is retained
    assert config.universe.mode == "evaluation"
    assert len(config.universe.tickers) == 30 and len(set(config.universe.tickers)) == 30
    assert set(config.universe.dev_tickers) <= set(config.universe.tickers)
    assert len(config.universe.dev_tickers) == 8


def test_development_mode_uses_eight_stock_subset():
    u = UniverseConfig(mode="development")
    assert u.tickers == ["AAPL", "MSFT", "NVDA", "JPM", "AMZN", "XOM", "JNJ", "TSLA"]


def test_storage_paths_resolution():
    config = AppConfig.load()
    assert isinstance(config.storage.bronze_path, Path)
    assert config.storage.bronze_path.name == "bronze"
    assert config.storage.silver_path.name == "silver"
    assert config.storage.gold_path.name == "gold"
    assert config.storage.cache_path.name == "cache"
    assert config.storage.logs_path.name == "logs"


def test_logger_creation(tmp_path):
    config = AppConfig(
        storage=StorageConfig(data_root=tmp_path)
    )
    logger = setup_logger("test_logger", config=config, log_to_file=True)
    assert logger is not None
    logger.info("Test log message.")
    
    log_file = tmp_path / "logs" / "alpha_engine.log"
    assert log_file.exists()
    content = log_file.read_text(encoding="utf-8")
    assert "Test log message." in content
