"""Centralised configuration — MGB MUSIC API.

Values are read from environment variables. A local `.env` file is loaded
automatically at startup if present.
"""

import os
import re


def load_dotenv(dotenv_path=".env"):
    if os.path.exists(dotenv_path):
        with open(dotenv_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" in line:
                    key, val = line.split("=", 1)
                    key = key.strip()
                    val = val.strip().strip("'\"")
                    if key:
                        os.environ.setdefault(key, val)


# Load environment variables from .env file
load_dotenv()

# ── Branding & Links ───────────────────────────────────────────
API_NAME = os.environ.get("API_NAME", "MGB MUSIC API").strip() or "MGB MUSIC API"

OWNER_USERNAME = os.environ.get("OWNER_USERNAME", "MGB_NOT_FREE_1").strip().lstrip("@")
OWNER_URL = os.environ.get("OWNER_URL", f"https://t.me/{OWNER_USERNAME}").strip()

TG_GROUP = os.environ.get("TG_GROUP", "DEVIL_HOUSE_WELLCOM").strip().lstrip("@")
GROUP_URL = os.environ.get("GROUP_URL", f"https://t.me/{TG_GROUP}").strip()

TG_CHANNEL = os.environ.get("TG_CHANNEL", "mgb_coder_96").strip().lstrip("@")
CHANNEL_URL = os.environ.get("CHANNEL_URL", f"https://t.me/{TG_CHANNEL}").strip()

API_IMAGE = os.environ.get("API_IMAGE", "https://i.imgur.com/rSoSLNM.jpeg").strip()
GITHUB_URL = os.environ.get("GITHUB_URL", "https://github.com/mgbnotfree-creator/MGBMusic").strip()

# ── Telegram Bot ───────────────────────────────────────────────
API_ID = int(os.environ.get("API_ID", 2040))
API_HASH = os.environ.get("API_HASH", "b18441a1ff607e10a989891a5462e627")

# Main API bot token (for commands, status, admin)
BOT_TOKEN = os.environ.get("BOT_TOKEN")

# 2nd bot token used for fetching/uploading songs to channel
FETCH_BOT_TOKEN = os.environ.get("FETCH_BOT_TOKEN")

# Channel ID where songs are uploaded (numeric, e.g. -1001234567890)
SONG_CHANNEL_ID = int(os.environ.get("SONG_CHANNEL_ID", 0))

START_BOT = (
    os.environ.get("START_BOT", "true").strip().lower() in ("true", "1", "yes")
    and os.environ.get("ENABLE_BOT", "true").strip().lower() in ("true", "1", "yes")
)

# Accept both ADMIN_IDS and ADMIN_USER_IDS (comma or space separated)
_raw_admins = " ".join(
    filter(None, [os.environ.get("ADMIN_IDS", ""), os.environ.get("ADMIN_USER_IDS", "")])
)
ADMIN_IDS = sorted({int(x) for x in re.split(r"[\s,]+", _raw_admins.strip()) if x.isdigit()})

# ── MongoDB ────────────────────────────────────────────────────
MONGO_URI = os.environ.get("MONGO_URI", "mongodb://localhost:27017")
MONGO_DB_NAME = os.environ.get("MONGO_DB_NAME", "mgb_music_api")

# ── API Rate Limits ────────────────────────────────────────────
DAILY_LIMIT = int(os.environ.get("DAILY_LIMIT", 1000))
ADMIN_LIMIT = int(os.environ.get("ADMIN_LIMIT", 10000))

# ── Cookie-less tuning (all optional) ──────────────────────────
YTDLP_PLAYER_CLIENTS = os.environ.get("YTDLP_PLAYER_CLIENTS", "")
YTDLP_POT_URL = os.environ.get("YTDLP_POT_URL", "")

# ── Deployment Host & Base URL ─────────────────────────────────
API_HOST = os.environ.get("API_HOST", "0.0.0.0")
_raw_base = os.environ.get("BASE_URL", "http://127.0.0.1:8000").strip()
if _raw_base.lower().startswith("https://"):
    _raw_base = "https://" + _raw_base[8:]
elif _raw_base.lower().startswith("http://"):
    _raw_base = "http://" + _raw_base[7:]
elif _raw_base:
    _raw_base = "https://" + _raw_base
BASE_URL = (_raw_base if _raw_base else "http://127.0.0.1:8000").rstrip("/")

# ── Optional: Official YouTube Data API keys ───────────────────
YOUTUBE_API_KEYS = os.environ.get("YOUTUBE_API_KEYS", "")

# ── Optional: Subprocess & Concurrency Tuning ─────────────────
YTDLP_MAX_PROCS = int(os.environ.get("YTDLP_MAX_PROCS", str((os.cpu_count() or 2) * 2)))
WEB_CONCURRENCY = int(os.environ.get("WEB_CONCURRENCY", 1))

# ── Website Portal: Plans, Monthly Expiry & Original Gmail OAuth ─────────
KEY_VALIDITY_DAYS = int(os.environ.get("KEY_VALIDITY_DAYS", 30))

GOOGLE_CLIENT_ID = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
GOOGLE_CLIENT_SECRET = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
GOOGLE_REDIRECT_URI = os.environ.get("GOOGLE_REDIRECT_URI", "").strip()
ALLOW_ONLY_GMAIL = os.environ.get("ALLOW_ONLY_GMAIL", "true").strip().lower() in ("true", "1", "yes")

_raw_admin_emails = os.environ.get("ADMIN_EMAILS", "")
ADMIN_EMAILS = sorted({
    e.strip().lower()
    for e in re.split(r"[\s,]+", _raw_admin_emails.strip())
    if "@" in e
})

UPI_ID = os.environ.get("UPI_ID", "").strip()

import hashlib as _hashlib
_raw_secret = os.environ.get("SESSION_SECRET", "").strip()
if _raw_secret:
    SESSION_SECRET = _raw_secret
else:
    _seed = f"{BOT_TOKEN or 'mgb'}|{MONGO_URI}|{API_HASH}"
    SESSION_SECRET = _hashlib.sha256(_seed.encode("utf-8")).hexdigest()

PLANS = {
    "free": {
        "key": "free",
        "name": "Free Tier",
        "price_inr": 0,
        "period": "month",
        "daily_limit": int(os.environ.get("PLAN_FREE_LIMIT", 500)),
        "validity_days": KEY_VALIDITY_DAYS,
        "badge": "FREE",
        "featured": False,
        "tagline": "Test bots & personal music streaming",
        "features": [
            "500 API Requests / Day",
            "1 Month (30 Days) Key Validity",
            "Monthly New Key Generator (Gmail Login)",
            "YouTube, JioSaavn, Apple Music & Spotify",
            "Free /search, /trending & /suggest",
        ],
    },
    "starter_49": {
        "key": "starter_49",
        "name": "Starter Plan",
        "price_inr": 49,
        "period": "month",
        "daily_limit": int(os.environ.get("PLAN_49_LIMIT", 3000)),
        "validity_days": KEY_VALIDITY_DAYS,
        "badge": "MOST POPULAR",
        "featured": True,
        "tagline": "Best budget plan for active Telegram Music Bots",
        "features": [
            "3,000 API Requests / Day",
            "1 Month (30 Days) Key Validity",
            "Monthly New Key Generator Required",
            "Audio + Video /download & /stream Proxy",
            "ShizuMusic / PyTgCalls 100% Compatible",
        ],
    },
    "pro_149": {
        "key": "pro_149",
        "name": "Pro Plan",
        "price_inr": 149,
        "period": "month",
        "daily_limit": int(os.environ.get("PLAN_149_LIMIT", 12000)),
        "validity_days": KEY_VALIDITY_DAYS,
        "badge": "HIGH SPEED",
        "featured": False,
        "tagline": "Built for multi-group bots & fast playlists",
        "features": [
            "12,000 API Requests / Day",
            "1 Month (30 Days) Key Validity",
            "Monthly Key Renewal via Gmail Dashboard",
            "Playlist Extraction + /try Cache Support",
            "Priority Stream Resolver",
        ],
    },
    "ultra_299": {
        "key": "ultra_299",
        "name": "Ultra Bot Owner",
        "price_inr": 299,
        "period": "month",
        "daily_limit": int(os.environ.get("PLAN_299_LIMIT", 40000)),
        "validity_days": KEY_VALIDITY_DAYS,
        "badge": "MAX POWER",
        "featured": False,
        "tagline": "Heavy production traffic & multiple bots",
        "features": [
            "40,000 API Requests / Day",
            "1 Month (30 Days) Key Validity",
            "Dedicated Monthly Key Rotation",
            "All 4+ Platforms + Fast Proxy Stream",
            "Direct @MGB_NOT_FREE_1 Priority Support",
        ],
    },
}
