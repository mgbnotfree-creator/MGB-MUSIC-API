"""MongoDB-based helpers replacing Redis.

Covers:
  - API token storage / lookup with 1-month (30-day) key expiry
  - Original Gmail web user accounts & plans (Free / ₹49 Starter / ₹149 Pro / ₹299 Ultra)
  - Per-user request counting (daily reset via TTL documents)
  - Stream URL caching (audio/video)
  - Served-media deduplication (song channel cache)
  - Failed request tracking
"""

import asyncio as _asyncio
import hashlib
import logging
import secrets
import string
from datetime import datetime, timedelta, timezone

from motor.motor_asyncio import AsyncIOMotorClient

from config import (
    ADMIN_EMAILS,
    ADMIN_IDS,
    ADMIN_LIMIT,
    DAILY_LIMIT,
    KEY_VALIDITY_DAYS,
    MONGO_DB_NAME,
    MONGO_URI,
    PLANS,
)

logger = logging.getLogger("mgb_music_api.mongo")

_clients: dict = {}  # id(loop) -> AsyncIOMotorClient


def _get_db():
    """Return a Motor database bound to the currently running event loop."""
    try:
        loop = _asyncio.get_running_loop()
        loop_id = id(loop)
    except RuntimeError:
        loop_id = 0

    if loop_id not in _clients:
        _clients[loop_id] = AsyncIOMotorClient(MONGO_URI)
    return _clients[loop_id][MONGO_DB_NAME]


# ── Collections ────────────────────────────────────────────────
def col_tokens():
    return _get_db().user_tokens


def col_web_users():
    return _get_db().web_users


def col_requests():
    return _get_db().user_requests


def col_stream_cache():
    return _get_db().stream_cache


def col_served_media():
    return _get_db().served_media


def col_failed():
    return _get_db().failed_requests


def col_failed_log():
    return _get_db().failed_log


async def ensure_indexes():
    """Create TTL + unique indexes once at startup."""
    await col_stream_cache().create_index("expire_at", expireAfterSeconds=0)
    await col_stream_cache().create_index("cache_key", unique=True)

    await col_requests().create_index("expire_at", expireAfterSeconds=0)
    await col_requests().create_index("user_id", unique=True)

    await col_tokens().create_index("user_id", unique=True)
    await col_tokens().create_index("token", unique=True)

    await col_web_users().create_index("user_id", unique=True)
    await col_web_users().create_index("email", unique=True)

    await col_served_media().create_index(
        [("video_id", 1), ("media_type", 1)], unique=True
    )

    await col_failed().create_index("user_id")
    await col_failed().create_index("expire_at", expireAfterSeconds=0)


# ── Utility ────────────────────────────────────────────────────

def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def generate_token(prefix: str = "mgb_") -> str:
    alphabet = string.ascii_letters + string.digits
    body = "".join(secrets.choice(alphabet) for _ in range(20))
    return f"{prefix}{body}" if prefix else body


def mask_token(token: str | None) -> str:
    if not token or token == "YOUR_TOKEN":
        return token or "YOUR_TOKEN"
    if len(token) <= 8:
        return "*" * len(token)
    return token[:6] + "*" * (len(token) - 10) + token[-4:]


def is_admin(user_id, email: str | None = None) -> bool:
    if email and email.strip().lower() in ADMIN_EMAILS:
        return True
    if user_id is None:
        return False
    s = str(user_id).strip()
    if s.isdigit():
        return int(s) in ADMIN_IDS
    if "@" in s and s.lower() in ADMIN_EMAILS:
        return True
    return False


def get_plan_config(plan_key: str | None) -> dict:
    return PLANS.get((plan_key or "free").strip().lower(), PLANS["free"])


def _normalize_uid(uid_str: str) -> int | str:
    s = str(uid_str).strip()
    return int(s) if s.isdigit() else s


# ── Token helpers (1-month / 30-day expiry enforced) ───────────

async def get_user_token_doc(user_id) -> dict | None:
    return await col_tokens().find_one({"user_id": str(user_id)})


async def get_user_token(user_id) -> str | None:
    doc = await get_user_token_doc(user_id)
    return doc["token"] if doc else None


