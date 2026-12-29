from fastapi import FastAPI, Query, Request, HTTPException, Depends
from fastapi.responses import JSONResponse, RedirectResponse, HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
import time
import asyncio
import logging
import datetime
import hashlib
import base64
import threading
from typing import Optional
import uvicorn
import inspect
from fastapi.routing import APIRoute
from fastapi.params import Depends as DependsParam
from pydantic.fields import FieldInfo
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from starlette.routing import Match
from starlette.responses import Response

from config import (
    DAILY_LIMIT,
    ADMIN_LIMIT,
    API_NAME,
    OWNER_USERNAME,
    OWNER_URL,
    GROUP_URL,
    CHANNEL_URL,
    API_IMAGE,
    GITHUB_URL,
    BASE_URL,
    PLANS,
    KEY_VALIDITY_DAYS,
    UPI_ID,
)
from utils.url_validation import validate_youtube_target

# ── MongoDB-backed helpers ─────────────────────────────────────────────────
from utils.mongo_tools import (
    ensure_indexes,
    generate_token, is_admin,
    get_user_token, get_user_token_doc, set_user_token, revoke_user_token,
    get_user_by_token, get_token_info, get_plan_config,
    upsert_google_user, get_web_user, generate_monthly_web_key, set_user_plan,
    get_user_request_count, increment_user_requests,
    increment_failed_requests,
)
from utils.stream_jobs import (
    ensure_stream_job_indexes,
    job_get as _mongo_job_get,
    job_set_nx as _mongo_job_set_nx,
    job_update as _mongo_job_update,
)

import os as _os
import json as _json


# ─────────────────────────── FastAPI ───────────────────────────

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not _os.getenv("TESTING"):
        try:
            from utils.logging_config import setup_json_logging
            setup_json_logging()
        except Exception as e:
            logging.warning(f"[STARTUP] Logging init skipped: {e}")

        try:
            await ensure_indexes()
            await ensure_stream_job_indexes()
            logging.info("[STARTUP] MongoDB indexes ensured")
        except Exception as e:
            logging.warning(f"[STARTUP] MongoDB index init error: {e}")

        try:
            from config import FETCH_BOT_TOKEN, SONG_CHANNEL_ID
            if FETCH_BOT_TOKEN and SONG_CHANNEL_ID:
                from utils.song_channel import ensure_fetch_bot
                await ensure_fetch_bot()
                logging.info("[STARTUP] Fetch bot (2nd bot) connected")
        except Exception as e:
            logging.warning(f"[STARTUP] Fetch bot init skipped: {e}")

    yield

    try:
        from utils.innertube import close_client as close_innertube
        await close_innertube()
    except Exception:
        pass
    try:
        from utils.stream_proxy import close_client as close_proxy
        await close_proxy()
    except Exception:
        pass


