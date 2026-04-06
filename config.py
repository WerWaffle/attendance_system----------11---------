import os
from pathlib import Path

BASE_DIR = Path(__file__).parent
DEFAULT_DB_PATH = BASE_DIR / "server" / "data" / "attendance.db"
DEFAULT_DATABASE_URL = f"sqlite:///{DEFAULT_DB_PATH}"
DEFAULT_CALENDAR_API_BASE = "https://calendar.kuzyak.in/api/calendar"


def _env(name: str, default: str) -> str:
    value = os.getenv(name)
    return value if value else default


def _env_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or value.strip() == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


DATABASE_URL = _env("DATABASE_URL", DEFAULT_DATABASE_URL)
CALENDAR_API_BASE = _env("CALENDAR_API_BASE", DEFAULT_CALENDAR_API_BASE).rstrip("/")
SQLALCHEMY_ECHO = _env_bool("SQLALCHEMY_ECHO", True)
SYNC_ON_STARTUP = _env_bool("SYNC_ON_STARTUP", True)
