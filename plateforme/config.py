"""Per-computer settings; no personal path belongs in the shared sources."""
from pathlib import Path
import os

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]


def database_path(value=None, default=None) -> Path:
    # An explicit --db/app argument takes precedence over environment and .env.
    load_dotenv(ROOT / ".env", override=False)
    configured = value if value is not None else os.getenv("TMDB_DB_PATH")
    path = Path(configured).expanduser() if configured else Path(default or ROOT / "data_tmdb/output/catalogue_tmdb_20000.sqlite3")
    return (path if path.is_absolute() else ROOT / path).resolve()