app = FastAPI(
    title=API_NAME,
    description=f"{API_NAME} — High-speed YouTube & Multi-Platform Music Stream API with Telegram Bot",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Rate limiting free paths
FREE_PATHS = frozenset([
    "/", "/api", "/api/plans", "/search", "/trending", "/suggest", "/health",
    "/rate-limit-status", "/docs", "/redoc", "/openapi.json", "/metrics",
    "/favicon.ico", "/favicon.svg",
    "/auth/google/login", "/auth/google/callback", "/auth/me", "/auth/logout",
    "/api/web/key/generate", "/api/admin/setplan",
])

_FREE_PREFIXES = (
    "/stream/resolver/",
    "/stream/proxy/",
)

# ─────────────────────────── Stream Job Storage (MongoDB) ─────────────────────

from utils.bounded_cache import BoundedCache

_STREAM_TTL = 14400  # 4 hours
_JOB_MEMO_TTL = 5.0
_JOB_MEMO = BoundedCache(maxsize=2048, ttl=_JOB_MEMO_TTL)

_JOB_EVENTS = BoundedCache(maxsize=4096)
_JOB_FAILED = BoundedCache(maxsize=2048, ttl=20.0)
_ACTIVE_EXTRACTIONS: set[str] = set()
_REFRESH_WAIT_S = 20.0
_CROSS_REPLICA_POLL_S = 2.0


def _job_event(stream_id: str) -> asyncio.Event:
    ev = _JOB_EVENTS.get(stream_id)
    if ev is None:
        ev = asyncio.Event()
        _JOB_EVENTS[stream_id] = ev
    return ev


async def _job_get(stream_id: str) -> Optional[dict]:
    cached = _JOB_MEMO.get(stream_id)
    if cached is not None:
        return dict(cached)
    job = await _mongo_job_get(stream_id)
    if job and job.get("extracted_url"):
        _JOB_MEMO[stream_id] = dict(job)
    return job


def _job_publish_local(stream_id: str, job: dict) -> None:
    _JOB_FAILED.pop(stream_id, None)
    _JOB_MEMO[stream_id] = dict(job)
    _job_event(stream_id).set()


def _job_forget_local(stream_id: str) -> None:
    _JOB_MEMO.pop(stream_id, None)
    _JOB_FAILED.pop(stream_id, None)
    _job_event(stream_id).clear()


async def _job_set(stream_id: str, job: dict, *, only_if_exists: bool = False) -> bool:
    ok = await _mongo_job_update(stream_id, job, only_if_exists=only_if_exists)
    if only_if_exists and not ok:
        return False
    if job.get("extracted_url"):
        _job_publish_local(stream_id, job)
    else:
        _job_forget_local(stream_id)
    return True


def _encode_stream_id(url: str, mode: str) -> str:
    key = f"{mode}:{url}"
    return base64.urlsafe_b64encode(hashlib.sha256(key.encode()).digest()).decode().rstrip("=")


def _start_background_extraction(stream_id: str, url: str, mode: str):
    if stream_id in _ACTIVE_EXTRACTIONS:
        return
    _ACTIVE_EXTRACTIONS.add(stream_id)
    _JOB_FAILED.pop(stream_id, None)
    _job_event(stream_id).clear()

    async def extract():
        succeeded = False
        try:
            if mode == "video":
                from utils.cache_manager import get_video_stream
                stream_url = await get_video_stream(url)
            else:
                from utils.cache_manager import get_stream
                stream_url = await get_stream(url)

            if stream_url:
                succeeded = True
                job = {
                    "url": url,
                    "mode": mode,
                    "extracted_url": stream_url,
                    "extracted_time": time.time(),
                }
                _job_publish_local(stream_id, job)
                if await _job_set(stream_id, job, only_if_exists=True):
                    logging.info(f"[STREAM_RESOLVER] Extracted {mode} URL for {stream_id}")
                else:
                    logging.info(f"[STREAM_RESOLVER] Job {stream_id} expired before extraction finished")
            else:
                logging.error(f"[STREAM_RESOLVER] Extraction returned empty URL for {stream_id}")
        except Exception as e:
            logging.error(f"[STREAM_RESOLVER] Failed to extract {mode}: {e}")
        finally:
            _ACTIVE_EXTRACTIONS.discard(stream_id)
            if not succeeded:
                _JOB_FAILED[stream_id] = True
            _job_event(stream_id).set()

    asyncio.create_task(extract())


def _resolve_mode(mode: str) -> str:
    return "video" if str(mode).lower() in ("video", "stream", "muxed") else "audio"


async def _ensure_stream_job(url: str, mode: str) -> str:
    validate_youtube_target(url)
    resolved_mode = _resolve_mode(mode)
    stream_id = _encode_stream_id(url, resolved_mode)

    created = await _mongo_job_set_nx(stream_id, url, resolved_mode)
    if created:
        _job_forget_local(stream_id)
        _start_background_extraction(stream_id, url, resolved_mode)
    else:
        job = await _job_get(stream_id)
        if job is not None and job["extracted_url"] is None:
            _start_background_extraction(stream_id, url, resolved_mode)

    return stream_id


async def _await_extracted(stream_id: str, timeout: float = 45.0) -> Optional[dict]:
    job = await _job_get(stream_id)
    if job is None or job.get("extracted_url") or _JOB_FAILED.get(stream_id):
        return job

    event = _job_event(stream_id)
    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            await asyncio.wait_for(event.wait(), timeout=min(_CROSS_REPLICA_POLL_S, remaining))
        except (asyncio.TimeoutError, TimeoutError):
            pass
        job = await _job_get(stream_id)
        if job is None or job.get("extracted_url") or _JOB_FAILED.get(stream_id):
            break
    return job


_REFRESH_LOCKS = BoundedCache(maxsize=1024)


def _refresh_lock(stream_id: str) -> asyncio.Lock:
    lock = _REFRESH_LOCKS.get(stream_id)
    if lock is None:
        lock = asyncio.Lock()
        _REFRESH_LOCKS[stream_id] = lock
    return lock


async def _refresh_stream_url(stream_id: str, job: dict) -> Optional[dict]:
    url, mode = job.get("url"), job.get("mode")
    if not url or not mode:
        return None

    dead_url = job.get("extracted_url")
    async with _refresh_lock(stream_id):
        current = await _job_get(stream_id)
        if current and current.get("extracted_url") not in (None, dead_url):
            return current

        try:
            from utils.cache_manager import invalidate
            await invalidate(url, "video:" if mode == "video" else "audio:")
        except Exception as e:
            logging.error(f"[STREAM_PROXY] Cache invalidation failed for {stream_id}: {e}")

        pending = dict(job)
        pending["extracted_url"] = None
        pending["extracted_time"] = None
        await _job_set(stream_id, pending)

        _start_background_extraction(stream_id, url, mode)
        return await _await_extracted(stream_id, timeout=_REFRESH_WAIT_S)


def _make_https_url(url_obj) -> str:
    if hasattr(url_obj, "replace") and not isinstance(url_obj, str):
        return str(url_obj.replace(scheme="https"))
    s = str(url_obj)
    if s.startswith("http://"):
        return "https://" + s[7:]
    return s


def _make_temp_proxy(request: Request, stream_id: str) -> str:
    if BASE_URL and BASE_URL.startswith(("http://", "https://")) and "0.0.0.0" not in BASE_URL:
        return f"{BASE_URL}/stream/resolver/{stream_id}"
    try:
        return str(request.url_for("stream_resolver", stream_id=stream_id))
    except Exception:
        return f"{BASE_URL}/stream/resolver/{stream_id}"


async def _make_temp_redirect(request: Request, url: str, mode: str = "video") -> str:
    stream_id = await _ensure_stream_job(url, mode)
    return _make_temp_proxy(request, stream_id)


async def _resolve_stream_url_for_info(request: Request, url: str, redirect: bool = True) -> str:
    stream_id = await _ensure_stream_job(url, "video")
    return _make_temp_proxy(request, stream_id)


async def _proxy_stream_response(target_url: str, request: Request, started: Optional[float] = None) -> Response:
    from utils.stream_proxy import proxy_stream
    return await proxy_stream(
        target_url,
        range_header=request.headers.get("range"),
        user_agent=request.headers.get("user-agent"),
        started=started,
    )


def _token_from_request(request: Request) -> Optional[str]:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None
    x_key = request.headers.get("x-api-key", "").strip()
    if x_key:
        return x_key
    for k in ("token", "api_key", "key"):
        v = (request.query_params.get(k) or "").strip()
        if v:
            return v
    return None


async def get_current_user(token: Optional[str] = Query(None)):
    if not token:
        return None
    try:
        user_id = await get_user_by_token(token)
        return user_id
    except Exception:
        return None


_UNRESOLVED = object()


async def require_token(request: Request):
    user_id = getattr(request.state, "auth_user_id", _UNRESOLVED)
    if user_id is _UNRESOLVED:
        user_id = await get_current_user(_token_from_request(request))
    if not user_id:
        raise HTTPException(
            status_code=401,
            detail={
                "error": "Token required",
                "message": "Get your token from the MGB MUSIC API Telegram bot via /start and send it as 'Authorization: Bearer <token>'",
            },
        )
    return user_id


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.url.path in FREE_PATHS or any(
            request.url.path.startswith(prefix) for prefix in _FREE_PREFIXES
        ):
            return await call_next(request)

        token = _token_from_request(request)
        token_info = await get_token_info(token)

        if token_info and token_info["expired"]:
            return JSONResponse(
                status_code=401,
                content={
                    "error": "API key expired",
                    "message": (
                        f"Your {KEY_VALIDITY_DAYS}-day (1 month) API key has expired. "
                        f"Login with Gmail on {API_NAME} website to generate a new monthly key."
                    ),
                    "expired_at": token_info["expires_at"].isoformat(),
                },
            )

        user_id = token_info["user_id"] if token_info else None
        request.state.auth_user_id = user_id
        request.state.token_info = token_info

        if not user_id:
            required_args, optional_args = get_arguments_for_request(request)
            return JSONResponse(
                status_code=401,
                content=jsonable_encoder({
                    "error": "Token required",
                    "message": f"Login with Gmail at {API_NAME} website (or /start on Telegram bot) to generate your 1-month API key.",
                    "required_arguments": required_args,
                    "optional_arguments": optional_args,
                }),
            )

        user_limit = token_info["daily_limit"]
        new_count = await increment_user_requests(user_id)

        if new_count > user_limit:
            return JSONResponse(
                status_code=429,
                content={
                    "error": "Daily limit exceeded",
                    "plan": token_info["plan_name"],
                    "message": f"Limit: {user_limit} req/day ({token_info['plan_name']}). Upgrade to ₹49/mo Starter Plan for 3,000 req/day.",
                    "remaining_requests": 0,
                    "reset_time": "Resets at midnight UTC",
                },
            )

        response = await call_next(request)

        if response.status_code >= 400:
            try:
                body_chunks = []
                async for chunk in response.body_iterator:
                    body_chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode())
                body_bytes = b"".join(body_chunks)

                error_msg = ""
                try:
                    payload = _json.loads(body_bytes)
                    error_msg = payload.get("error", "") or payload.get("detail", "") or payload.get("message", "")
                    if isinstance(error_msg, dict):
                        error_msg = error_msg.get("error", "") or error_msg.get("message", "") or str(error_msg)
                except Exception:
                    error_msg = body_bytes[:300].decode(errors="replace")

                await increment_failed_requests(
                    user_id,
                    status_code=response.status_code,
                    path=request.url.path,
                    error_message=str(error_msg),
                )

                from starlette.responses import Response as StarletteResponse
                response = StarletteResponse(
                    content=body_bytes,
                    status_code=response.status_code,
                    headers=dict(response.headers),
                    media_type=response.media_type,
                )
            except Exception:
                pass

        remaining = max(0, user_limit - new_count)
        reset_ts = int(
            datetime.datetime.combine(
                datetime.date.today() + datetime.timedelta(days=1),
                datetime.time.min,
            ).timestamp()
        )
        response.headers["X-RateLimit-Limit"] = str(user_limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(reset_ts)
        if token_info:
            response.headers["X-Plan"] = str(token_info["plan"])
            response.headers["X-Key-Expires-At"] = token_info["expires_at"].isoformat()

        return response


def clean_type_name(annotation) -> str:
    if annotation == inspect.Parameter.empty:
        return "any"
    origin = getattr(annotation, "__origin__", None)
    if origin is not None:
        args = getattr(annotation, "__args__", [])
        non_none_args = [arg for arg in args if arg is not type(None)]
        if len(non_none_args) == 1:
            return clean_type_name(non_none_args[0])
        elif len(non_none_args) > 1:
            return " | ".join(clean_type_name(arg) for arg in non_none_args)
    name = getattr(annotation, "__name__", str(annotation))
    if name == "str":
        return "string"
    if name == "int":
        return "integer"
    if name == "bool":
        return "boolean"
    if name == "float":
        return "number"
    return name


def get_endpoint_args(route: APIRoute):
    required_args = {}
    optional_args = {}
    sig = inspect.signature(route.endpoint)
    for name, param in sig.parameters.items():
        if param.annotation in (Request, Response) or name in ("request", "response"):
            continue
        if isinstance(param.default, DependsParam):
            continue
        param_type = clean_type_name(param.annotation)
        description = ""
        param_in = "query"
        if f"{{{name}}}" in route.path:
            param_in = "path"
        if isinstance(param.default, FieldInfo):
            is_req = param.default.is_required()
            default_val = param.default.default
            if default_val == ... or default_val.__class__.__name__ == "PydanticUndefined":
                default_val = None
            description = param.default.description or ""
            from fastapi.params import Query as QParam, Path, Header, Cookie, Body
            if isinstance(param.default, Path):
                param_in = "path"
            elif isinstance(param.default, QParam):
                param_in = "query"
            elif isinstance(param.default, Header):
                param_in = "header"
            elif isinstance(param.default, Cookie):
                param_in = "cookie"
            elif isinstance(param.default, Body):
                param_in = "body"
        else:
            is_req = (param.default == inspect.Parameter.empty)
            default_val = None if is_req else param.default
        info = {"type": param_type, "in": param_in}
        if description:
            info["description"] = description
        if is_req:
            required_args[name] = info
        else:
            info["default"] = default_val
            optional_args[name] = info
    return required_args, optional_args


def get_arguments_for_request(request: Request):
    required_args = {}
    optional_args = {}
    route = request.scope.get("route")
    if not route:
        for r in request.app.routes:
            match, _ = r.matches(request.scope)
            if match == Match.FULL:
                route = r
                break
    if route and isinstance(route, APIRoute):
        required_args, optional_args = get_endpoint_args(route)
    return required_args, optional_args


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    required_args, optional_args = get_arguments_for_request(request)
    return JSONResponse(
        status_code=422,
        content=jsonable_encoder({
            "error": "Validation Error",
            "message": "The endpoint was used incorrectly. Please verify the arguments below.",
            "details": exc.errors(),
            "endpoint": request.url.path,
            "required_arguments": required_args,
            "optional_arguments": optional_args,
        }),
    )


app.add_middleware(RateLimitMiddleware)


@app.middleware("http")
async def _metrics_middleware(request: Request, call_next):
    from utils import metrics
    start = time.time()
    response = await call_next(request)
    route = request.scope.get("route")
    path = getattr(route, "path", request.url.path)
    metrics.record(request.method, path, response.status_code, time.time() - start)
    return response


_ASSET_DIR = _os.path.dirname(__file__)

_FAVICON_ICO_B64 = (
    "AAABAAEAAQEAAAEAGAAoAAAAFgAAACgAAAABAAAAAgAAAAEAGAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=="
)

_FAVICON_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
    '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
    '<stop offset="0%" stop-color="#2563eb"/><stop offset="100%" stop-color="#ef4444"/>'
    '</linearGradient></defs>'
    '<rect width="32" height="32" rx="8" fill="url(#g)"/>'
    '<polygon points="12,9 24,16 12,23" fill="#ffffff"/>'
    "</svg>"
)


