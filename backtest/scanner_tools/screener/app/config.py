"""Central configuration: paths, timezone, constants."""

from __future__ import annotations

from pathlib import Path

import pytz

from app.paths import find_repo_root

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
# BACKEND_ROOT is within-package (app/ -> screener/) and moves with the package.
# REPO_ROOT is found by searching upward for the repo marker, never by counting
# levels: see app/paths.py for why.
BACKEND_ROOT: Path = Path(__file__).resolve().parent.parent
REPO_ROOT: Path = find_repo_root()

# The DuckDB store and dated reports are a derived cache kept outside the package,
# under the repo's data/ tree. See data/screener_cache/README.md.
DATA_DIR: Path = REPO_ROOT / "data" / "screener_cache"
APP_DATA_DIR: Path = BACKEND_ROOT / "app" / "data"

DB_PATH: Path = DATA_DIR / "screener.duckdb"
CONSTITUENTS_JSON: Path = APP_DATA_DIR / "nifty500_constituents.json"

# ---------------------------------------------------------------------------
# Timezone
# ---------------------------------------------------------------------------
IST = pytz.timezone("Asia/Kolkata")

# ---------------------------------------------------------------------------
# Market constants
# ---------------------------------------------------------------------------
BENCHMARK_TICKER: str = "^NSEI"
DEFAULT_LOOKBACK_DAYS: int = 5
FULL_BACKFILL_PERIOD: str = "2y"
STALE_THRESHOLD_DAYS: int = 7
CORPORATE_ACTION_TOLERANCE_PCT: float = 0.1
CORPORATE_ACTION_LOOKBACK_BARS: int = 30

# ---------------------------------------------------------------------------
# Concurrency
# ---------------------------------------------------------------------------
FETCH_CONCURRENCY: int = 10
BATCH_SIZE: int = 50

# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
ALLOWED_ORIGINS: list[str] = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]

# ---------------------------------------------------------------------------
# Scheduler
# ---------------------------------------------------------------------------
NIGHTLY_JOB_HOUR: int = 17  # 17:00 IST
NIGHTLY_JOB_MINUTE: int = 0
WEEKLY_JOB_HOUR: int = 6  # Sunday 06:00 IST
WEEKLY_JOB_MINUTE: int = 0
WEEKLY_JOB_DAY_OF_WEEK: str = "sun"
