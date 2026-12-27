import html
import time
from pyrogram import filters
from pyrogram.client import Client
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, CallbackQuery, InputRichMessage
from pyrogram.enums import ButtonStyle

from config import (
    BASE_URL,
    DAILY_LIMIT,
    ADMIN_LIMIT,
    API_NAME,
    OWNER_USERNAME,
    OWNER_URL,
    GROUP_URL,
    CHANNEL_URL,
)
from tools import (
    generate_token,
    is_admin,
    get_user_token,
    set_user_token,
    revoke_user_token,
    get_user_request_count,
    mask_token,
    is_group_chat,
    send_smart_rich_message,
    build_brand_url_buttons,
    build_brand_banner_html,
)

BOT_START_TIME = time.time()


def get_readable_time(seconds: int) -> str:
    m, s = divmod(int(seconds), 60)
    h, m = divmod(m, 60)
    d, h = divmod(h, 24)
    if d > 0:
        return f"{d}d {h}h {m}m {s}s"
    if h > 0:
        return f"{h}h {m}m {s}s"
    if m > 0:
        return f"{m}m {s}s"
    return f"{s}s"


def api_url(path: str = "") -> str:
    return f"{BASE_URL}/{path.lstrip('/')}" if path else BASE_URL


def build_main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔧 API Implementation", callback_data="api_implementation", style=ButtonStyle.PRIMARY),
            InlineKeyboardButton("📊 Usage Status", callback_data="usage_status", style=ButtonStyle.PRIMARY),
        ],
        [
            InlineKeyboardButton("📖 All API Docs", callback_data="api_docs", style=ButtonStyle.PRIMARY),
            InlineKeyboardButton("🔑 My Token", callback_data="view_token", style=ButtonStyle.SUCCESS),
        ],
        [
            InlineKeyboardButton("🔄 Revoke Token", callback_data="revoke_token", style=ButtonStyle.DANGER),
            InlineKeyboardButton("❓ Help", callback_data="help", style=ButtonStyle.DEFAULT),
        ],
        *build_brand_url_buttons(),
    ])


# ─────────────────────────── Commands ───────────────────────────

@Client.on_message(filters.command("start"))
async def start_command(client: Client, message: Message):
    if not message.from_user:
        return

    user_id = message.from_user.id
    raw_username = message.from_user.username or message.from_user.first_name or "User"
    username = html.escape(raw_username)
    is_grp = is_group_chat(message)
    receiver_uid = user_id if is_grp else None
    limit = ADMIN_LIMIT if is_admin(user_id) else DAILY_LIMIT

    existing_token = await get_user_token(user_id)
    if not existing_token:
        existing_token = generate_token()
        await set_user_token(user_id, existing_token)
        greeting = f"Welcome to <b>{html.escape(API_NAME)}</b>, {username}! Your personal API key is ready."
    else:
        greeting = f"Welcome back to <b>{html.escape(API_NAME)}</b>, {username}! Your API integration is active."

    disp_token_private = existing_token
    disp_token_masked = mask_token(existing_token)
    banner = build_brand_banner_html(greeting)

    content_html_ephemeral = f"""{banner}
<table border="1">
  <tr><th>Setting</th><th>Value</th></tr>
  <tr><td><b>API Token</b></td><td><code>{disp_token_private}</code></td></tr>
  <tr><td><b>Base URL</b></td><td><code>{api_url()}</code></td></tr>
  <tr><td><b>Daily Quota</b></td><td>{limit:,} requests/day</td></tr>
  <tr><td><b>Search / Trending</b></td><td>Free &amp; Unlimited</td></tr>
  <tr><td><b>Owner</b></td><td><a href="{OWNER_URL}">@{html.escape(OWNER_USERNAME)}</a></td></tr>
</table>

<details>
  <summary>⚡ Quick Start Example</summary>
  <p>Pass your token via query parameter or <code>Authorization: Bearer</code> header:</p>
  <code>{api_url('info')}?token={disp_token_private}&amp;q=VIDEO_URL</code>
</details>""" + (
        "<blockquote>🔒 <b>Ephemeral Message:</b> Only visible to you in this group.</blockquote>" if is_grp else ""
    )

    content_html_fallback = f"""{banner}
<table border="1">
  <tr><th>Setting</th><th>Value</th></tr>
  <tr><td><b>API Token</b></td><td><code>{disp_token_masked}</code></td></tr>
  <tr><td><b>Base URL</b></td><td><code>{api_url()}</code></td></tr>
  <tr><td><b>Daily Quota</b></td><td>{limit:,} requests/day</td></tr>
  <tr><td><b>Search / Trending</b></td><td>Free &amp; Unlimited</td></tr>
  <tr><td><b>Owner</b></td><td><a href="{OWNER_URL}">@{html.escape(OWNER_USERNAME)}</a></td></tr>
</table>

<details>
  <summary>🔒 Group Chat Privacy Notice</summary>
  <blockquote>Token is masked for group security. DM the bot /start or click "🔑 My Token".</blockquote>
</details>"""

    await send_smart_rich_message(
        client=client,
        chat_id=message.chat.id,
        receiver_user_id=receiver_uid,
        rich_message=InputRichMessage(html=content_html_ephemeral),
        fallback_rich_message=InputRichMessage(html=content_html_fallback),
        reply_markup=build_main_menu_keyboard(),
    )


