"""Centralized logging configuration for alpha_engine."""

import logging
import sys
from pathlib import Path
from typing import Optional
from alpha_engine.config.settings import AppConfig


_LOGGER_INITIALIZED = False


def setup_logger(
    name: str = "alpha_engine",
    config: Optional[AppConfig] = None,
    log_to_file: bool = True
) -> logging.Logger:
    """Configures and returns a centralized logger with console and file handlers."""
    global _LOGGER_INITIALIZED
    logger = logging.getLogger(name)

    if config is None:
        config = AppConfig.load()

    level = getattr(logging, config.logging.level.upper(), logging.INFO)
    logger.setLevel(level)

    if not logger.handlers:
        formatter = logging.Formatter(config.logging.format)

        # Console Stream Handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(level)
        console_handler.setFormatter(formatter)
        logger.addHandler(console_handler)

        # File Handler
        if log_to_file and config.logging.file_logging:
            logs_dir = config.storage.logs_path
            logs_dir.mkdir(parents=True, exist_ok=True)
            log_file = logs_dir / "alpha_engine.log"
            file_handler = logging.FileHandler(log_file, encoding="utf-8")
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            logger.addHandler(file_handler)

    return logger
