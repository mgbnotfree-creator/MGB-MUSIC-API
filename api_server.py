import html
import logging
import re
import time
from collections import OrderedDict
from contextlib import asynccontextmanager
from typing import Any, Literal, Optional, Tuple

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import config
from database import (
    count_active_user_keys,
    create_api_key,
    init_db,
    list_user_keys,
    ping_db,
    revoke_key,
    rotate_key,
    validate_key_and_consume,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("mgb_api_server")

YOUTUBE_SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
YOUTUBE_VIDEOS_URL = "https://www.googleapis.com/youtube/v3/videos"
VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
ISO_DURATION_RE = re.compile(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


class TTLCache:
    def __init__(self, max_size: int = 1000, ttl_seconds: int = 600):
        self.max_size = max_size
        self.ttl = ttl_seconds
        self._store: OrderedDict[str, tuple[float, Any]] = OrderedDict()

    def get(self, key: str) -> Optional[Any]:
        item = self._store.get(key)
        if not item:
            return None
        expires_at, value = item
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return value

    def set(self, key: str, value: Any) -> None:
        self._store[key] = (time.monotonic() + self.ttl, value)
        self._store.move_to_end(key)
        while len(self._store) > self.max_size:
            self._store.popitem(last=False)


search_cache = TTLCache(max_size=800, ttl_seconds=600)
track_cache = TTLCache(max_size=1500, ttl_seconds=1800)


class CreateClientKeyRequest(BaseModel):
    client_name: str = Field(..., min_length=2, max_length=50, description="Client ya Bot ka naam")
    daily_limit: Optional[int] = Field(default=None, ge=1, description="Daily request quota")
    valid_days: int = Field(default=30, ge=1, le=365, description="Key validity days mein")


@asynccontextmanager
async def lifespan(app: FastAPI):
    config.validate_env(["YOUTUBE_API_KEY", "MONGO_URI"])
    await init_db()
    app.state.http = httpx.AsyncClient(timeout=httpx.Timeout(12.0))
    logger.info("MGB Music Bot API Server online hai.")
    try:
        yield
    finally:
        await app.state.http.aclose()
        logger.info("MGB Music Bot API Server cleanly shut down.")


app = FastAPI(
    title="MGB Music Bot API Platform",
    description="Multi-tenant Music Bot API + Automatic Client/Reseller Key Provisioning",
    version="3.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST", "DELETE", "PATCH"],
    allow_headers=["*"],
)


def _extract_key(
    api_key: Optional[str] = Query(default=None, description="MGB API Key"),
    x_api_key: Optional[str] = Header(default=None, alias="X-API-Key"),
) -> str:
    key = (x_api_key or api_key or "").strip()
    if not key:
        raise HTTPException(
            status_code=401,
            detail="API key required via 'X-API-Key' header ya 'api_key' query param.",
        )
    return key


async def auth_and_bill(
    response: Response,
    key: str = Depends(_extract_key),
) -> Tuple[dict, dict]:
    key_doc, owner, error, status = await validate_key_and_consume(key, consume_quota=True)
    if error:
        raise HTTPException(status_code=status, detail=error)

    remaining = max(0, key_doc["daily_limit"] - key_doc["requests_today"])
    response.headers["X-RateLimit-Limit"] = str(key_doc["daily_limit"])
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    if key_doc.get("expires_at"):
        response.headers["X-Key-Expires"] = key_doc["expires_at"].isoformat()
    return key_doc, owner


async def auth_master_key(
    key: str = Depends(_extract_key),
) -> Tuple[dict, dict]:
    key_doc, owner, error, status = await validate_key_and_consume(key, consume_quota=False)
    if error:
        raise HTTPException(status_code=status, detail=error)
    if not key_doc.get("can_provision", False) or not owner.get("can_issue_keys", False):
        raise HTTPException(
            status_code=403,
            detail="Is API key ko client sub-keys generate karne ki permission nahi hai. Apni Primary/Master key use karein.",
        )
    return key_doc, owner


def _best_thumbnail(thumbs: dict) -> str:
    for size in ("maxres", "high", "medium", "default"):
        if size in thumbs and thumbs[size].get("url"):
            return thumbs[size]["url"]
    return ""


def _parse_iso_duration(iso_str: str) -> Tuple[int, str]:
    if not iso_str or iso_str == "P0D":
        return 0, "LIVE"
    match = ISO_DURATION_RE.match(iso_str)
    if not match:
        return 0, "00:00"
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2) or 0)
    seconds = int(match.group(3) or 0)
    total = hours * 3600 + minutes * 60 + seconds
    if hours > 0:
        return total, f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return total, f"{minutes:02d}:{seconds:02d}"