@Client.on_message(filters.command("menu"))
async def menu_command(client: Client, message: Message):
    is_grp = is_group_chat(message)
    receiver_uid = message.from_user.id if (message.from_user and is_grp) else None
    banner = build_brand_banner_html(
        "Manage your personal API token, inspect real-time usage, or explore all endpoints."
    )

    content_html = f"""{banner}
<table border="1">
  <tr><th>Feature</th><th>Description</th></tr>
  <tr><td><b>🔧 Implementation</b></td><td>Ready-to-use Python, cURL &amp; GET code</td></tr>
  <tr><td><b>📊 Usage Status</b></td><td>Live quota tracking &amp; reset timers</td></tr>
  <tr><td><b>📖 All API Docs</b></td><td>/info, /stream, /playlist, /try, /search &amp; more</td></tr>
  <tr><td><b>👑 Support</b></td><td><a href="{GROUP_URL}">Support Group</a> • <a href="{CHANNEL_URL}">Updates Channel</a></td></tr>
</table>"""

    content_html_ephemeral = content_html + (
        "<blockquote>🔒 <b>Ephemeral Message:</b> Only visible to you in this group.</blockquote>" if is_grp else ""
    )

    await send_smart_rich_message(
        client=client,
        chat_id=message.chat.id,
        receiver_user_id=receiver_uid,
        rich_message=InputRichMessage(html=content_html_ephemeral),
        fallback_rich_message=InputRichMessage(html=content_html),
        reply_markup=build_main_menu_keyboard(),
    )


@Client.on_message(filters.command(["help"]))
async def help_command(client: Client, message: Message):
    if not message.from_user:
        return
    user_id = message.from_user.id
    is_grp = is_group_chat(message)
    receiver_uid = user_id if is_grp else None
    user_token = await get_user_token(user_id) or "YOUR_TOKEN"
    shown_token = mask_token(user_token) if is_grp else user_token

    banner = build_brand_banner_html("Complete command list, API routes, and official support links.")
    content_html = f"""{banner}
<h2>🤖 Bot Commands</h2>
<table border="1">
  <tr><th>Command</th><th>Description</th></tr>
  <tr><td><code>/start</code></td><td>Generate or view your personal API token</td></tr>
  <tr><td><code>/menu</code></td><td>Interactive main dashboard menu</td></tr>
  <tr><td><code>/api</code></td><td>View all API endpoints &amp; live website</td></tr>
  <tr><td><code>/status</code></td><td>Check daily quota consumption</td></tr>
  <tr><td><code>/token</code></td><td>View active API bearer token</td></tr>
  <tr><td><code>/revoke</code></td><td>Regenerate a fresh API token</td></tr>
  <tr><td><code>/ping</code></td><td>Inspect bot latency and uptime</td></tr>
</table>

<h2>🚀 Core Endpoints</h2>
<table border="1">
  <tr><th>Endpoint</th><th>Auth</th><th>Purpose</th></tr>
  <tr><td><code>/search</code>, <code>/trending</code>, <code>/suggest</code></td><td>Free</td><td>YouTube search &amp; discovery</td></tr>
  <tr><td><code>/info</code></td><td>Token</td><td>Metadata + stream URL + related</td></tr>
  <tr><td><code>/stream</code> &amp; <code>/stream/redirect</code></td><td>Token</td><td>Audio/Video proxied stream for VC bots</td></tr>
  <tr><td><code>/playlist</code></td><td>Token</td><td>Extract YouTube playlists &amp; mixes</td></tr>
  <tr><td><code>/try</code></td><td>Token</td><td>Download &amp; Telegram channel cache link</td></tr>
</table>

<details>
  <summary>🐍 Quick Python Example</summary>
  <pre><code class="language-python">import requests
res = requests.get(
    "{api_url('info')}",
    params={{"q": "Kesariya"}},
    headers={{"Authorization": "Bearer {shown_token}"}}
)
print(res.json())</code></pre>
</details>"""

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📖 All API Docs", callback_data="api_docs", style=ButtonStyle.PRIMARY),
            InlineKeyboardButton("📱 Main Menu", callback_data="back_menu", style=ButtonStyle.DEFAULT),
        ],
        *build_brand_url_buttons(),
    ])

    await send_smart_rich_message(
        client=client,
        chat_id=message.chat.id,
        receiver_user_id=receiver_uid,
        rich_message=InputRichMessage(html=content_html),
        reply_markup=keyboard,
    )