async def get_user_token_display(user_id, is_grp: bool, default: str = "") -> str:
    token = await get_user_token(user_id)
    if not token:
        return default
    return mask_token(token) if is_grp else token


async def set_user_token(
    user_id,
    token: str,
    *,
    email: str | None = None,
    plan: str | None = None,
    daily_limit: int | None = None,
    validity_days: int = KEY_VALIDITY_DAYS,
    source: str = "telegram",
) -> dict:
    uid = str(user_id)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=max(1, int(validity_days)))

    existing = await col_tokens().find_one({"user_id": uid}) or {}
    web_user = await col_web_users().find_one({"user_id": uid}) if uid.startswith("google:") else None

    effective_email = (email or existing.get("email") or (web_user or {}).get("email") or "").strip().lower() or None
    effective_plan = plan or (web_user or {}).get("plan") or existing.get("plan") or "free"
    plan_expires_at = _as_utc((web_user or {}).get("plan_expires_at") or existing.get("plan_expires_at"))

    if effective_plan != "free" and plan_expires_at and plan_expires_at <= now:
        effective_plan = "free"
        plan_expires_at = None

    plan_cfg = get_plan_config(effective_plan)
    effective_limit = (
        int(daily_limit)
        if daily_limit is not None
        else (ADMIN_LIMIT if is_admin(uid, effective_email) else plan_cfg["daily_limit"])
    )
    key_cycle = int(existing.get("key_cycle", 0)) + 1

    update_fields = {
        "user_id": uid,
        "token": token,
        "email": effective_email,
        "plan": effective_plan,
        "daily_limit": effective_limit,
        "plan_expires_at": plan_expires_at,
        "source": source,
        "key_cycle": key_cycle,
        "created_at": now,
        "updated_at": now,
        "expires_at": expires_at,
    }
    await col_tokens().update_one(
        {"user_id": uid},
        {"$set": update_fields},
        upsert=True,
    )
    return update_fields


async def revoke_user_token(user_id) -> None:
    uid = str(user_id)
    doc = await col_tokens().find_one({"user_id": uid})
    if doc:
        await col_tokens().delete_many({"$or": [{"user_id": uid}, {"token": doc["token"]}]})


async def get_token_info(token: str | None) -> dict | None:
    """Lookup token and evaluate 1-month expiry & active plan limit."""
    if not token:
        return None
    doc = await col_tokens().find_one({"token": token})
    if not doc:
        return None

    now = datetime.now(timezone.utc)
    uid_str = str(doc["user_id"])
    email = doc.get("email")
    created_at = _as_utc(doc.get("created_at") or doc.get("updated_at")) or now
    expires_at = _as_utc(doc.get("expires_at"))
    if expires_at is None:
        expires_at = created_at + timedelta(days=KEY_VALIDITY_DAYS)

    expired = now >= expires_at
    seconds_left = max(0, int((expires_at - now).total_seconds()))
    days_left = (seconds_left + 86399) // 86400 if seconds_left > 0 else 0

    plan_key = (doc.get("plan") or "free").strip().lower()
    plan_expires_at = _as_utc(doc.get("plan_expires_at"))
    if plan_key != "free" and plan_expires_at and now >= plan_expires_at:
        plan_key = "free"

    plan_cfg = get_plan_config(plan_key)
    admin_flag = is_admin(uid_str, email)
    if admin_flag:
        limit = ADMIN_LIMIT
    elif plan_key == "free" and not uid_str.startswith("google:") and doc.get("daily_limit") is None:
        limit = DAILY_LIMIT
    else:
        limit = int(plan_cfg["daily_limit"])

    return {
        "user_id": _normalize_uid(uid_str),
        "user_id_str": uid_str,
        "token": doc["token"],
        "email": email,
        "plan": plan_key,
        "plan_name": plan_cfg["name"],
        "price_inr": plan_cfg["price_inr"],
        "daily_limit": limit,
        "is_admin": admin_flag,
        "created_at": created_at,
        "expires_at": expires_at,
        "expired": expired,
        "days_left": days_left,
        "seconds_left": seconds_left,
        "key_cycle": int(doc.get("key_cycle", 1)),
    }


async def get_user_by_token(token) -> int | str | None:
    info = await get_token_info(token)
    if not info or info["expired"]:
        return None
    return info["user_id"]


