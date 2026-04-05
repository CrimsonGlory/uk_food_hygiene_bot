"""Environment-driven configuration."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _path(key: str, default: str) -> Path:
    return Path(os.environ.get(key, default)).expanduser().resolve()


TELEGRAM_BOT_TOKEN: str = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
DATABASE_PATH: Path = _path("DATABASE_PATH", "./data/fhrs.sqlite3")
DATA_DIR: Path = _path("DATA_DIR", "./data")

# Matching thresholds (tunable)
MATCH_HIGH_MIN_SCORE: float = float(os.environ.get("MATCH_HIGH_MIN_SCORE", "82"))
MATCH_HIGH_GAP: float = float(os.environ.get("MATCH_HIGH_GAP", "8"))
MATCH_MEDIUM_MIN_SCORE: float = float(os.environ.get("MATCH_MEDIUM_MIN_SCORE", "62"))
MATCH_MAX_CANDIDATES_PREFILTER: int = int(os.environ.get("MATCH_MAX_CANDIDATES_PREFILTER", "400"))

# Default FHRS open data CSV (daily)
FHRS_CSV_URL: str = os.environ.get(
    "FHRS_CSV_URL",
    "https://safhrsprodstorage.blob.core.windows.net/opendatafileblobstorage/FHRS_All_en-GB.csv",
)
