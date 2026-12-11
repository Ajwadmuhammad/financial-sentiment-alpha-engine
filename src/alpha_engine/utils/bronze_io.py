"""Append-only Bronze storage helpers (SRS FR-07: preserve the original raw record).

Bronze files are never overwritten. Each ingestion run writes a new, timestamped snapshot:

    <dir>/<stem>.<YYYYMMDDTHHMMSSZ>.<ext>      e.g. AAPL_news.20261126T101500Z.json

Files written before Phase 4R use the legacy name ``<stem>.<ext>`` (e.g. ``AAPL_news.json``)
and are treated as the oldest version. Silver processing reads *all* versions and deduplicates.
"""

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

import pandas as pd

_STAMP_RE = re.compile(r"^\d{8}T\d{6}Z$")


def utc_stamp(now: Optional[datetime] = None) -> str:
    now = now or datetime.now(timezone.utc)
    return now.strftime("%Y%m%dT%H%M%SZ")


def snapshot_path(directory: Path, stem: str, ext: str, stamp: Optional[str] = None) -> Path:
    """Returns a new snapshot path. Raises FileExistsError rather than ever overwriting."""
    stamp = stamp or utc_stamp()
    if not _STAMP_RE.match(stamp):
        raise ValueError(f"Invalid snapshot stamp: {stamp}")
    path = Path(directory) / f"{stem}.{stamp}.{ext}"
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing Bronze file: {path}")
    return path


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".partial")
    with open(tmp, "wb") as f:
        f.write(data)
    if path.exists():  # re-check immediately before the rename
        tmp.unlink(missing_ok=True)
        raise FileExistsError(f"Refusing to overwrite existing Bronze file: {path}")
    os.replace(tmp, path)


def write_json_snapshot(directory: Path, stem: str, payload: Any, stamp: Optional[str] = None) -> Path:
    path = snapshot_path(directory, stem, "json", stamp)
    _atomic_write_bytes(path, json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"))
    return path


def write_parquet_snapshot(directory: Path, stem: str, df: pd.DataFrame, stamp: Optional[str] = None) -> Path:
    path = snapshot_path(directory, stem, "parquet", stamp)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".partial")
    df.to_parquet(tmp, engine="pyarrow", index=False)
    if path.exists():
        tmp.unlink(missing_ok=True)
        raise FileExistsError(f"Refusing to overwrite existing Bronze file: {path}")
    os.replace(tmp, path)
    return path


def write_bytes_snapshot(directory: Path, stem: str, ext: str, data: bytes, stamp: Optional[str] = None) -> Path:
    path = snapshot_path(directory, stem, ext, stamp)
    _atomic_write_bytes(path, data)
    return path


def list_versions(directory: Path, pattern_suffix: str) -> List[Path]:
    """All versions of Bronze files whose stem ends with ``pattern_suffix`` (e.g. '_news'),
    ordered oldest first: legacy un-stamped file(s) first, then snapshots by timestamp.

    ``pattern_suffix`` + extension, e.g. list_versions(dir, '_news.json').
    """
    directory = Path(directory)
    if not directory.exists():
        return []
    stem_suffix, ext = pattern_suffix.rsplit(".", 1)
    out = []
    for p in directory.glob(f"*{stem_suffix}*.{ext}"):
        if p.name.endswith(".partial"):
            continue
        parts = p.name[: -(len(ext) + 1)].split(".")
        base = parts[0]
        if not base.endswith(stem_suffix):
            continue
        if len(parts) == 1:
            out.append(("", p))
        elif len(parts) == 2 and _STAMP_RE.match(parts[1]):
            out.append((parts[1], p))
    return [p for _, p in sorted(out, key=lambda t: (t[0], t[1].name))]