# ── Original Gmail Web Users & Monthly Key Generator ───────────

async def upsert_google_user(sub: str, email: str, name: str, picture: str) -> dict:
    uid = f"google:{sub}"
    email_clean = email.strip().lower()
    now = datetime.now(timezone.utc)
    await col_web_users().update_one(
        {"user_id": uid},
        {
            "$set": {
                "user_id": uid,
                "google_sub": sub,
                "email": email_clean,
                "name": name,
                "picture": picture,
                "last_login": now,
            },
            "$setOnInsert": {
                "plan": "free",
                "plan_expires_at": None,
                "created_at": now,
            },
        },
        upsert=True,
    )
    return await col_web_users().find_one({"user_id": uid})


async def get_web_user(user_id: str) -> dict | None:
    return await col_web_users().find_one({"user_id": str(user_id)})


async def get_web_user_by_email(email: str) -> dict | None:
    return await col_web_users().find_one({"email": email.strip().lower()})


async def generate_monthly_web_key(user_id: str, email: str) -> dict:
    """Generate a brand-new 1-month (30-day) API key for a Gmail-authenticated user."""
    uid = str(user_id)
    new_token = generate_token(prefix="mgb_")
    saved = await set_user_token(
        uid,
        new_token,
        email=email,
        validity_days=KEY_VALIDITY_DAYS,
        source="google",
    )
    return await get_token_info(saved["token"])


async def set_user_plan(identifier: str, plan_key: str, days: int = KEY_VALIDITY_DAYS) -> dict | None:
    """Upgrade/change plan by Gmail email or user_id (works for both Telegram & Web users)."""
    key = plan_key.strip().lower()
    if key not in PLANS:
        raise ValueError(f"Unknown plan '{plan_key}'. Valid plans: {', '.join(PLANS.keys())}")

    plan_cfg = PLANS[key]
    now = datetime.now(timezone.utc)
    plan_expires_at = None if key == "free" else now + timedelta(days=max(1, int(days)))
    ident = identifier.strip()

    uid = None
    email = None
    if "@" in ident:
        email = ident.lower()
        web_doc = await col_web_users().find_one({"email": email})
        if web_doc:
            uid = web_doc["user_id"]
        else:
            tok_doc = await col_tokens().find_one({"email": email})
            if tok_doc:
                uid = tok_doc["user_id"]
    else:
        uid = ident
        web_doc = await col_web_users().find_one({"user_id": uid})
        if web_doc:
            email = web_doc.get("email")

    if not uid:
        return None

    await col_web_users().update_one(
        {"user_id": uid},
        {"$set": {"plan": key, "plan_expires_at": plan_expires_at, "updated_at": now}},
    )

    tok_doc = await col_tokens().find_one({"user_id": uid})
    if tok_doc:
        new_limit = ADMIN_LIMIT if is_admin(uid, email) else plan_cfg["daily_limit"]
        await col_tokens().update_one(
            {"user_id": uid},
            {
                "$set": {
                    "plan": key,
                    "daily_limit": new_limit,
                    "plan_expires_at": plan_expires_at,
                    "updated_at": now,
                }
            },
        )

    return {
        "user_id": uid,
        "email": email,
        "plan": key,
        "plan_name": plan_cfg["name"],
        "price_inr": plan_cfg["price_inr"],
        "daily_limit": plan_cfg["daily_limit"],
        "plan_expires_at": plan_expires_at.isoformat() if plan_expires_at else None,
    }


# ── Request counting ───────────────────────────────────────────

def _midnight_utc() -> datetime:
    now = datetime.now(timezone.utc)
    return (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)


async def get_user_request_count(user_id) -> int:
    doc = await col_requests().find_one({"user_id": str(user_id)})
    return doc["count"] if doc else 0


async def set_user_request_count(user_id, count: int) -> None:
    uid = str(user_id)
    await col_requests().update_one(
        {"user_id": uid},
        {"$set": {"user_id": uid, "count": count, "expire_at": _midnight_utc()}},
        upsert=True,
    )


