import html
import os
from urllib.parse import quote_plus

import httpx
from pyrogram import Client, filters
from pyrogram.enums import ButtonStyle
from pyrogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputRichMessage,
    Message,
)

from config import API_NAME, BASE_URL
from tools import (
    build_brand_banner_html,
    build_brand_url_buttons,
    generate_token,
    get_user_token,
    is_group_chat,
    send_smart_rich_message,
    set_user_token,
)

LOCAL_PORT = os.environ.get("PORT", "8000")
LOCAL_API = f"http://127.0.0.1:{LOCAL_PORT}"
PUBLIC_BASE = (
    BASE_URL
    if BASE_URL and BASE_URL.startswith(("http://", "https://")) and "0.0.0.0" not in BASE_URL
    else "https://mgb-music-api.onrender.com"
).rstrip("/")


async def _api_get(path: str, params: dict | None = None, token: str | None = None) -> dict:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with httpx.AsyncClient(timeout=25.0) as http:
        r = await http.get(f"{LOCAL_API}{path}", params=params, headers=headers)
        try:
            data = r.json()
        except Exception:
            return {"error": f"HTTP {r.status_code}"}
        if r.status_code >= 400 and "error" not in data:
            data["error"] = data.get("detail") or f"HTTP {r.status_code}"
        return data


def _extract_query(message: Message) -> str:
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) > 1 and parts[1].strip():
        return parts[1].strip()
    if message.reply_to_message and (message.reply_to_message.text or message.reply_to_message.caption):
        return (message.reply_to_message.text or message.reply_to_message.caption).strip()
    return ""


async def _ensure_token(user_id: int) -> str:
    token = await get_user_token(user_id)
    if not token:
        token = generate_token()
        await set_user_token(user_id, token)
    return token


def _build_results_html(heading: str, subtitle: str, items: list[dict]) -> str:
    rows = []
    for i, item in enumerate(items, 1):
        title = html.escape(str(item.get("title") or "Unknown"))[:60]
        channel = html.escape(str(item.get("channel") or item.get("channel_name") or "YouTube"))[:30]
        dur = html.escape(str(item.get("duration") or item.get("time") or "LIVE"))
        views = html.escape(str(item.get("views") or "-"))
        url = html.escape(str(item.get("url") or f"https://www.youtube.com/watch?v={item.get('video_id', '')}"))
        rows.append(
            f'<tr><td><b>{i}</b></td>'
            f'<td><a href="{url}"><b>{title}</b></a><br/>👤 {channel}</td>'
            f'<td><code>{dur}</code><br/>👁 {views}</td></tr>'
        )
    table_rows = "".join(rows) or "<tr><td colspan='3'>No songs found.</td></tr>"
    banner = build_brand_banner_html(subtitle)
    return f"""{banner}
<h2>{heading}</h2>
<table border="1">
  <tr><th>#</th><th>Song &amp; Channel</th><th>Info</th></tr>
  {table_rows}
</table>"""


def _build_results_keyboard(items: list[dict]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i, item in enumerate(items[:5], 1):
        vid = item.get("video_id")
        url = item.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else None)
        title_short = str(item.get("title") or f"Song {i}")[:22]
        row = []
        if vid:
            row.append(
                InlineKeyboardButton(
                    f"🎧 {i}. {title_short}",
                    callback_data=f"music_stream:{vid}",
                    style=ButtonStyle.SUCCESS,
                )
            )
        if url:
            row.append(
                InlineKeyboardButton(
                    "▶ YouTube",
                    url=url,
                    style=ButtonStyle.PRIMARY,
                )
            )
        if row:
            rows.append(row)
    rows.extend(build_brand_url_buttons())
    return InlineKeyboardMarkup(rows)


@Client.on_message(filters.command(["search", "song"]))
async def search_command(client: Client, message: Message):
    if not message.from_user:
        return
    query = _extract_query(message)
    if not query:
        await send_smart_rich_message(
            client=client,
            chat_id=message.chat.id,
            rich_message=InputRichMessage(
                html=f"""{build_brand_banner_html("Search any YouTube song right inside Telegram chat.")}
<blockquote><b>Usage:</b> <code>/search Kesariya</code> or <code>/song Arijit Singh</code></blockquote>"""
            ),
            reply_markup=InlineKeyboardMarkup(build_brand_url_buttons()),
        )
        return

    data = await _api_get("/search", params={"q": query, "limit": 5})
    if data.get("error"):
        await send_smart_rich_message(
            client=client,
            chat_id=message.chat.id,
            rich_message=InputRichMessage(
                html=f"<blockquote>❌ <b>Search failed:</b> {html.escape(str(data['error']))}</blockquote>"
            ),
            with_photo_fallback=False,
        )
        return

    results = data.get("results") or []
    if not results:
        await send_smart_rich_message(
            client=client,
            chat_id=message.chat.id,
            rich_message=InputRichMessage(
                html=f"<blockquote>🔍 No results found for <code>{html.escape(query)}</code>.</blockquote>"
            ),
            with_photo_fallback=False,
        )
        return

    content_html = _build_results_html(
        heading=f"🔍 Results for: {html.escape(query)}",
        subtitle=f"Found {len(results)} tracks in {html.escape(str(data.get('time_taken', '0s')))}. Tap a song to get its stream link.",
        items=results,
    )
    await send_smart_rich_message(
        client=client,
        chat_id=message.chat.id,
        rich_message=InputRichMessage(html=content_html),
        reply_markup=_build_results_keyboard(results),
        with_photo_fallback=False,
    )


