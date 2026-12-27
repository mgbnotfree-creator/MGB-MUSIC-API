import html
from pyrogram import Client, filters
from pyrogram.types import Message, InlineKeyboardMarkup, InlineKeyboardButton, InputRichMessage
from pyrogram.enums import ButtonStyle

from config import DAILY_LIMIT, ADMIN_LIMIT, API_NAME, OWNER_USERNAME, OWNER_URL
from tools import (
    get_user_token,
    get_user_request_count,
    is_admin,
    mask_token,
    is_group_chat,
    send_smart_rich_message,
    build_brand_url_buttons,
    build_brand_banner_html,
)


@Client.on_message(filters.command("status"))
async def status_command(client: Client, message: Message):
    if not message.from_user:
        return
    user_id = message.from_user.id
    token = await get_user_token(user_id)
    is_grp = is_group_chat(message)
    receiver_uid = user_id if is_grp else None
    brand_rows = build_brand_url_buttons()

    if not token:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🚀 Generate API Token", callback_data="get_token", style=ButtonStyle.SUCCESS)],
            *brand_rows,
        ])
        banner = build_brand_banner_html("❌ You don't have an active API token yet. Click below to generate one immediately.")
        content_html_ephemeral = banner + (
            "<blockquote>🔒 <b>Ephemeral:</b> Only visible to you in this group.</blockquote>" if is_grp else ""
        )
        content_html_fallback = banner + """
<details>
  <summary>🔒 Group Chat Privacy Notice</summary>
  <blockquote>DM the bot /status or promote bot to admin to receive private ephemeral messages.</blockquote>
</details>"""

        await send_smart_rich_message(
            client=client,
            chat_id=message.chat.id,
            receiver_user_id=receiver_uid,
            rich_message=InputRichMessage(html=content_html_ephemeral),
            fallback_rich_message=InputRichMessage(html=content_html_fallback),
            reply_markup=keyboard,
        )
        return

    request_count = await get_user_request_count(user_id)
    limit = ADMIN_LIMIT if is_admin(user_id) else DAILY_LIMIT
    remaining = max(0, limit - request_count)

    progress = min(int((request_count / max(limit, 1)) * 10), 10)
    bar = "🟩" * progress + "⬜" * (10 - progress)

    disp_token_private = token
    disp_token_masked = mask_token(token)
    admin_badge = f"👑 Admin ({ADMIN_LIMIT:,} req/day)" if is_admin(user_id) else f"👤 Standard ({DAILY_LIMIT:,} req/day)"
    banner = build_brand_banner_html("Real-time quota monitoring and rate limit tracking.")

    content_html_ephemeral = f"""{banner}
<table border="1">
  <tr><th>Property</th><th>Value</th></tr>
  <tr><td><b>API Token</b></td><td><code>{disp_token_private}</code></td></tr>
  <tr><td><b>Tier</b></td><td>{admin_badge}</td></tr>
  <tr><td><b>Used Today</b></td><td><b>{request_count:,}</b> / {limit:,}</td></tr>
  <tr><td><b>Remaining</b></td><td><b>{remaining:,}</b></td></tr>
  <tr><td><b>Reset Timer</b></td><td>Midnight UTC</td></tr>
  <tr><td><b>Progress</b></td><td>{bar}</td></tr>
  <tr><td><b>Owner</b></td><td><a href="{OWNER_URL}">@{html.escape(OWNER_USERNAME)}</a></td></tr>
</table>"""

    if is_grp:
        content_html_ephemeral += (
            "<blockquote>🔒 <b>Ephemeral Message:</b> This usage status and your API token are only visible to you in this group.</blockquote>"
        )

    content_html_fallback = f"""{banner}
<table border="1">
  <tr><th>Property</th><th>Value</th></tr>
  <tr><td><b>API Token</b></td><td><code>{disp_token_masked}</code></td></tr>
  <tr><td><b>Tier</b></td><td>{admin_badge}</td></tr>
  <tr><td><b>Used Today</b></td><td><b>{request_count:,}</b> / {limit:,}</td></tr>
  <tr><td><b>Remaining</b></td><td><b>{remaining:,}</b></td></tr>
  <tr><td><b>Reset Timer</b></td><td>Midnight UTC</td></tr>
  <tr><td><b>Progress</b></td><td>{bar}</td></tr>
  <tr><td><b>Owner</b></td><td><a href="{OWNER_URL}">@{html.escape(OWNER_USERNAME)}</a></td></tr>
</table>
<details>
  <summary>🔒 Group Chat Privacy Notice</summary>
  <blockquote>Token is masked for group security. DM the bot /status or promote bot to admin for private ephemeral responses.</blockquote>
</details>"""

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("🔄 Refresh", callback_data="usage_status", style=ButtonStyle.PRIMARY),
            InlineKeyboardButton("🔑 View Token", callback_data="view_token", style=ButtonStyle.PRIMARY),
        ],
        [
            InlineKeyboardButton("📱 Main Menu", callback_data="back_menu", style=ButtonStyle.DEFAULT),
        ],
        *brand_rows,
    ])

    await send_smart_rich_message(
        client=client,
        chat_id=message.chat.id,
        receiver_user_id=receiver_uid,
        rich_message=InputRichMessage(html=content_html_ephemeral),
        fallback_rich_message=InputRichMessage(html=content_html_fallback),
        reply_markup=keyboard,
    )