async def increment_user_requests(user_id) -> int:
    uid = str(user_id)
    doc = await col_requests().find_one_and_update(
        {"user_id": uid},
        {"$inc": {"count": 1}, "$setOnInsert": {"expire_at": _midnight_utc()}},
        upsert=True,
        return_document=True,
    )
    return doc["count"] if doc else 1


# ── Stream cache ───────────────────────────────────────────────

def _cache_key(url: str, prefix: str = "") -> str:
    return hashlib.md5((prefix + url).encode()).hexdigest()


async def cache_get_stream(url: str, prefix: str = "") -> str | None:
    key = _cache_key(url, prefix)
    doc = await col_stream_cache().find_one({"cache_key": key})
    if doc:
        logger.debug(f"[MONGO CACHE HIT] {prefix}{url[:80]}")
        return doc["stream_url"]
    return None


async def cache_set_stream(url: str, stream_url: str, prefix: str = "", ttl_seconds: int = 3600):
    key = _cache_key(url, prefix)
    expire_at = datetime.now(timezone.utc) + timedelta(seconds=ttl_seconds)
    await col_stream_cache().update_one(
        {"cache_key": key},
        {
            "$set": {
                "cache_key": key,
                "stream_url": stream_url,
                "expire_at": expire_at,
                "original_url": url[:200],
                "prefix": prefix,
            }
        },
        upsert=True,
    )
    logger.info(f"[MONGO CACHE WRITE] {prefix}{url[:80]} (ttl={ttl_seconds}s)")


async def cache_invalidate(url: str, prefix: str = ""):
    key = _cache_key(url, prefix)
    await col_stream_cache().delete_one({"cache_key": key})
    logger.info(f"[MONGO CACHE INVALIDATE] {prefix}{url[:80]}")


# ── Served media (song channel dedup) ─────────────────────────

async def is_served_media(video_id: str, media_type: str) -> bool:
    doc = await col_served_media().find_one({"video_id": video_id, "media_type": media_type})
    return doc is not None


async def add_served_media(video_id: str, link: str, media_type: str) -> bool:
    try:
        await col_served_media().insert_one({
            "video_id": video_id,
            "media_type": media_type,
            "link": link,
            "created_at": datetime.now(timezone.utc),
        })
        return True
    except Exception:
        return False


async def get_served_media(video_id: str, media_type: str) -> dict | None:
    return await col_served_media().find_one({"video_id": video_id, "media_type": media_type})


async def delete_served_media(video_id: str, media_type: str) -> bool:
    result = await col_served_media().delete_one({"video_id": video_id, "media_type": media_type})
    return result.deleted_count > 0


# ── Failed request tracking ────────────────────────────────────

async def increment_failed_requests(user_id, status_code: int, path: str, error_message: str = "") -> int:
    uid = str(user_id)
    doc = await col_failed().find_one_and_update(
        {"user_id": uid},
        {"$inc": {"count": 1}, "$setOnInsert": {"expire_at": _midnight_utc()}},
        upsert=True,
        return_document=True,
    )
    log_entry = {
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
        "user": uid,
        "status": status_code,
        "path": path,
        "error": (error_message or "")[:300],
    }
    await col_failed_log().insert_one(log_entry)
    count = await col_failed_log().count_documents({})
    if count > 100:
        oldest = await col_failed_log().find().sort("_id", 1).limit(count - 100).to_list(length=count - 100)
        ids = [d["_id"] for d in oldest]
        await col_failed_log().delete_many({"_id": {"$in": ids}})
    return doc["count"] if doc else 1


async def get_failed_request_count(user_id) -> int:
    doc = await col_failed().find_one({"user_id": str(user_id)})
    return doc["count"] if doc else 0


async def get_recent_errors(count: int = 20) -> list:
    cursor = col_failed_log().find().sort("_id", -1).limit(count)
    docs = await cursor.to_list(length=count)
    for d in docs:
        d.pop("_id", None)
    return docs


# ── Misc helpers ───────────────────────────────────────────────

def is_group_chat(chat_or_event) -> bool:
    try:
        from pyrogram.enums import ChatType
        chat = getattr(chat_or_event, "chat", None)
        if not chat and hasattr(chat_or_event, "message"):
            chat = getattr(chat_or_event.message, "chat", None)
        if not chat:
            return False
        return chat.type != ChatType.PRIVATE
    except Exception:
        return False