@Client.on_message(filters.command(["api", "endpoints"]))
async def api_command(client: Client, message: Message):
    is_grp = is_group_chat(message)
    receiver_uid = message.from_user.id if (message.from_user and is_grp) else None
    banner = build_brand_banner_html("All available REST API routes and interactive web playground.")

    content_html = f"""{banner}
<table border="1">
  <tr><th>Route</th><th>Auth</th><th>Description</th></tr>
  <tr><td><code>GET /</code></td><td>Free</td><td>HTML Website &amp; API Playground</td></tr>
  <tr><td><code>GET /search</code></td><td>Free</td><td>Search songs on YouTube</td></tr>
  <tr><td><code>GET /trending</code></td><td>Free</td><td>Trending music tracks</td></tr>
  <tr><td><code>GET /suggest</code></td><td>Free</td><td>Song suggestions</td></tr>
  <tr><td><code>GET /info</code></td><td>Token</td><td>Metadata + direct proxied stream URL</td></tr>
  <tr><td><code>GET /stream</code></td><td>Token</td><td>Audio/Video stream resolver</td></tr>
  <tr><td><code>GET /stream/redirect</code></td><td>Token</td><td>307 redirect stream for PyTgCalls</td></tr>
  <tr><td><code>GET /playlist</code></td><td>Token</td><td>Full playlist/mix extraction</td></tr>
  <tr><td><code>GET /try</code></td><td>Token</td><td>Telegram channel upload + cache link</td></tr>
  <tr><td><code>GET /rate-limit-status</code></td><td>Token</td><td>Live daily quota status</td></tr>
  <tr><td><code>GET /health</code></td><td>Free</td><td>Service uptime probe</td></tr>
</table>"""

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔧 Implementation Guide", callback_data="api_implementation", style=ButtonStyle.PRIMARY),
            InlineKeyboardButton("📖 Detailed Docs", callback_data="api_docs", style=ButtonStyle.PRIMARY),
        ],
        *build_brand_url_buttons(),
    ])

    await send_smart_rich_message(
        client=client,
        chat_id=message.chat.id,
        receiver_user_id=receiver_uid,
        rich_message=InputRichMessage(html=content_html),
        reply_markup=keyboard,
    )


@Client.on_message(filters.regex(r"^/revoke(?:@\w+)?$"))
async def user_revoke_command(client: Client, message: Message):
    """Allow regular users to revoke & regenerate their own token with confirmation."""
    if not message.from_user:
        return
    is_grp = is_group_chat(message)
    receiver_uid = message.from_user.id if is_grp else None
    content_html = f"""{build_brand_banner_html("⚠️ Revoke & regenerate your personal API token.")}
<blockquote><b>Are you sure?</b> Your current token will stop working immediately and a brand new token will be issued.</blockquote>"""

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ Yes, Revoke", callback_data="confirm_revoke", style=ButtonStyle.DANGER),
            InlineKeyboardButton("❌ Cancel", callback_data="back_menu", style=ButtonStyle.DEFAULT),
        ],
        *build_brand_url_buttons(),
    ])
    await send_smart_rich_message(
        client=client,
        chat_id=message.chat.id,
        receiver_user_id=receiver_uid,
        rich_message=InputRichMessage(html=content_html),
        reply_markup=keyboard,
    )