def _render_website_html(request: Request) -> str:
    template_path = _os.path.join(_ASSET_DIR, "templates", "index.html")
    public_base = str(request.base_url).rstrip("/") if request else BASE_URL
    if _os.path.isfile(template_path):
        with open(template_path, "r", encoding="utf-8") as f:
            raw = f.read()
        return (
            raw.replace("__API_NAME__", API_NAME)
            .replace("__API_IMAGE__", API_IMAGE)
            .replace("__OWNER_USERNAME__", OWNER_USERNAME)
            .replace("__OWNER_URL__", OWNER_URL)
            .replace("__GROUP_URL__", GROUP_URL)
            .replace("__CHANNEL_URL__", CHANNEL_URL)
            .replace("__GITHUB_URL__", GITHUB_URL)
            .replace("__BASE_URL__", public_base)
            .replace("__UPI_ID__", UPI_ID)
            .replace("__KEY_VALIDITY_DAYS__", str(KEY_VALIDITY_DAYS))
            .replace("__GOOGLE_CONFIGURED__", "true" if is_google_oauth_configured() else "false")
        )
    return f"<h1>{API_NAME}</h1><p>API is online. Visit <a href='/docs'>/docs</a>.</p>"


def _api_info_payload() -> dict:
    return {
        "name": API_NAME,
        "version": "2026.12.28-vps",
        "owner": f"@{OWNER_USERNAME}",
        "owner_url": OWNER_URL,
        "image": API_IMAGE,
        "supported_platforms": [
            "YouTube", "Apple Music", "Amazon Music",
            "SoundCloud", "JioSaavn", "Spotify",
        ],
        "endpoints": {
            "/": "HTML Website & API Playground (FREE)",
            "/api": "JSON API Overview (FREE)",
            "/search": "Search songs (FREE)",
            "/trending": "Get trending music (FREE)",
            "/suggest": "Get suggestions (FREE)",
            "/stream": "Get stream URL (token required)",
            "/stream/redirect": "Instant redirect URL for pytgcall (token required)",
            "/download": "ShizuMusic / Shruti / Zefron compatible stream endpoint (token/api_key required)",
            "/info": "Search + stream URL in one call (token required)",
            "/playlist": "Get playlist songs (token required)",
            "/try": "Download + upload song to channel (token required)",
            "/health": "Health check (FREE)",
            "/rate-limit-status": "Check your rate limit",
        },
        "links": {
            "owner": OWNER_URL,
            "group": GROUP_URL,
            "channel": CHANNEL_URL,
            "github": GITHUB_URL,
        },
        "free_endpoints": ["/", "/api", "/search", "/trending", "/suggest", "/health"],
        "auth": "Get your personal API token from the Telegram bot via /start",
    }