async def _fetch_video_metadata(http: httpx.AsyncClient, video_id: str) -> dict:
    cached = track_cache.get(video_id)
    if cached is not None:
        return cached

    params = {
        "part": "snippet,contentDetails,statistics",
        "id": video_id,
        "key": config.YOUTUBE_API_KEY,
    }
    try:
        resp = await http.get(YOUTUBE_VIDEOS_URL, params=params)
    except httpx.RequestError as exc:
        logger.error("YouTube track fetch error: %s", exc)
        raise HTTPException(status_code=502, detail="YouTube API unreachable.")

    if resp.status_code == 403:
        raise HTTPException(status_code=503, detail="Upstream YouTube quota exceeded ya invalid key.")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"YouTube API error ({resp.status_code}).")

    items = resp.json().get("items", [])
    if not items:
        raise HTTPException(status_code=404, detail="Track nahi mila.")

    item = items[0]
    snippet = item.get("snippet", {})
    stats = item.get("statistics", {})
    details = item.get("contentDetails", {})
    dur_sec, dur_fmt = _parse_iso_duration(details.get("duration", ""))

    data = {
        "video_id": video_id,
        "title": html.unescape(snippet.get("title", "Untitled")),
        "channel": html.unescape(snippet.get("channelTitle", "Unknown")),
        "duration_sec": dur_sec,
        "duration": dur_fmt,
        "is_live": dur_fmt == "LIVE",
        "views": int(stats.get("viewCount", 0)),
        "thumbnail": _best_thumbnail(snippet.get("thumbnails", {})),
        "url": f"https://www.youtube.com/watch?v={video_id}",
    }
    track_cache.set(video_id, data)
    return data


@app.get("/")
async def root():
    return {
        "status": "online",
        "service": "MGB Music Bot API",
        "version": "3.0.0",
        "docs": f"{config.API_BASE_URL}/docs",
    }


@app.get("/health")
async def health():
    try:
        await ping_db()
        return {"status": "healthy", "database": "connected"}
    except Exception as exc:
        logger.error("DB health error: %s", exc)
        raise HTTPException(status_code=503, detail="Database disconnected")


@app.get("/api/v1/me")
async def key_info(key: str = Depends(_extract_key)):
    key_doc, owner, error, status = await validate_key_and_consume(key, consume_quota=False)
    if error:
        raise HTTPException(status_code=status, detail=error)
    return {
        "status": "success",
        "label": key_doc["label"],
        "role": owner["role"],
        "can_provision_subkeys": bool(key_doc.get("can_provision")),
        "daily_limit": key_doc["daily_limit"],
        "requests_today": key_doc["requests_today"],
        "remaining_today": max(0, key_doc["daily_limit"] - key_doc["requests_today"]),
        "total_requests": key_doc["total_requests"],
        "expires_at": key_doc["expires_at"].isoformat(),
    }


@app.get("/api/v1/search")
async def search_music(
    query: str = Query(..., min_length=1, max_length=120, description="Song ya video ka naam"),
    limit: int = Query(5, ge=1, le=10),
    music_only: bool = Query(True),
    auth: Tuple[dict, dict] = Depends(auth_and_bill),
):
    key_doc, _ = auth
    cache_key = f"{query.strip().lower()}:{limit}:{music_only}"
    cached = search_cache.get(cache_key)

    if cached is not None:
        return {
            "status": "success",
            "cached": True,
            "remaining_quota": max(0, key_doc["daily_limit"] - key_doc["requests_today"]),
            "results": cached,
        }

    params = {
        "part": "snippet",
        "q": query.strip(),
        "type": "video",
        "maxResults": limit,
        "key": config.YOUTUBE_API_KEY,
    }
    if music_only:
        params["videoCategoryId"] = "10"

    try:
        resp = await app.state.http.get(YOUTUBE_SEARCH_URL, params=params)
    except httpx.RequestError as exc:
        logger.error("YouTube search failed: %s", exc)
        raise HTTPException(status_code=502, detail="YouTube API unreachable.")

    if resp.status_code == 403:
        raise HTTPException(status_code=503, detail="Upstream YouTube quota exceeded ya invalid key.")
    if resp.status_code != 200:
        raise HTTPException(status_code=502, detail=f"YouTube API error ({resp.status_code}).")

    results = []
    for item in resp.json().get("items", []):
        vid = item.get("id", {}).get("videoId")
        snippet = item.get("snippet", {})
        if not vid:
            continue
        results.append(
            {
                "video_id": vid,
                "title": html.unescape(snippet.get("title", "Untitled")),
                "channel": html.unescape(snippet.get("channelTitle", "Unknown")),
                "published_at": snippet.get("publishedAt"),
                "thumbnail": _best_thumbnail(snippet.get("thumbnails", {})),
                "url": f"https://www.youtube.com/watch?v={vid}",
            }
        )

    search_cache.set(cache_key, results)
    return {
        "status": "success",
        "cached": False,
        "remaining_quota": max(0, key_doc["daily_limit"] - key_doc["requests_today"]),
        "results": results,
    }


