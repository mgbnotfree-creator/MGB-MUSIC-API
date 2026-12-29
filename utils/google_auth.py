"""Original Google (Gmail) OAuth 2.0 + HMAC-SHA256 signed session cookies.

Zero extra third-party dependencies — uses httpx (already installed) and stdlib hmac/hashlib.
"""

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Optional
from urllib.parse import urlencode

import httpx
from fastapi import Request

from config import (
    ALLOW_ONLY_GMAIL,
    BASE_URL,
    GOOGLE_CLIENT_ID,
    GOOGLE_CLIENT_SECRET,
    GOOGLE_REDIRECT_URI,
    SESSION_SECRET,
)

GOOGLE_AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_ENDPOINT = "https://www.googleapis.com/oauth2/v3/userinfo"

SESSION_COOKIE_NAME = "mgb_session"
STATE_COOKIE_NAME = "mgb_oauth_state"
SESSION_TTL_SECONDS = 7 * 24 * 3600  # 7 days
STATE_TTL_SECONDS = 600  # 10 minutes


def is_google_oauth_configured() -> bool:
    return bool(GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET)


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def sign_cookie_payload(payload: dict, ttl_seconds: int = SESSION_TTL_SECONDS) -> str:
    body = dict(payload)
    body["exp"] = int(time.time()) + ttl_seconds
    raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8")
    b64 = _b64url_encode(raw)
    sig = hmac.new(SESSION_SECRET.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).digest()
    return f"{b64}.{_b64url_encode(sig)}"


def verify_cookie_payload(token: Optional[str]) -> Optional[dict]:
    if not token or "." not in token:
        return None
    try:
        b64, sig_b64 = token.split(".", 1)
        expected = hmac.new(SESSION_SECRET.encode("utf-8"), b64.encode("ascii"), hashlib.sha256).digest()
        provided = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected, provided):
            return None
        data = json.loads(_b64url_decode(b64).decode("utf-8"))
        if int(data.get("exp", 0)) < int(time.time()):
            return None
        return data
    except Exception:
        return None


def get_session_from_request(request: Request) -> Optional[dict]:
    cookie_val = request.cookies.get(SESSION_COOKIE_NAME)
    return verify_cookie_payload(cookie_val)


def is_https_request(request: Request) -> bool:
    xf_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    if xf_proto:
        return xf_proto == "https"
    return request.url.scheme == "https"


def build_redirect_uri(request: Request) -> str:
    if GOOGLE_REDIRECT_URI:
        return GOOGLE_REDIRECT_URI.rstrip("/")
    xf_host = (request.headers.get("x-forwarded-host") or "").split(",")[0].strip()
    host = xf_host or (request.headers.get("host") or "").strip()
    if host:
        scheme = "https" if is_https_request(request) else "http"
        return f"{scheme}://{host}/auth/google/callback"
    return f"{BASE_URL.rstrip('/')}/auth/google/callback"


def build_google_login_url(request: Request) -> tuple[str, str]:
    state = secrets.token_urlsafe(24)
    redirect_uri = build_redirect_uri(request)
    params = {
        "client_id": GOOGLE_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "access_type": "online",
        "prompt": "select_account",
        "state": state,
    }
    return f"{GOOGLE_AUTH_ENDPOINT}?{urlencode(params)}", state


async def exchange_code_for_gmail_profile(code: str, redirect_uri: str) -> dict:
    """Exchange OAuth authorization code with Google and return verified Gmail profile."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        tok_resp = await client.post(
            GOOGLE_TOKEN_ENDPOINT,
            data={
                "code": code,
                "client_id": GOOGLE_CLIENT_ID,
                "client_secret": GOOGLE_CLIENT_SECRET,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
            headers={"Accept": "application/json"},
        )
        if tok_resp.status_code != 200:
            raise ValueError(f"Google token exchange failed ({tok_resp.status_code})")
        tok_data = tok_resp.json()
        access_token = tok_data.get("access_token")
        if not access_token:
            raise ValueError("Missing Google access_token")

        info_resp = await client.get(
            GOOGLE_USERINFO_ENDPOINT,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if info_resp.status_code != 200:
            raise ValueError(f"Google userinfo fetch failed ({info_resp.status_code})")
        profile = info_resp.json()

    sub = str(profile.get("sub") or "").strip()
    email = str(profile.get("email") or "").strip().lower()
    email_verified = bool(profile.get("email_verified"))
    name = str(profile.get("name") or email.split("@")[0]).strip()
    picture = str(profile.get("picture") or "").strip()

    if not sub or not email:
        raise ValueError("Incomplete Google profile received")
    if not email_verified:
        raise ValueError("Please use a verified Google / Gmail account")
    if ALLOW_ONLY_GMAIL and not email.endswith("@gmail.com"):
        raise ValueError("Only original @gmail.com accounts are allowed")

    return {
        "sub": sub,
        "user_id": f"google:{sub}",
        "email": email,
        "name": name,
        "picture": picture,
    }