@Client.on_message(filters.command("ping"))
async def ping_command(client: Client, message: Message):
    start = time.time()
    chat_id = message.chat.id
    draft_id = client.rnd_id()
    is_grp = is_group_chat(message)
    receiver_uid = message.from_user.id if (message.from_user and is_grp) else None

    try:
        await client.send_rich_message_draft(
            chat_id=chat_id,
            draft_id=draft_id,
            rich_message=InputRichMessage(html="<b>🏓 Measuring round-trip latency...</b>"),
        )
    except Exception:
        pass

    elapsed = round((time.time() - start) * 1000, 2)
    uptime = get_readable_time(int(time.time() - BOT_START_TIME))
    banner = build_brand_banner_html("Bot engine and FastAPI backend are healthy.")

    content_html = f"""{banner}
<table border="1">
  <tr><th>Metric</th><th>Value</th></tr>
  <tr><td><b>⚡ Latency</b></td><td><code>{elapsed} ms</code></td></tr>
  <tr><td><b>⏱ Uptime</b></td><td><code>{uptime}</code></td></tr>
  <tr><td><b>🌐 API Status</b></td><td><b>Online</b></td></tr>
</table>"""

    await send_smart_rich_message(
        client=client,
        chat_id=chat_id,
        receiver_user_id=receiver_uid,
        rich_message=InputRichMessage(html=content_html),
        reply_markup=InlineKeyboardMarkup(build_brand_url_buttons()),
    )


# ─────────────────────────── Callbacks ───────────────────────────

async def _safe_edit(callback_query: CallbackQuery, content_html: str, reply_markup: InlineKeyboardMarkup):
    try:
        await callback_query.edit_message_text(
            rich_message=InputRichMessage(html=content_html),
            reply_markup=reply_markup,
        )
    except Exception:
        from utils.bot_helpers import _rich_html_to_telegram_html
        from pyrogram import enums
        tg_text = _rich_html_to_telegram_html(content_html)
        try:
            await callback_query.edit_message_text(
                text=tg_text[:4090],
                parse_mode=enums.ParseMode.HTML,
                reply_markup=reply_markup,
                disable_web_page_preview=True,
            )
        except Exception:
            await callback_query.message.reply_text(
                text=tg_text[:4090],
                parse_mode=enums.ParseMode.HTML,
                reply_markup=reply_markup,
            )