@app.get("/favicon.ico", include_in_schema=False)
async def favicon_ico():
    ico_bytes = base64.b64decode(_FAVICON_ICO_B64 + "==")
    return Response(content=ico_bytes, media_type="image/x-icon")


@app.get("/favicon.svg", include_in_schema=False)
async def favicon_svg():
    return Response(content=_FAVICON_SVG, media_type="image/svg+xml")


@app.get("/metrics")
async def metrics_endpoint():
    from utils import metrics
    return Response(content=metrics.render(), media_type="text/plain; version=0.0.4")


# ─────────────────────────── Endpoints ───────────────────────────

@app.get("/")
async def read_root(request: Request):
    accept = (request.headers.get("accept") or "").lower()
    if "text/html" in accept or "*/*" in accept and "application/json" not in accept:
        return HTMLResponse(content=_render_website_html(request))
    return JSONResponse(content=_api_info_payload())


@app.get("/api")
async def read_api_json():
    """Always return JSON API metadata."""
    return JSONResponse(content=_api_info_payload())


@app.get("/search")
async def search_songs(
    q: str = Query(..., description="Search query"),
    limit: int = Query(5, description="Number of results", ge=1, le=20),
    method: str = Query("scrape", description="Search method: 'scrape' (free) or 'api' (YouTube Data API)"),
):
    """Search YouTube for songs — FREE (no token required)"""
    start_time = time.time()
    try:
        if method == "api":
            try:
                from utils.youtube_api import fetch_results as yt_api_fetch
                results = await yt_api_fetch(q, limit=limit)
                elapsed = round(time.time() - start_time, 2)
                return JSONResponse(content={
                    "query": q,
                    "method": "youtube_data_api",
                    "results": results,
                    "total_results": len(results),
                    "time_taken": f"{elapsed} sec",
                })
            except ImportError:
                pass

        from utils.search_service import fetch_results
        data = await fetch_results(q, limit=limit)
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={
            "query": q,
            "method": "scrape",
            "results": data.get("main_results", []),
            "suggested": data.get("suggested", []),
            "total_results": len(data.get("main_results", [])),
            "time_taken": f"{elapsed} sec",
        })
    except Exception as e:
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={"error": str(e), "time_taken": f"{elapsed} sec"}, status_code=400)


@app.get("/stream/redirect")
async def stream_redirect(
    request: Request,
    q: str = Query(..., description="YouTube video URL"),
    mode: str = Query("video", description="Stream mode: 'video' or 'audio'"),
    token: Optional[str] = Query(None, description="Your API token"),
    user_id: int | str = Depends(require_token),
):
    """Get instant redirect URL for streaming (pytgcall friendly!)."""
    resolved_mode = _resolve_mode(mode)
    stream_id = await _ensure_stream_job(q, resolved_mode)
    return RedirectResponse(url=_make_temp_proxy(request, stream_id), status_code=307)