@app.get("/api/v1/track/{video_id}")
async def get_track(
    video_id: str = Path(..., description="11-char YouTube Video ID"),
    auth: Tuple[dict, dict] = Depends(auth_and_bill),
):
    if not VIDEO_ID_RE.match(video_id):
        raise HTTPException(status_code=400, detail="Invalid video_id format.")

    key_doc, _ = auth
    track = await _fetch_video_metadata(app.state.http, video_id)
    return {
        "status": "success",
        "remaining_quota": max(0, key_doc["daily_limit"] - key_doc["requests_today"]),
        "track": track,
    }


@app.get("/api/v1/stream/{video_id}")
async def get_stream_payload(
    video_id: str = Path(..., description="11-char YouTube Video ID"),
    media_type: Literal["audio", "video"] = Query("audio"),
    auth: Tuple[dict, dict] = Depends(auth_and_bill),
):
    if not VIDEO_ID_RE.match(video_id):
        raise HTTPException(status_code=400, detail="Invalid video_id format.")

    key_doc, _ = auth
    track = await _fetch_video_metadata(app.state.http, video_id)

    ext = "mp4" if media_type == "video" else "m4a"
    stream_url = f"{config.MEDIA_CDN_BASE_URL}/{video_id}.{ext}" if config.MEDIA_CDN_BASE_URL else None

    return {
        "status": "success",
        "remaining_quota": max(0, key_doc["daily_limit"] - key_doc["requests_today"]),
        "media_type": media_type,
        "stream_url": stream_url,
        "track": track,
    }


@app.post("/api/v1/keys/create")
async def api_create_client_key(
    payload: CreateClientKeyRequest,
    auth: Tuple[dict, dict] = Depends(auth_master_key),
):
    master_key, owner = auth
    active_count = await count_active_user_keys(owner["user_id"])
    if active_count >= owner["max_keys"]:
        raise HTTPException(
            status_code=403,
            detail=f"Key slot limit ({owner['max_keys']}) poori ho chuki hai.",
        )

    requested_limit = payload.daily_limit or owner["max_limit_per_key"]
    if requested_limit > owner["max_limit_per_key"]:
        raise HTTPException(
            status_code=400,
            detail=f"Maximum {owner['max_limit_per_key']} daily_limit allowed hai.",
        )

    created = await create_api_key(
        owner_id=owner["user_id"],
        label=payload.client_name,
        daily_limit=requested_limit,
        valid_days=payload.valid_days,
        is_primary=False,
        can_provision=False,
        issued_via_key=master_key["api_key"],
    )

    return {
        "status": "success",
        "message": "Client API key automatically generate ho gayi hai.",
        "key_details": {
            "api_key": created["api_key"],
            "client_name": created["label"],
            "daily_limit": created["daily_limit"],
            "expires_at": created["expires_at"].isoformat(),
        },
        "slots_used": f"{active_count + 1}/{owner['max_keys']}",
    }


@app.get("/api/v1/keys/list")
async def api_list_client_keys(auth: Tuple[dict, dict] = Depends(auth_master_key)):
    _, owner = auth
    keys = await list_user_keys(owner["user_id"])
    return {
        "status": "success",
        "max_keys": owner["max_keys"],
        "keys": [
            {
                "api_key": k["api_key"],
                "label": k["label"],
                "is_primary": k.get("is_primary", False),
                "is_active": k.get("is_active", False),
                "daily_limit": k["daily_limit"],
                "requests_today": k["requests_today"],
                "total_requests": k["total_requests"],
                "expires_at": k["expires_at"].isoformat(),
            }
            for k in keys
        ],
    }


@app.delete("/api/v1/keys/revoke/{target_key}")
async def api_revoke_client_key(
    target_key: str,
    auth: Tuple[dict, dict] = Depends(auth_master_key),
):
    _, owner = auth
    ok = await revoke_key(owner["user_id"], target_key)
    if not ok:
        raise HTTPException(
            status_code=404,
            detail="Key nahi mili, aapki nahi hai, ya ye Primary key hai.",
        )
    return {"status": "success", "message": "Client API key revoke kar di gayi hai."}


@app.patch("/api/v1/keys/rotate/{target_key}")
async def api_rotate_client_key(
    target_key: str,
    auth: Tuple[dict, dict] = Depends(auth_master_key),
):
    _, owner = auth
    fresh = await rotate_key(owner["user_id"], target_key)
    if not fresh:
        raise HTTPException(status_code=404, detail="Key nahi mili ya aapki nahi hai.")
    return {"status": "success", "new_api_key": fresh}