@Client.on_callback_query()
async def handle_callbacks(client: Client, callback_query: CallbackQuery):
    user_id = callback_query.from_user.id
    data = callback_query.data
    is_grp = is_group_chat(callback_query)
    brand_rows = build_brand_url_buttons()

    if data == "view_token":
        token = await get_user_token(user_id)
        if not token:
            await callback_query.answer("❌ No token found. Use /start to get one.", show_alert=True)
            return
        if is_grp:
            chat_id = callback_query.message.chat.id if callback_query.message else user_id
            try:
                await client.send_rich_message(
                    chat_id=chat_id,
                    receiver_user_id=user_id,
                    rich_message=InputRichMessage(html=f"""<h1>🔑 {html.escape(API_NAME)} Token</h1>
<blockquote>🔒 <b>Ephemeral:</b> Only visible to you in this group.</blockquote>
<table border="1"><tr><th>Bearer Token</th></tr><tr><td><code>{token}</code></td></tr></table>"""),
                )
                await callback_query.answer("🔑 Token sent ephemerally!", show_alert=False)
            except Exception:
                await callback_query.answer(f"🔑 Your API Token: {token}", show_alert=True)
        else:
            await callback_query.answer(f"🔑 Your API Token: {token}", show_alert=True)

    elif data == "get_token":
        token = await get_user_token(user_id)
        if not token:
            token = generate_token()
            await set_user_token(user_id, token)
        if is_grp:
            chat_id = callback_query.message.chat.id if callback_query.message else user_id
            try:
                await client.send_rich_message(
                    chat_id=chat_id,
                    receiver_user_id=user_id,
                    rich_message=InputRichMessage(html=f"""<h1>🔑 {html.escape(API_NAME)} Token</h1>
<blockquote>🔒 <b>Ephemeral:</b> Only visible to you in this group.</blockquote>
<table border="1"><tr><th>Bearer Token</th></tr><tr><td><code>{token}</code></td></tr></table>"""),
                )
                await callback_query.answer("🔑 Token generated ephemerally!", show_alert=False)
            except Exception:
                await callback_query.answer(f"🔑 Your API Token: {token}", show_alert=True)
        else:
            await callback_query.answer(f"🔑 Your API Token: {token}", show_alert=True)

    elif data == "api_implementation":
        token = await get_user_token(user_id)
        if not token:
            await callback_query.answer("❌ No token found. Use /start to generate one.", show_alert=True)
            return
        await callback_query.answer()
        shown_token = mask_token(token) if is_grp else token
        content_html = f"""{build_brand_banner_html("Select an integration guide or code sample below.")}
<table border="1">
  <tr><th>Field</th><th>Value</th></tr>
  <tr><td><b>Your Token</b></td><td><code>{shown_token}</code></td></tr>
  <tr><td><b>Base URL</b></td><td><code>{api_url()}</code></td></tr>
</table>
<details>
  <summary>Authentication Methods</summary>
  <p>Pass token as query param (<code>?token=...</code>) or header (<code>Authorization: Bearer ...</code>).</p>
</details>"""

        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("🌐 GET Examples", callback_data="impl_get_all", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("🐍 Python Code", callback_data="impl_python_all", style=ButtonStyle.PRIMARY),
                ],
                [
                    InlineKeyboardButton("📋 Quick Reference", callback_data="impl_quick_ref", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("🔙 Back to Menu", callback_data="back_menu", style=ButtonStyle.DEFAULT),
                ],
                *brand_rows,
            ]),
        )

    elif data == "usage_status":
        token = await get_user_token(user_id)
        if not token:
            await callback_query.answer("❌ No token found. Use /start to get one.", show_alert=True)
            return

        request_count = await get_user_request_count(user_id)
        limit = ADMIN_LIMIT if is_admin(user_id) else DAILY_LIMIT
        remaining = max(0, limit - request_count)
        disp_token = mask_token(token) if is_grp else token
        admin_badge = f"👑 Admin ({ADMIN_LIMIT:,} req/day)" if is_admin(user_id) else f"👤 Standard ({DAILY_LIMIT:,} req/day)"
        progress = min(int((request_count / max(limit, 1)) * 10), 10)
        bar = "🟩" * progress + "⬜" * (10 - progress)

        content_html = f"""{build_brand_banner_html("Real-time quota monitoring and rate limit status.")}
<table border="1">
  <tr><th>Metric</th><th>Status</th></tr>
  <tr><td><b>Token</b></td><td><code>{disp_token}</code></td></tr>
  <tr><td><b>Tier</b></td><td>{admin_badge}</td></tr>
  <tr><td><b>Used Today</b></td><td><b>{request_count:,}</b> / {limit:,}</td></tr>
  <tr><td><b>Remaining</b></td><td><b>{remaining:,}</b></td></tr>
  <tr><td><b>Quota Reset</b></td><td>Midnight UTC</td></tr>
  <tr><td><b>Progress</b></td><td>{bar}</td></tr>
</table>"""

        await callback_query.answer()
        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("🔄 Refresh", callback_data="usage_status", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("🔙 Back to Menu", callback_data="back_menu", style=ButtonStyle.DEFAULT),
                ],
                *brand_rows,
            ]),
        )

    elif data == "revoke_token":
        await callback_query.answer()
        content_html = f"""{build_brand_banner_html("⚠️ Revoke & regenerate your API token.")}
<blockquote><b>Are you sure?</b> This permanently invalidates your current token and creates a new one immediately.</blockquote>"""
        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("✅ Yes, Revoke", callback_data="confirm_revoke", style=ButtonStyle.DANGER),
                    InlineKeyboardButton("❌ Cancel", callback_data="back_menu", style=ButtonStyle.DEFAULT),
                ],
                *brand_rows,
            ]),
        )

    elif data == "confirm_revoke":
        await revoke_user_token(user_id)
        new_token = generate_token()
        await set_user_token(user_id, new_token)
        shown = mask_token(new_token) if is_grp else new_token

        await callback_query.answer("✅ Token revoked & regenerated!")
        content_html = f"""{build_brand_banner_html("Your old token has been destroyed and a fresh token is active.")}
<table border="1">
  <tr><th>Configuration</th><th>Value</th></tr>
  <tr><td><b>New Token</b></td><td><code>{shown}</code></td></tr>
  <tr><td><b>Status</b></td><td><b>Active &amp; Ready</b></td></tr>
</table>
<blockquote>⚠️ Update your bots and scripts with the new token.</blockquote>"""

        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("🔑 Copy / View Token", callback_data="view_token", style=ButtonStyle.SUCCESS),
                    InlineKeyboardButton("🔙 Back to Menu", callback_data="back_menu", style=ButtonStyle.DEFAULT),
                ],
                *brand_rows,
            ]),
        )

    elif data == "help":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""{build_brand_banner_html("Quick reference guide for bot commands and API endpoints.")}