@app.get("/stream/resolver/{stream_id}", name="stream_resolver")
@app.get("/stream/proxy/{stream_id}", name="stream_proxy_by_id")
async def stream_resolver(request: Request, stream_id: str):
    """Resolver endpoint for proxied streaming."""
    started = time.monotonic()
    job = await _await_extracted(stream_id)
    if job is None:
        return JSONResponse(
            content={"error": "Stream not found", "hint": "Use /stream or /stream/redirect to get a valid URL"},
            status_code=404,
        )
    if not job.get("extracted_url"):
        return JSONResponse(
            content={"error": "Failed to extract stream URL", "url": job.get("url")},
            status_code=500,
        )

    resp = await _proxy_stream_response(job["extracted_url"], request, started=started)

    if resp.status_code in (403, 410):
        logging.info(f"[STREAM_PROXY] Got {resp.status_code} from upstream for {stream_id}, refreshing...")
        refreshed_job = await _refresh_stream_url(stream_id, job)
        new_url = (refreshed_job or {}).get("extracted_url")
        if new_url and new_url != job["extracted_url"]:
            resp = await _proxy_stream_response(new_url, request, started=started)
        else:
            logging.warning(f"[STREAM_PROXY] Refresh for {stream_id} produced no new URL")

    return resp


@app.get("/stream")
async def get_stream_url(
    request: Request,
    q: str = Query(..., description="YouTube video URL or supported music platform URL"),
    redirect: bool = Query(False, description="Return a temporary redirect URL instead of the final stream URL"),
    mode: str = Query("video", description="Stream mode: 'video' or 'audio'"),
    token: Optional[str] = Query(None, description="API token (or pass Authorization: Bearer <token>)"),
    user_id: int | str = Depends(require_token),
):
    """Get proxied stream URL for a YouTube / multi-platform track."""
    validate_youtube_target(q)
    start_time = time.time()
    try:
        resolved_mode = _resolve_mode(mode)
        stream_id = await _ensure_stream_job(q, resolved_mode)
        stream_url = _make_temp_proxy(request, stream_id)
        elapsed = round(time.time() - start_time, 2)

        if redirect:
            return JSONResponse(content={
                "url": q,
                "redirect_url": stream_url,
                "stream_url": None,
                "time_taken": f"{elapsed} sec",
            })
        return JSONResponse(content={
            "url": q,
            "stream_url": stream_url,
            "time_taken": f"{elapsed} sec",
        })
    except Exception as e:
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={"error": str(e), "time_taken": f"{elapsed} sec"}, status_code=400)


@app.get("/info")
async def video_info(
    request: Request,
    q: str = Query(..., description="YouTube video URL or search query"),
    max_results: int = Query(1, description="Max results for search queries", ge=1, le=10),
    redirect: bool = Query(True, description="Return a temporary redirect URL"),
    token: Optional[str] = Query(None, description="API token (or pass Authorization: Bearer <token>)"),
    user_id: int | str = Depends(require_token),
):
    """Get video info + stream URL (token required)"""
    validate_youtube_target(q)
    start_time = time.time()

    def extract_video_id_from_url(value: str) -> str | None:
        from urllib.parse import urlparse, parse_qs
        parsed = urlparse(value)
        if "youtu.be" in parsed.netloc:
            candidate = parsed.path.strip("/")
            return candidate or None
        if "youtube.com" in parsed.netloc:
            query_id = parse_qs(parsed.query).get("v", [None])[0]
            if query_id:
                return query_id
        return None

    async def _fetch_metadata(vid: str) -> dict:
        try:
            from utils.innertube import metadata as innertube_metadata
            res = await innertube_metadata(vid)
            if isinstance(res, dict) and res.get("title"):
                return res
        except Exception:
            pass
        try:
            from utils.search_service import fetch_results
            s_data = await fetch_results(vid, limit=1)
            items = s_data.get("main_results") or []
            if items:
                item = items[0]
                return {
                    "title": item.get("title"),
                    "duration": item.get("duration"),
                    "channel_name": item.get("channel"),
                    "views": item.get("views"),
                    "video_id": item.get("video_id") or vid,
                    "thumbnail": item.get("thumbnail"),
                }
        except Exception:
            pass
        return {}

    try:
        import re
        yt_url_pattern = re.compile(r"(youtube\.com|youtu\.be)")
        is_url = bool(yt_url_pattern.search(q))

        if is_url:
            video_id = extract_video_id_from_url(q)
            metadata_task = asyncio.create_task(_fetch_metadata(video_id)) if video_id else None
            from utils.innertube import related as get_related
            related_task = asyncio.create_task(get_related(video_id, limit=5)) if video_id else None

            stream_url = await _resolve_stream_url_for_info(request, q, redirect)
            metadata_result = await metadata_task if metadata_task else None
            info = metadata_result if isinstance(metadata_result, dict) else {}

            suggested = await related_task if related_task else []
            if not suggested and info.get("title"):
                try:
                    from utils.search_service import fetch_results
                    s_data = await fetch_results(info["title"], limit=5)
                    curr_vid = info.get("video_id") or video_id
                    candidates = [
                        v for v in (s_data.get("main_results", []) + s_data.get("suggested", []))
                        if v.get("video_id") != curr_vid
                    ]
                    suggested = candidates[:5]
                except Exception:
                    pass

            elapsed = round(time.time() - start_time, 2)
            return JSONResponse(content={
                "query_type": "url",
                "title": info.get("title"),
                "duration": info.get("duration"),
                "youtube_link": q,
                "channel_name": info.get("channel_name") or info.get("channel") or info.get("artist_name"),
                "views": info.get("views"),
                "video_id": info.get("video_id") or video_id,
                "stream_url": stream_url,
                "thumbnail": info.get("thumbnail"),
                "suggested": suggested,
                "time_taken": f"{elapsed} sec",
            })
        else:
            from utils.search_service import fetch_results
            search_data = await fetch_results(q, limit=max_results)

            if max_results == 1 and search_data.get("main_results"):
                result = search_data["main_results"][0]
                video_url = result.get("url", "")
                stream_url = await _resolve_stream_url_for_info(request, video_url, redirect)
                elapsed = round(time.time() - start_time, 2)
                return JSONResponse(content={
                    "query_type": "search",
                    "query": q,
                    "title": result.get("title"),
                    "duration": result.get("duration"),
                    "youtube_link": result.get("url"),
                    "channel_name": result.get("channel"),
                    "views": result.get("views"),
                    "video_id": result.get("video_id"),
                    "stream_url": stream_url,
                    "thumbnail": result.get("thumbnail"),
                    "suggested": search_data.get("suggested", [])[:5],
                    "time_taken": f"{elapsed} sec",
                })
            else:
                elapsed = round(time.time() - start_time, 2)
                results = search_data.get("main_results", [])
                return JSONResponse(content={
                    "query_type": "search",
                    "query": q,
                    "results": results,
                    "suggested": search_data.get("suggested", [])[:5],
                    "total_results": len(results),
                    "time_taken": f"{elapsed} sec",
                })
    except Exception as e:
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={"error": str(e), "time_taken": f"{elapsed} sec"}, status_code=400)