@Client.on_message(filters.command("trending"))
async def trending_command(client: Client, message: Message):
    if not message.from_user:
        return
    data = await _api_get("/trending", params={"limit": 8})
    if data.get("error"):
        await send_smart_rich_message(
            client=client,
            chat_id=message.chat.id,
            rich_message=InputRichMessage(
                html=f"<blockquote>❌ <b>Trending failed:</b> {html.escape(str(data['error']))}</blockquote>"
            ),
            with_photo_fallback=False,
        )
        return

    results = data.get("results") or []
    content_html = _build_results_html(
        heading="🔥 Trending Music India",
        subtitle=f"Top {len(results)} trending tracks ({html.escape(str(data.get('time_taken', '0s')))}). Tap any track for stream link.",
        items=results,
    )
    await send_smart_rich_message(
        client=client,
        chat_id=message.chat.id,
        rich_message=InputRichMessage(html=content_html),
        reply_markup=_build_results_keyboard(results),
        with_photo_fallback=False,
    )


@Client.on_message(filters.command("suggest"))
async def suggest_command(client: Client, message: Message):
    if not message.from_user:
        return
    query = _extract_query(message)
    if not query:
        await send_smart_rich_message(
            client=client,
            chat_id=message.chat.id,
            rich_message=InputRichMessage(
                html=f"""{build_brand_banner_html("Get instant related song suggestions.")}
<blockquote><b>Usage:</b> <code>/suggest Kesariya</code></blockquote>"""
            ),
            reply_markup=InlineKeyboardMarkup(build_brand_url_buttons()),
        )
        return

    data = await _api_get("/suggest", params={"q": query, "limit": 5})
    if data.get("error"):
        await send_smart_rich_message(
            client=client,
            chat_id=message.chat.id,
            rich_message=InputRichMessage(
                html=f"<blockquote>❌ <b>Suggest failed:</b> {html.escape(str(data['error']))}</blockquote>"
            ),
            with_photo_fallback=False,
        )
        return

    items = (data.get("suggested") or []) or (data.get("results") or [])
    content_html = _build_results_html(
        heading=f"✨ Suggestions for: {html.escape(query)}",
        subtitle=f"Showing {len(items)} related songs ({html.escape(str(data.get('time_taken', '0s')))}).",
        items=items[:5],
    )
    await send_smart_rich_message(
        client=client,
        chat_id=message.chat.id,
        rich_message=InputRichMessage(html=content_html),
        reply_markup=_build_results_keyboard(items[:5]),
        with_photo_fallback=False,
    )


@Client.on_callback_query(filters.regex(r"^music_stream:([A-Za-z0-9_-]{11})$"), group=-1)
async def music_stream_callback(client: Client, callback_query: CallbackQuery):
    user_id = callback_query.from_user.id
    video_id = callback_query.data.split(":", 1)[1]
    yt_url = f"https://www.youtube.com/watch?v={video_id}"
    is_grp = is_group_chat(callback_query)

    await callback_query.answer("⚡ Preparing stream URL...")
    token = await _ensure_token(user_id)

    info = await _api_get("/info", params={"q": yt_url}, token=token)
    if info.get("error"):
        await callback_query.message.reply_text(f"❌ Failed to resolve stream: {info['error']}")
        return

    title = html.escape(str(info.get("title") or video_id))
    channel = html.escape(str(info.get("channel_name") or "YouTube"))
    duration = html.escape(str(info.get("duration") or "N/A"))
    views = html.escape(str(info.get("views") or "N/A"))
    thumb = info.get("thumbnail") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"

    audio_redirect = f"{PUBLIC_BASE}/stream/redirect?q={quote_plus(yt_url)}&mode=audio&token={token}"
    video_redirect = f"{PUBLIC_BASE}/stream/redirect?q={quote_plus(yt_url)}&mode=video&token={token}"

    stream_box = (
        f"""<details>
  <summary>🔗 Direct Stream URLs (Audio / Video)</summary>
  <p><b>Audio:</b><br/><code>{html.escape(audio_redirect)}</code></p>
  <p><b>Video:</b><br/><code>{html.escape(video_redirect)}</code></p>
</details>"""
        if not is_grp
        else "<blockquote>🔒 Stream URLs with your token are hidden in group chat. DM the bot to copy direct links.</blockquote>"
    )

    content_html = f"""<p><img src="{html.escape(thumb)}" alt="{title}" /></p>
<h1>🎧 {title}</h1>
<blockquote>Resolved via <b>{html.escape(API_NAME)}</b> in {html.escape(str(info.get('time_taken', '0s')))}.</blockquote>

<table border="1">
  <tr><th>Field</th><th>Value</th></tr>
  <tr><td><b>Channel</b></td><td>{channel}</td></tr>
  <tr><td><b>Duration</b></td><td><code>{duration}</code></td></tr>
  <tr><td><b>Views</b></td><td>{views}</td></tr>
  <tr><td><b>Video ID</b></td><td><code>{video_id}</code></td></tr>
</table>
{stream_box}"""

    buttons = [
        [
            InlineKeyboardButton("🎵 Open Audio Stream", url=audio_redirect, style=ButtonStyle.SUCCESS),
            InlineKeyboardButton("🎬 Open Video Stream", url=video_redirect, style=ButtonStyle.PRIMARY),
        ],
        [
            InlineKeyboardButton("▶ Watch on YouTube", url=yt_url, style=ButtonStyle.DANGER),
        ],
        *build_brand_url_buttons(),
    ]

    await send_smart_rich_message(
        client=client,
        chat_id=callback_query.message.chat.id,
        receiver_user_id=user_id if is_grp else None,
        rich_message=InputRichMessage(html=content_html),
        reply_markup=InlineKeyboardMarkup(buttons),
        with_photo_fallback=False,
    )
