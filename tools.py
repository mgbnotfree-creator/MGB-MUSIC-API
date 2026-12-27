"""Backward-compat shim: re-exports MongoDB-backed helpers and bot utilities."""

from utils.mongo_tools import (
    # token helpers
    get_user_token,
    get_user_token_display,
    set_user_token,
    revoke_user_token,
    get_user_by_token,
    # request counting
    get_user_request_count,
    set_user_request_count,
    increment_user_requests,
    # cache
    cache_get_stream,
    cache_set_stream,
    cache_invalidate,
    # served media
    is_served_media,
    add_served_media,
    get_served_media,
    delete_served_media,
    # failed requests
    increment_failed_requests,
    get_failed_request_count,
    get_recent_errors,
    # utils
    generate_token,
    is_admin,
    mask_token,
    is_group_chat,
    # db accessors (for admin.py aggregations)
    col_tokens,
    col_requests,
    col_stream_cache,
    col_served_media,
    col_failed,
    col_failed_log,
    _get_db,
    ensure_indexes,
)
from utils.bot_helpers import send_smart_rich_message, build_brand_url_buttons, build_brand_banner_html

redis_client = None


async def scan_keys(pattern: str) -> list:
    """Legacy stub — not used in MongoDB codebase."""
    return []