@app.get("/try")
async def try_download(
    q: str = Query(..., description="Song name or YouTube URL"),
    video: bool = Query(False, description="Download video (True) or audio (False)"),
    token: Optional[str] = Query(None, description="API token"),
    user_id: int | str = Depends(require_token),
):
    """Download song, upload to Telegram channel via 2nd bot, return Telegram link."""
    start_time = time.time()
    try:
        from utils.song_channel import process_download
        result = await process_download(q, is_video=video)
        elapsed = round(time.time() - start_time, 2)
        if "error" in result:
            return JSONResponse(
                content={"error": result["error"], "time_taken": f"{elapsed} sec"},
                status_code=400,
            )
        return JSONResponse(content={
            "query": q,
            "link": result["link"],
            "time_taken": f"{elapsed} sec",
        })
    except Exception as e:
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={"error": str(e), "time_taken": f"{elapsed} sec"}, status_code=500)


@app.get("/trending")
async def trending_songs(
    limit: int = Query(10, description="Number of trending songs", ge=1, le=20),
):
    """Get trending songs — FREE (no token required)"""
    start_time = time.time()
    try:
        from utils.search_service import fetch_trending
        results = await fetch_trending(limit=limit)
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={
            "results": results,
            "total_results": len(results),
            "time_taken": f"{elapsed} sec",
        })
    except Exception as e:
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={"error": str(e), "time_taken": f"{elapsed} sec"}, status_code=400)


@app.get("/suggest")
async def suggest_songs(
    q: str = Query(..., description="Search query"),
    limit: int = Query(5, description="Number of suggestions", ge=1, le=20),
):
    """Get song suggestions — FREE (no token required)"""
    start_time = time.time()
    try:
        from utils.search_service import fetch_suggestions
        data = await fetch_suggestions(q, limit=limit)
        elapsed = round(time.time() - start_time, 2)
        main_results = data.get("results", [])
        suggested = data.get("suggested", [])
        return JSONResponse(content={
            "query": q,
            "results": main_results,
            "suggested": suggested,
            "total_results": len(main_results) + len(suggested),
            "time_taken": f"{elapsed} sec",
        })
    except Exception as e:
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={"error": str(e), "time_taken": f"{elapsed} sec"}, status_code=400)


@app.get("/playlist")
async def playlist_songs(
    url: str = Query(..., description="YouTube playlist URL or playlist ID"),
    token: Optional[str] = Query(None, description="API token"),
    user_id: int | str = Depends(require_token),
):
    """Get all songs from a YouTube playlist."""
    start_time = time.time()
    try:
        from utils.playlist_parser import extract_playlist
        songs = await extract_playlist(url)
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={
            "playlist_url": url,
            "songs": songs,
            "total_songs": len(songs),
            "time_taken": f"{elapsed} sec",
        })
    except ValueError as e:
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={"error": str(e), "time_taken": f"{elapsed} sec"}, status_code=400)
    except Exception as e:
        elapsed = round(time.time() - start_time, 2)
        return JSONResponse(content={"error": str(e), "time_taken": f"{elapsed} sec"}, status_code=500)


@app.get("/debug/gv")
async def debug_googlevideo(
    request: Request,
    q: str = Query(..., description="YouTube video URL or id"),
    user_id: int | str = Depends(require_token),
):
    """Diagnostic: test googlevideo fetch variants and host egress IP."""
    import httpx
    from urllib.parse import parse_qs, urlparse
    from utils import innertube as it
    from utils.stream_proxy import get_client

    out: dict = {}
    async for c, data in it._responses(q):
        url = it._pick_audio(data["streamingData"])
        if url:
            out["client"] = c.key
            break
    else:
        return JSONResponse({"error": "innertube could not resolve (see logs)"}, status_code=502)

    qs = parse_qs(urlparse(url).query)
    out["url_ip"] = (qs.get("ip") or [None])[0]
    out["url_c"] = (qs.get("c") or [None])[0]
    out["url_clen"] = (qs.get("clen") or [None])[0]
    out["url_rqh"] = (qs.get("rqh") or [None])[0]
    try:
        async with httpx.AsyncClient(timeout=5) as h:
            out["egress_ip"] = (await h.get("https://api.ipify.org")).text.strip()
    except Exception as e:
        out["egress_ip"] = f"lookup failed: {e}"

    vr_ua = c.ua
    br_ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    clen = int(out["url_clen"] or 0)
    variants = [
        ("range 0-1, VR ua", url, {"user-agent": vr_ua, "range": "bytes=0-1"}, None),
        ("range 0-1048575, VR ua", url, {"user-agent": vr_ua, "range": "bytes=0-1048575"}, None),
        ("range 0-4194303, VR ua", url, {"user-agent": vr_ua, "range": "bytes=0-4194303"}, None),
        ("range 0-(clen-1), VR ua", url, {"user-agent": vr_ua, "range": f"bytes=0-{max(clen-1,1)}"}, None),
        ("no range, VR ua", url, {"user-agent": vr_ua}, None),
        ("range 0-1, browser ua", url, {"user-agent": br_ua, "range": "bytes=0-1"}, None),
        ("range 0-1, VR ua, accept-encoding identity", url,
         {"user-agent": vr_ua, "range": "bytes=0-1", "accept-encoding": "identity"}, None),
        ("URL &range=0-1048575 param, VR ua", url + "&range=0-1048575", {"user-agent": vr_ua}, None),
        ("proxy client, range 0-1, VR ua", url, {"user-agent": vr_ua, "range": "bytes=0-1"}, get_client()),
    ]
    results = []
    for label, u, hdrs, cl in variants:
        try:
            own = cl is None
            cli = httpx.AsyncClient(timeout=10) if own else cl
            try:
                r = await cli.send(cli.build_request("GET", u, headers=hdrs), stream=True)
                got = 0
                async for chunk in r.aiter_raw(65536):
                    got += len(chunk)
                    if got >= 65536:
                        break
                results.append({
                    "variant": label,
                    "status": r.status_code,
                    "bytes_read": got,
                    "content_range": r.headers.get("content-range"),
                })
                await r.aclose()
            finally:
                if own:
                    await cli.aclose()
        except Exception as e:
            results.append({"variant": label, "error": str(e)[:120]})
    out["results"] = results
    return JSONResponse(out)


