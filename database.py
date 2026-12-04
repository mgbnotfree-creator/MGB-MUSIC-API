import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection
from pymongo import ReturnDocument

import config

_client: Optional[AsyncIOMotorClient] = None


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _today_utc() -> str:
    return _now_utc().strftime("%Y-%m-%d")


def _new_key(prefix: str = "mgb") -> str:
    return f"{prefix}_{secrets.token_hex(20)}"


def get_client() -> AsyncIOMotorClient:
    global _client
    if _client is None:
        config.validate_env(["MONGO_URI"])
        _client = AsyncIOMotorClient(config.MONGO_URI, tz_aware=True)
    return _client


def users_col() -> AsyncIOMotorCollection:
    return get_client()["mgb_music_api"]["users"]


def keys_col() -> AsyncIOMotorCollection:
    return get_client()["mgb_music_api"]["api_keys"]


async def init_db() -> None:
    await users_col().create_index("user_id", unique=True)
    await keys_col().create_index("api_key", unique=True)
    await keys_col().create_index("owner_id")


async def ping_db() -> bool:
    await get_client().admin.command("ping")
    return True


async def get_or_create_user(user_id: int, name: str) -> Tuple[dict, dict]:
    """User ko register karta hai aur agar primary key nahi hai to auto-create karta hai."""
    is_owner = bool(config.OWNER_ID and user_id == config.OWNER_ID)
    role = "admin" if is_owner else "user"
    max_keys = 1000 if is_owner else config.DEFAULT_USER_MAX_KEYS
    max_limit = 100000 if is_owner else config.DEFAULT_USER_DAILY_LIMIT

    user = await users_col().find_one_and_update(
        {"user_id": user_id},
        {
            "$set": {"name": name},
            "$setOnInsert": {
                "user_id": user_id,
                "role": role,
                "can_issue_keys": True,
                "max_keys": max_keys,
                "max_limit_per_key": max_limit,
                "is_banned": False,
                "created_at": _now_utc(),
            },
        },
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    primary_key = await keys_col().find_one({"owner_id": user_id, "is_primary": True})
    if not primary_key:
        primary_key = await create_api_key(
            owner_id=user_id,
            label="Primary Key",
            daily_limit=user["max_limit_per_key"],
            valid_days=3650 if is_owner else config.DEFAULT_KEY_VALID_DAYS,
            is_primary=True,
            can_provision=True,
        )
    return user, primary_key


async def create_api_key(
    owner_id: int,
    label: str,
    daily_limit: int,
    valid_days: int = 30,
    is_primary: bool = False,
    can_provision: bool = False,
    issued_via_key: Optional[str] = None,
) -> dict:
    """Alag client ya music bot ke liye nayi unique API key banata hai."""
    now = _now_utc()
    doc = {
        "api_key": _new_key("mgb_master" if is_primary else "mgb_live"),
        "owner_id": owner_id,
        "label": label.strip()[:50] or "Client Key",
        "is_primary": is_primary,
        "can_provision": can_provision,
        "issued_via_key": issued_via_key,
        "daily_limit": max(1, daily_limit),
        "requests_today": 0,
        "total_requests": 0,
        "last_reset": _today_utc(),
        "is_active": True,
        "created_at": now,
        "expires_at": now + timedelta(days=max(1, valid_days)),
    }
    await keys_col().insert_one(doc)
    return doc


async def list_user_keys(owner_id: int) -> list[dict]:
    cursor = keys_col().find({"owner_id": owner_id}).sort("created_at", 1)
    return await cursor.to_list(length=200)


async def count_active_user_keys(owner_id: int) -> int:
    return await keys_col().count_documents({"owner_id": owner_id, "is_active": True})


async def revoke_key(owner_id: int, target_key: str, force_admin: bool = False) -> bool:
    query = {"api_key": target_key}
    if not force_admin:
        query["owner_id"] = owner_id
        query["is_primary"] = False
    res = await keys_col().update_one(query, {"$set": {"is_active": False}})
    return res.matched_count > 0


async def rotate_key(owner_id: int, target_key: str) -> Optional[str]:
    key_doc = await keys_col().find_one({"api_key": target_key, "owner_id": owner_id})
    if not key_doc:
        return None
    prefix = "mgb_master" if key_doc.get("is_primary") else "mgb_live"
    fresh_key = _new_key(prefix)
    await keys_col().update_one(
        {"_id": key_doc["_id"]},
        {"$set": {"api_key": fresh_key, "is_active": True}},
    )
    return fresh_key


async def validate_key_and_consume(
    api_key: str,
    consume_quota: bool = True,
) -> Tuple[Optional[dict], Optional[dict], Optional[str], int]:
    """Har API call par key, expiry, owner status aur daily quota atomically verify karta hai."""
    key_doc = await keys_col().find_one({"api_key": api_key})
    if not key_doc:
        return None, None, "Invalid API key.", 401

    if not key_doc.get("is_active", False):
        return None, None, "API key revoked ya inactive hai.", 403

    owner = await users_col().find_one({"user_id": key_doc["owner_id"]})
    if not owner or owner.get("is_banned", False):
        return None, None, "Account suspended hai.", 403

    now = _now_utc()
    if key_doc.get("expires_at") and now > _ensure_utc(key_doc["expires_at"]):
        return None, None, "API key expire ho chuki hai.", 403

    today = _today_utc()
    if key_doc.get("last_reset") != today:
        await keys_col().update_one(
            {"_id": key_doc["_id"]},
            {"$set": {"requests_today": 0, "last_reset": today}},
        )
        key_doc["requests_today"] = 0
        key_doc["last_reset"] = today

    if not consume_quota:
        return key_doc, owner, None, 200

    updated = await keys_col().find_one_and_update(
        {
            "_id": key_doc["_id"],
            "$expr": {"$lt": ["$requests_today", "$daily_limit"]},
        },
        {"$inc": {"requests_today": 1, "total_requests": 1}},
        return_document=ReturnDocument.AFTER,
    )
    if not updated:
        return None, None, "Daily request limit khatam ho gayi. Reset: 00:00 UTC.", 429

    return updated, owner, None, 200


async def promote_reseller(user_id: int, max_keys: int, max_limit_per_key: int) -> bool:
    res = await users_col().update_one(
        {"user_id": user_id},
        {
            "$set": {
                "role": "reseller",
                "can_issue_keys": True,
                "max_keys": max(1, max_keys),
                "max_limit_per_key": max(1, max_limit_per_key),
            }
        },
    )
    return res.matched_count > 0


async def update_key_plan(api_key: str, daily_limit: int, valid_days: int) -> bool:
    res = await keys_col().update_one(
        {"api_key": api_key},
        {
            "$set": {
                "daily_limit": max(1, daily_limit),
                "expires_at": _now_utc() + timedelta(days=max(1, valid_days)),
                "is_active": True,
            }
        },
    )
    return res.matched_count > 0


async def set_user_ban(user_id: int, banned: bool) -> bool:
    res = await users_col().update_one(
        {"user_id": user_id},
        {"$set": {"is_banned": banned}},
    )
    if res.matched_count > 0:
        await keys_col().update_many(
            {"owner_id": user_id},
            {"$set": {"is_active": not banned}},
        )
        return True
    return False


async def get_global_stats() -> dict:
    total_users = await users_col().count_documents({})
    resellers = await users_col().count_documents({"role": "reseller"})
    active_keys = await keys_col().count_documents({"is_active": True})
    pipeline = [{"$group": {"_id": None, "hits": {"$sum": "$total_requests"}}}]
    agg = await keys_col().aggregate(pipeline).to_list(length=1)
    total_hits = agg[0]["hits"] if agg else 0
    return {
        "total_users": total_users,
        "resellers": resellers,
        "active_keys": active_keys,
        "total_hits": total_hits,
    }