<h2>🤖 Bot Commands</h2>
<table border="1">
  <tr><th>Command</th><th>Description</th></tr>
  <tr><td><code>/start</code></td><td>Provision or view your token</td></tr>
  <tr><td><code>/menu</code></td><td>Interactive main menu</td></tr>
  <tr><td><code>/api</code></td><td>All endpoints &amp; website link</td></tr>
  <tr><td><code>/status</code></td><td>Check daily quota consumption</td></tr>
  <tr><td><code>/token</code></td><td>View active API token</td></tr>
  <tr><td><code>/revoke</code></td><td>Regenerate your API token</td></tr>
  <tr><td><code>/ping</code></td><td>Latency &amp; uptime</td></tr>
</table>
<details>
  <summary>🐍 Python Quick Example</summary>
  <pre><code class="language-python">import requests
res = requests.get("{api_url('info')}", params={{"token": "{shown}", "q": "Kesariya"}})
print(res.json())</code></pre>
</details>"""

        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("📖 Full API Docs", callback_data="api_docs", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("🔙 Back to Menu", callback_data="back_menu", style=ButtonStyle.DEFAULT),
                ],
                *brand_rows,
            ]),
        )

    elif data == "impl_get_all":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""<h1>🌐 {html.escape(API_NAME)} — GET Examples</h1>
<h2>1. Video Info &amp; Stream URL</h2>
<pre><code>GET {api_url('info')}?token={shown}&amp;q=https://youtube.com/watch?v=dQw4w9WgXcQ</code></pre>
<h2>2. Direct Audio Stream / PyTgCalls Redirect</h2>
<pre><code>GET {api_url('stream')}?token={shown}&amp;mode=audio&amp;q=https://youtube.com/watch?v=dQw4w9WgXcQ
GET {api_url('stream/redirect')}?token={shown}&amp;mode=audio&amp;q=https://youtube.com/watch?v=dQw4w9WgXcQ</code></pre>
<h2>3. Playlist Extraction</h2>
<pre><code>GET {api_url('playlist')}?token={shown}&amp;url=PLAYLIST_URL</code></pre>
<h2>4. Free Search, Trending &amp; Health</h2>
<pre><code>GET {api_url('search')}?q=kesariya&amp;limit=5
GET {api_url('trending')}?limit=10
GET {api_url('health')}</code></pre>"""

        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to Implementation", callback_data="api_implementation", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "impl_python_all":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""<h1>🐍 {html.escape(API_NAME)} — Python Client</h1>
<pre><code class="language-python">import requests

API_TOKEN = "{shown}"
BASE_URL = "{api_url()}"
HEADERS = {{"Authorization": f"Bearer {{API_TOKEN}}"}}

def get_info(query_or_url: str):
    return requests.get(f"{{BASE_URL}}/info", params={{"q": query_or_url}}, headers=HEADERS, timeout=30).json()

def get_stream(url: str, mode: str = "audio"):
    return requests.get(f"{{BASE_URL}}/stream", params={{"q": url, "mode": mode}}, headers=HEADERS, timeout=30).json()