@app.get("/download")
async def download_compat(
    request: Request,
    url: str = Query(..., description="YouTube video ID or URL"),
    type: str = Query("audio", description="Media type: audio or video"),
    quality: Optional[str] = Query(None, description="Optional quality e.g. 720"),
    format: Optional[str] = Query(None, description="Optional format"),
    api_key: Optional[str] = Query(None, description="API key / token"),
    token: Optional[str] = Query(None, description="API token"),
    redirect: bool = Query(False, description="Return HTTP 307 redirect directly"),
    user_id: int | str = Depends(require_token),
):
    """ShizuMusic / Shruti / Zefron compatible /download endpoint."""
    import re as _re
    target = url.strip()
    if _re.fullmatch(r"[A-Za-z0-9_-]{11}", target):
        target = f"https://www.youtube.com/watch?v={target}"
    validate_youtube_target(target)
    resolved_mode = _resolve_mode(type)
    stream_id = await _ensure_stream_job(target, resolved_mode)
    stream_url = _make_temp_proxy(request, stream_id)
    if redirect:
        return RedirectResponse(url=stream_url, status_code=307)
    return JSONResponse(content={
        "status": "success",
        "ok": True,
        "type": resolved_mode,
        "url": stream_url,
        "stream_url": stream_url,
        "download_url": stream_url,
        "link": stream_url,
        "download_token": stream_id,
    })


# ─────────────── Web Portal: Original Gmail Auth, Plans & Monthly Keys ───────────────

from pydantic import BaseModel as _BaseModel
from urllib.parse import quote as _url_quote
from utils.google_auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    STATE_COOKIE_NAME,
    STATE_TTL_SECONDS,
    build_google_login_url,
    build_redirect_uri,
    exchange_code_for_gmail_profile,
    get_session_from_request,
    is_google_oauth_configured,
    is_https_request,
    sign_cookie_payload,
    verify_cookie_payload,
)


class _AdminSetPlanPayload(_BaseModel):
    identifier: str
    plan: str
    days: int = KEY_VALIDITY_DAYS


@app.get("/api/plans")
async def get_plans():
    """Return available MGB MUSIC API plans (including ₹49 Starter Plan)."""
    return {
        "service": API_NAME,
        "currency": "INR",
        "key_validity_days": KEY_VALIDITY_DAYS,
        "upi_id": UPI_ID or None,
        "owner": f"@{OWNER_USERNAME}",
        "owner_url": OWNER_URL,
        "plans": list(PLANS.values()),
    }


@app.get("/auth/google/login")
async def auth_google_login(request: Request):
    """Redirect user to Google OAuth 2.0 consent screen for Original Gmail Login."""
    if not is_google_oauth_configured():
        err = _url_quote("Google OAuth not configured yet. Admin must set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET in .env.")
        return RedirectResponse(url=f"/?auth_error={err}#dashboard", status_code=302)

    auth_url, state = build_google_login_url(request)
    resp = RedirectResponse(url=auth_url, status_code=302)
    resp.set_cookie(
        key=STATE_COOKIE_NAME,
        value=sign_cookie_payload({"state": state}, ttl_seconds=STATE_TTL_SECONDS),
        max_age=STATE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
    )
    return resp


@app.get("/auth/google/callback")
async def auth_google_callback(
    request: Request,
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
):
    """Handle Google OAuth callback, verify @gmail.com account, and create session."""
    if error:
        return RedirectResponse(url=f"/?auth_error={_url_quote(error)}#dashboard", status_code=302)
    if not code or not state:
        return RedirectResponse(url="/?auth_error=Missing+Google+login+code#dashboard", status_code=302)

    state_cookie = verify_cookie_payload(request.cookies.get(STATE_COOKIE_NAME))
    if not state_cookie or state_cookie.get("state") != state:
        return RedirectResponse(url="/?auth_error=Invalid+or+expired+login+state.+Please+try+again.#dashboard", status_code=302)

    try:
        redirect_uri = build_redirect_uri(request)
        profile = await exchange_code_for_gmail_profile(code, redirect_uri)
        await upsert_google_user(
            sub=profile["sub"],
            email=profile["email"],
            name=profile["name"],
            picture=profile["picture"],
        )
    except Exception as exc:
        return RedirectResponse(url=f"/?auth_error={_url_quote(str(exc))}#dashboard", status_code=302)

    session_val = sign_cookie_payload(
        {
            "user_id": profile["user_id"],
            "email": profile["email"],
            "name": profile["name"],
            "picture": profile["picture"],
        },
        ttl_seconds=SESSION_TTL_SECONDS,
    )
    resp = RedirectResponse(url="/#dashboard", status_code=302)
    resp.delete_cookie(STATE_COOKIE_NAME)
    resp.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_val,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request),
    )
    return resp


@app.post("/auth/logout")
async def auth_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(SESSION_COOKIE_NAME)
    return resp