@Client.on_message(filters.command("token"))
async def token_command(client: Client, message: Message):
    if not message.from_user:
        return
    user_id = message.from_user.id
    token = await get_user_token(user_id)
    is_grp = is_group_chat(message)
    receiver_uid = user_id if is_grp else None
    brand_rows = build_brand_url_buttons()

    if token:
        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📊 Check Usage", callback_data="usage_status", style=ButtonStyle.PRIMARY),
                InlineKeyboardButton("🔄 Revoke Token", callback_data="revoke_token", style=ButtonStyle.DANGER),
            ],
            [
                InlineKeyboardButton("📱 Main Menu", callback_data="back_menu", style=ButtonStyle.DEFAULT),
            ],
            *brand_rows,
        ])

        banner_ephemeral = build_brand_banner_html(
            "🔒 <b>Ephemeral Message:</b> This token is only visible to you in this group."
            if is_grp else f"Keep your {html.escape(API_NAME)} token secure and pass it in your API requests."
        )
        content_html_ephemeral = f"""{banner_ephemeral}
<table border="1">
  <tr><th>Active Bearer Token</th></tr>
  <tr><td><code>{token}</code></td></tr>
</table>"""

        content_html_fallback = f"""{build_brand_banner_html("Token masked for group security.")}
<details>
  <summary>🔒 Token Masked</summary>
  <blockquote>DM the bot /token to view your full token or promote bot to admin.</blockquote>
</details>
<table border="1">
  <tr><th>Active Bearer Token</th></tr>
  <tr><td><code>{mask_token(token)}</code></td></tr>
</table>"""

        await send_smart_rich_message(
            client=client,
            chat_id=message.chat.id,
            receiver_user_id=receiver_uid,
            rich_message=InputRichMessage(html=content_html_ephemeral),
            fallback_rich_message=InputRichMessage(html=content_html_fallback),
            reply_markup=keyboard,
        )
    else:
        keyboard = InlineKeyboardMarkup([
            [InlineKeyboardButton("🚀 Generate API Token", callback_data="get_token", style=ButtonStyle.SUCCESS)],
            *brand_rows,
        ])
        banner = build_brand_banner_html("❌ You don't have an active token yet. Click below to provision one.")
        content_html_ephemeral = banner + (
            "<blockquote>🔒 <b>Ephemeral:</b> Only visible to you in this group.</blockquote>" if is_grp else ""
        )
        content_html_fallback = banner + """
<details>
  <summary>🔒 Group Chat Privacy Notice</summary>
  <blockquote>DM the bot /token or promote bot to admin to receive private ephemeral messages.</blockquote>
</details>"""

        await send_smart_rich_message(
            client=client,
            chat_id=message.chat.id,
            receiver_user_id=receiver_uid,
            rich_message=InputRichMessage(html=content_html_ephemeral),
            fallback_rich_message=InputRichMessage(html=content_html_fallback),
            reply_markup=keyboard,
        )