def search_songs(query: str, limit: int = 5):
    return requests.get(f"{{BASE_URL}}/search", params={{"q": query, "limit": limit}}, timeout=15).json()</code></pre>"""

        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("📄 Client Class", callback_data="impl_python_part2", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("🔧 Error Handling", callback_data="impl_python_errors", style=ButtonStyle.PRIMARY),
                ],
                [InlineKeyboardButton("🔙 Back to Implementation", callback_data="api_implementation", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "impl_python_part2":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""<h1>🐍 {html.escape(API_NAME)} — Reusable Class</h1>
<pre><code class="language-python">import requests

class MGBMusicAPI:
    def __init__(self, token: str = "{shown}", base_url: str = "{api_url()}"):
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({{"Authorization": f"Bearer {{token}}"}})

    def info(self, q: str):
        r = self.session.get(f"{{self.base_url}}/info", params={{"q": q}}, timeout=30)
        r.raise_for_status()
        return r.json()

    def stream(self, q: str, mode: str = "audio"):
        r = self.session.get(f"{{self.base_url}}/stream", params={{"q": q, "mode": mode}}, timeout=30)
        r.raise_for_status()
        return r.json()

    def playlist(self, url: str):
        r = self.session.get(f"{{self.base_url}}/playlist", params={{"url": url}}, timeout=30)
        r.raise_for_status()
        return r.json()

    def quota(self):
        return self.session.get(f"{{self.base_url}}/rate-limit-status", timeout=10).json()</code></pre>"""

        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("📄 Basic Code", callback_data="impl_python_all", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("🔧 Error Handling", callback_data="impl_python_errors", style=ButtonStyle.PRIMARY),
                ],
                [InlineKeyboardButton("🔙 Back to Implementation", callback_data="api_implementation", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "impl_python_errors":
        await callback_query.answer()
        content_html = """<h1>🔧 Error Handling &amp; Best Practices</h1>
<pre><code class="language-python">import time, requests

def safe_call(fn, *args, retries=3):
    for _ in range(retries):
        try:
            return fn(*args)
        except requests.HTTPError as e:
            if e.response.status_code == 429:
                print("Daily quota reached. Resets at midnight UTC.")
                return None
            if e.response.status_code == 401:
                print("Invalid token. Run /token in bot.")
                return None
            time.sleep(1)
        except requests.RequestException:
            time.sleep(1)
    return None</code></pre>"""

        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to Implementation", callback_data="api_implementation", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "impl_quick_ref":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""<h1>📋 {html.escape(API_NAME)} — Quick Reference</h1>
<table border="1">
  <tr><th>Resource</th><th>Value</th></tr>
  <tr><td><b>Token</b></td><td><code>{shown}</code></td></tr>
  <tr><td><b>Base URL</b></td><td><code>{api_url()}</code></td></tr>
  <tr><td><b>Swagger Docs</b></td><td><code>{api_url('docs')}</code></td></tr>
</table>
<h2>Supported Platforms</h2>
<blockquote>YouTube • Spotify • Apple Music • JioSaavn • SoundCloud • Amazon Music</blockquote>"""

        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to Implementation", callback_data="api_implementation", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "api_docs":
        await callback_query.answer()
        content_html = f"""{build_brand_banner_html("Interactive endpoint documentation and schemas.")}
<table border="1">
  <tr><th>Feature</th><th>Specification</th></tr>
  <tr><td><b>Base URL</b></td><td><code>{api_url()}/</code></td></tr>
  <tr><td><b>Authentication</b></td><td><code>?token=TOKEN</code> or <code>Authorization: Bearer TOKEN</code></td></tr>
  <tr><td><b>Daily Quota</b></td><td>{DAILY_LIMIT:,} req/day (Standard) • {ADMIN_LIMIT:,} (Admin)</td></tr>
</table>
<p>Select any endpoint category below:</p>"""

        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [
                    InlineKeyboardButton("🎥 /info", callback_data="api_info", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("🎧 /stream", callback_data="api_stream", style=ButtonStyle.PRIMARY),
                ],
                [
                    InlineKeyboardButton("🔍 /search", callback_data="api_search", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("📑 /playlist", callback_data="api_playlist", style=ButtonStyle.PRIMARY),
                ],
                [
                    InlineKeyboardButton("☁️ /try", callback_data="api_try", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("📊 Rate Limit", callback_data="api_ratelimit", style=ButtonStyle.PRIMARY),
                ],
                [
                    InlineKeyboardButton("❤️ /health", callback_data="api_health", style=ButtonStyle.PRIMARY),
                    InlineKeyboardButton("🔙 Back to Menu", callback_data="back_menu", style=ButtonStyle.DEFAULT),
                ],
                *brand_rows,
            ]),
        )

    elif data == "api_info":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""<h1>🎥 /info Endpoint</h1>
<blockquote>Returns metadata, thumbnail, related tracks, and a direct stream URL in one call.</blockquote>
<table border="1">
  <tr><th>Param</th><th>Type</th><th>Description</th></tr>
  <tr><td><code>q</code></td><td>string</td><td>YouTube URL or song search query</td></tr>
  <tr><td><code>max_results</code></td><td>int</td><td>1–10 results for search queries (default 1)</td></tr>
  <tr><td><code>token</code></td><td>string</td><td>Your personal API token</td></tr>
</table>
<pre><code>GET {api_url('info')}?token={shown}&amp;q=Kesariya</code></pre>"""
        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to API Docs", callback_data="api_docs", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "api_stream":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""<h1>🎧 /stream &amp; /stream/redirect</h1>
<blockquote>High-speed proxied audio/video stream URLs built for Telegram VC music bots (PyTgCalls).</blockquote>
<table border="1">
  <tr><th>Param</th><th>Type</th><th>Description</th></tr>
  <tr><td><code>q</code></td><td>string</td><td>YouTube, Spotify, Apple Music, JioSaavn or SoundCloud URL</td></tr>
  <tr><td><code>mode</code></td><td>string</td><td><code>audio</code> or <code>video</code> (default video)</td></tr>
  <tr><td><code>token</code></td><td>string</td><td>Your personal API token</td></tr>
</table>
<pre><code>GET {api_url('stream')}?token={shown}&amp;mode=audio&amp;q=VIDEO_URL
GET {api_url('stream/redirect')}?token={shown}&amp;mode=audio&amp;q=VIDEO_URL</code></pre>"""
        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to API Docs", callback_data="api_docs", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "api_search":
        await callback_query.answer()
        content_html = f"""<h1>🔍 /search, /trending &amp; /suggest (FREE)</h1>
<blockquote>Public endpoints — zero quota consumed, no token required.</blockquote>
<pre><code>GET {api_url('search')}?q=Arijit+Singh&amp;limit=5
GET {api_url('trending')}?limit=10
GET {api_url('suggest')}?q=Kesariya&amp;limit=5</code></pre>"""
        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to API Docs", callback_data="api_docs", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "api_playlist":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""<h1>📑 /playlist Endpoint</h1>
<blockquote>Extract all tracks from standard YouTube playlists or Radio Mixes (<code>RD...</code>).</blockquote>
<pre><code>GET {api_url('playlist')}?token={shown}&amp;url=https://www.youtube.com/playlist?list=PLAYLIST_ID</code></pre>"""
        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to API Docs", callback_data="api_docs", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "api_try":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""<h1>☁️ /try Endpoint (Telegram Channel Cache)</h1>
<blockquote>Downloads audio/video via yt-dlp, uploads to the cache channel, and returns an instant cached Telegram link on future requests.</blockquote>
<pre><code>GET {api_url('try')}?token={shown}&amp;q=Kesariya&amp;video=false</code></pre>"""
        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to API Docs", callback_data="api_docs", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "api_ratelimit":
        user_token = await get_user_token(user_id) or "YOUR_TOKEN"
        shown = mask_token(user_token) if is_grp else user_token
        await callback_query.answer()
        content_html = f"""<h1>📊 /rate-limit-status Endpoint</h1>
<blockquote>Inspect your current daily usage and remaining quota via HTTP.</blockquote>
<pre><code>GET {api_url('rate-limit-status')}?token={shown}</code></pre>"""
        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to API Docs", callback_data="api_docs", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "api_health":
        await callback_query.answer()
        content_html = f"""<h1>❤️ /health Endpoint</h1>
<blockquote>Uptime monitoring probe (Free, no auth required).</blockquote>
<pre><code>GET {api_url('health')}
# Response: {{"status": "ok", "service": "{html.escape(API_NAME)}"}}</code></pre>"""
        await _safe_edit(
            callback_query,
            content_html,
            InlineKeyboardMarkup([
                [InlineKeyboardButton("🔙 Back to API Docs", callback_data="api_docs", style=ButtonStyle.DEFAULT)],
                *brand_rows,
            ]),
        )

    elif data == "back_menu":
        await callback_query.answer()
        banner = build_brand_banner_html(
            "Choose an option below to manage your token, check usage, or view endpoint docs."
        )
        content_html = f"""{banner}
<table border="1">
  <tr><th>Feature</th><th>Description</th></tr>
  <tr><td><b>🔧 Implementation</b></td><td>Code examples (Python, cURL, GET)</td></tr>
  <tr><td><b>📊 Usage Status</b></td><td>Live quota tracking &amp; reset timers</td></tr>
  <tr><td><b>📖 All API Docs</b></td><td>Complete parameters &amp; responses</td></tr>
</table>"""
        await _safe_edit(callback_query, content_html, build_main_menu_keyboard())

    elif data == "admin_refresh_stats":
        if not is_admin(user_id):
            await callback_query.answer("❌ Admin only.", show_alert=True)
            return

        await callback_query.answer("🔄 Refreshing statistics...")
        try:
            from plugins.admin import _build_stats
            stats_html = await _build_stats(client)
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("🔄 Refresh Stats", callback_data="admin_refresh_stats", style=ButtonStyle.PRIMARY)],
                *brand_rows,
            ])
            await _safe_edit(callback_query, stats_html, keyboard)
        except Exception as e:
            await _safe_edit(
                callback_query,
                f"<blockquote>❌ <b>Refresh failed:</b> {html.escape(str(e))}</blockquote>",
                InlineKeyboardMarkup(brand_rows),
            )