@app.get("/auth/me")
async def auth_me(request: Request):
    """Return current Gmail session user, active plan, quota, and 1-month API key status."""
    sess = get_session_from_request(request)
    if not sess or not sess.get("user_id"):
        return {"authenticated": False, "google_configured": is_google_oauth_configured()}

    uid = sess["user_id"]
    email = sess.get("email", "")
    web_user = await get_web_user(uid) or {}
    now_utc = datetime.datetime.now(datetime.timezone.utc)

    plan_key = (web_user.get("plan") or "free").lower()
    plan_exp = web_user.get("plan_expires_at")
    if plan_exp and getattr(plan_exp, "tzinfo", None) is None:
        plan_exp = plan_exp.replace(tzinfo=datetime.timezone.utc)
    if plan_key != "free" and plan_exp and plan_exp <= now_utc:
        plan_key = "free"

    plan_cfg = get_plan_config(plan_key)
    admin_flag = is_admin(uid, email)
    tok_doc = await get_user_token_doc(uid)
    key_info = await get_token_info(tok_doc["token"]) if tok_doc and tok_doc.get("token") else None
    used = await get_user_request_count(uid)
    eff_limit = ADMIN_LIMIT if admin_flag else (key_info["daily_limit"] if key_info else plan_cfg["daily_limit"])

    return {
        "authenticated": True,
        "google_configured": is_google_oauth_configured(),
        "is_admin": admin_flag,
        "user": {
            "user_id": uid,
            "email": web_user.get("email") or email,
            "name": web_user.get("name") or sess.get("name") or email.split("@")[0],
            "picture": web_user.get("picture") or sess.get("picture") or "",
        },
        "plan": {
            "key": plan_key,
            "name": plan_cfg["name"],
            "price_inr": plan_cfg["price_inr"],
            "daily_limit": eff_limit,
            "plan_expires_at": plan_exp.isoformat() if plan_exp else None,
        },
        "usage": {
            "used": used,
            "limit": eff_limit,
            "remaining": max(0, eff_limit - used),
        },
        "key": (
            {
                "token": key_info["token"],
                "created_at": key_info["created_at"].isoformat(),
                "expires_at": key_info["expires_at"].isoformat(),
                "expired": key_info["expired"],
                "days_left": key_info["days_left"],
                "key_cycle": key_info["key_cycle"],
            }
            if key_info
            else None
        ),
    }


@app.post("/api/web/key/generate")
async def web_generate_monthly_key(request: Request):
    """Generate a new 1-month (30-day) API key for the logged-in Gmail user."""
    sess = get_session_from_request(request)
    if not sess or not sess.get("user_id"):
        raise HTTPException(status_code=401, detail="Please login with your original Gmail account first.")
    info = await generate_monthly_web_key(sess["user_id"], sess.get("email", ""))
    return {
        "ok": True,
        "token": info["token"],
        "plan": info["plan"],
        "daily_limit": info["daily_limit"],
        "created_at": info["created_at"].isoformat(),
        "expires_at": info["expires_at"].isoformat(),
        "days_left": info["days_left"],
        "key_cycle": info["key_cycle"],
    }


@app.post("/api/admin/setplan")
async def admin_set_plan_endpoint(payload: _AdminSetPlanPayload, request: Request):
    """Web admin endpoint to activate ₹49 / ₹149 / ₹299 plans for a Gmail user."""
    sess = get_session_from_request(request)
    if not sess or not is_admin(sess.get("user_id"), sess.get("email")):
        raise HTTPException(status_code=403, detail="Admin Gmail privileges required.")
    try:
        updated = await set_user_plan(payload.identifier, payload.plan, days=payload.days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not updated:
        raise HTTPException(status_code=404, detail="User not found. Ask the user to login with Gmail once first.")
    return {"ok": True, **updated}


@app.get("/health")
async def health_check():
    """Quick health check endpoint"""
    return {"status": "ok", "service": API_NAME}


@app.get("/rate-limit-status")
async def rate_limit_status(
    request: Request,
    token: Optional[str] = Query(None, description="Your API token"),
):
    """Check current rate limit status"""
    resolved_token = token or _token_from_request(request)
    info = await get_token_info(resolved_token)
    if info:
        used = await get_user_request_count(info["user_id"])
        limit = info["daily_limit"]
        return {
            "service": API_NAME,
            "user_id": info["user_id"],
            "plan": info["plan"],
            "plan_name": info["plan_name"],
            "daily_limit": limit,
            "requests_used": used,
            "requests_remaining": max(0, limit - used),
            "reset_time": "Resets at midnight UTC",
            "key_created_at": info["created_at"].isoformat(),
            "key_expires_at": info["expires_at"].isoformat(),
            "key_expired": info["expired"],
            "days_left": info["days_left"],
            "is_admin": info["is_admin"],
            "auth_method": "token",
        }
    return {
        "error": "No token provided",
        "message": f"Please get your token from the {API_NAME} Telegram bot using /start command",
        "auth_method": "none",
    }


# ─────────────────────────── Run Services ───────────────────────────

def start_services():
    port = int(_os.environ.get("PORT", 8000))
    print(f"🌐 Starting {API_NAME} on http://0.0.0.0:{port}")
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="info", loop="asyncio")


if __name__ == "__main__":
    try:
        from config import BOT_TOKEN, START_BOT
        if BOT_TOKEN and START_BOT:
            from bot import run_bot
            api_thread = threading.Thread(target=start_services, daemon=True)
            api_thread.start()
            while True:
                try:
                    run_bot()
                    break
                except Exception as e:
                    wait = getattr(e, "value", None)
                    if isinstance(wait, int) and wait > 0:
                        print(f"Bot flood-wait: sleeping {wait + 5}s, API keeps running...")
                        time.sleep(wait + 5)
                        continue
                    print(f"Bot failed: {e} — API keeps running without bot")
                    break
            api_thread.join()
        else:
            if not START_BOT:
                print("ℹ️ Telegram bot disabled via configuration (START_BOT=false).")
            start_services()
    except KeyboardInterrupt:
        print("Services stopped by user")
    except Exception as e:
        print(f"Error starting services: {e}")
