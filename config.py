import os
from dotenv import load_dotenv

load_dotenv()


def _get_int(key: str, default: int = 0) -> int:
    raw = os.getenv(key, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise RuntimeError(f"Environment variable '{key}' valid integer honi chahiye.") from exc


API_ID: int = _get_int("API_ID")
API_HASH: str = os.getenv("API_HASH", "").strip()
OWNER_ID: int = _get_int("OWNER_ID")

API_BOT_TOKEN: str = os.getenv("API_BOT_TOKEN", "").strip()
YOUTUBE_API_KEY: str = os.getenv("YOUTUBE_API_KEY", "").strip()
MONGO_URI: str = os.getenv("MONGO_URI", "").strip()

API_BASE_URL: str = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
MEDIA_CDN_BASE_URL: str = os.getenv("MEDIA_CDN_BASE_URL", "").rstrip("/")

DEFAULT_USER_DAILY_LIMIT: int = _get_int("DEFAULT_USER_DAILY_LIMIT", 500)
DEFAULT_USER_MAX_KEYS: int = _get_int("DEFAULT_USER_MAX_KEYS", 3)
DEFAULT_KEY_VALID_DAYS: int = _get_int("DEFAULT_KEY_VALID_DAYS", 30)


def validate_env(required_keys: list[str]) -> None:
    missing = [k for k in required_keys if not os.getenv(k, "").strip()]
    if missing:
        raise RuntimeError(f"Missing required .env variables: {', '.join(missing)}")
