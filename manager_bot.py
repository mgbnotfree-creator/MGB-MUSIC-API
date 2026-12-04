import asyncio
import logging

_loop = asyncio.new_event_loop()
asyncio.set_event_loop(_loop)

from pyrogram import Client, filters, idle
from pyrogram.errors import MessageNotModified
from pyrogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

import config
from database import (
    count_active_user_keys,
    create_api_key,
    get_global_stats,
    get_or_create_user,
    init_db,
    list_user_keys,
    promote_reseller,
    revoke_key,
    rotate_key,
    set_user_ban,
    update_key_plan,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("mgb_manager_bot")

config.validate_env(["API_ID", "API_HASH", "API_BOT_TOKEN", "MONGO_URI"])

app = Client(
    "mgb_api_manager_bot",
    api_id=config.API_ID,
    api_hash=config.API_HASH,
    bot_token=config.API_BOT_TOKEN,
)


def dashboard_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("My Keys & Usage", callback_data="mgb_keys"),
                InlineKeyboardButton("+ Create Client Key", callback_data="mgb_newclient"),
            ],
            [
                InlineKeyboardButton("Music Bot Docs", callback_data="mgb_docs"),
                InlineKeyboardButton("Auto-Provision API", callback_data="mgb_reseller_docs"),
            ],
        ]
    )


async def safe_edit(message: Message, text: str, reply_markup: InlineKeyboardMarkup):
    try:
        await message.edit_text(text, reply_markup=reply_markup, disable_web_page_preview=True)
    except MessageNotModified:
        pass


async def render_keys_dashboard(user_id: int, name: str) -> str:
    user, _ = await get_or_create_user(user_id, name)
    keys = await list_user_keys(user_id)
    active_count = sum(1 for k in keys if k.get("is_active"))

    lines = [
        "**MGB Music API Dashboard**",
        f"**Account Role:** `{user['role'].upper()}`",
        f"**Active Keys:** `{active_count} / {user['max_keys']}`",
        f"**Max Limit / Key:** `{user['max_limit_per_key']} req/day`\n",
    ]

    for idx, k in enumerate(keys[:10], start=1):
        tag = "MASTER" if k.get("is_primary") else "CLIENT"
        state = "Active" if k.get("is_active") else "Revoked"
        exp = k["expires_at"].strftime("%Y-%m-%d")
        lines.append(
            f"**{idx}. {k['label']}** (`{tag}` | `{state}`)\n"
            f"   Key: `{k['api_key']}`\n"
            f"   Usage: `{k['requests_today']}/{k['daily_limit']}` | Exp: `{exp}`"
        )

    if len(keys) > 10:
        lines.append(f"\n...aur `{len(keys) - 10}` keys (`/api/v1/keys/list` par dekhein).")

    lines.append(
        "\n**Quick Commands:**\n"
        "`/newkey <BotYaClientName>` — Alag client ke liye nayi key\n"
        "`/revoke <api_key>` — Client key band karein\n"
        "`/rotate <api_key>` — Key reset karein"
    )
    return "\n".join(lines)


def render_music_docs() -> str:
    base = config.API_BASE_URL
    return (
        "**Music Bot Integration Guide**\n\n"
        "Apne Music Bot ke `.env` mein ye 2 variables dalein:\n"
        f"`MGB_API_URL={base}`\n"
        "`MGB_API_KEY=YOUR_KEY`\n\n"
        "**Endpoints:**\n"
        f"1. **Search:** `GET {base}/api/v1/search?query=Kesariya&limit=5`\n"
        f"2. **Track Info:** `GET {base}/api/v1/track/{{video_id}}`\n"
        f"3. **Stream Payload:** `GET {base}/api/v1/stream/{{video_id}}?media_type=audio`\n"
        f"4. **Quota Check:** `GET {base}/api/v1/me`\n\n"
        "**Header:** `X-API-Key: YOUR_KEY` (ya query `?api_key=YOUR_KEY`)"
    )


def render_reseller_docs() -> str:
    base = config.API_BASE_URL
    return (
        "**Automatic Client Key Provisioning API**\n\n"
        "Apni **MASTER** key use karke alag-alag logo ko automatically separate API keys issue karein:\n\n"
        f"**1. Auto-Create Key:**\n`POST {base}/api/v1/keys/create`\n"
        "Header: `X-API-Key: YOUR_MASTER_KEY`\n"
        "JSON Body:\n"
        '`{"client_name": "RahulMusicBot", "daily_limit": 500, "valid_days": 30}`\n\n'
        f"**2. List All Issued Keys:**\n`GET {base}/api/v1/keys/list`\n\n"
        f"**3. Revoke Client Key:**\n`DELETE {base}/api/v1/keys/revoke/{{target_key}}`\n\n"
        f"**4. Rotate Client Key:**\n`PATCH {base}/api/v1/keys/rotate/{{target_key}}`"
    )


@app.on_message(filters.command(["start", "mykeys"]) & filters.private)
async def start_cmd(_, message: Message):
    if not message.from_user:
        return
    text = await render_keys_dashboard(message.from_user.id, message.from_user.first_name or "User")
    await message.reply_text(text, reply_markup=dashboard_keyboard(), disable_web_page_preview=True)


@app.on_message(filters.command("newkey") & filters.private)
async def newkey_cmd(_, message: Message):
    if not message.from_user:
        return
    user, primary = await get_or_create_user(message.from_user.id, message.from_user.first_name or "User")
    if user.get("is_banned"):
        return await message.reply_text("Aapka account suspended hai.")

    active_count = await count_active_user_keys(user["user_id"])
    if active_count >= user["max_keys"]:
        return await message.reply_text(
            f"Active key limit (`{user['max_keys']}`) poori ho gayi hai. "
            "Purani key `/revoke <api_key>` se band karein ya admin se reseller plan lein."
        )

    label = " ".join(message.command[1:]).strip() if len(message.command) > 1 else f"Client-{active_count + 1}"
    created = await create_api_key(
        owner_id=user["user_id"],
        label=label,
        daily_limit=user["max_limit_per_key"],
        valid_days=config.DEFAULT_KEY_VALID_DAYS,
        is_primary=False,
        can_provision=False,
        issued_via_key=primary["api_key"],
    )
    await message.reply_text(
        "**Nayi Client API Key Ready Hai!**\n\n"
        f"**Client Name:** `{created['label']}`\n"
        f"**API Key:** `{created['api_key']}`\n"
        f"**Daily Limit:** `{created['daily_limit']}`\n"
        f"**Expires:** `{created['expires_at'].strftime('%Y-%m-%d')}`",
        reply_markup=dashboard_keyboard(),
    )


@app.on_message(filters.command("revoke") & filters.private)
async def revoke_cmd(_, message: Message):
    if not message.from_user:
        return
    if len(message.command) != 2:
        return await message.reply_text("Usage: `/revoke <client_api_key>`")
    ok = await revoke_key(message.from_user.id, message.command[1].strip())
    if ok:
        await message.reply_text("Client API key turant revoke kar di gayi hai.")
    else:
        await message.reply_text("Key nahi mili, ya ye aapki Primary key hai.")


@app.on_message(filters.command("rotate") & filters.private)
async def rotate_cmd(_, message: Message):
    if not message.from_user:
        return
    if len(message.command) != 2:
        return await message.reply_text("Usage: `/rotate <api_key>`")
    fresh = await rotate_key(message.from_user.id, message.command[1].strip())
    if fresh:
        await message.reply_text(f"Key rotate ho gayi hai.\n**New Key:** `{fresh}`")
    else:
        await message.reply_text("Key nahi mili ya aapki nahi hai.")


@app.on_callback_query(filters.regex("^mgb_"))
async def cb_handler(_, query: CallbackQuery):
    data = query.data
    uid = query.from_user.id
    name = query.from_user.first_name or "User"

    if data == "mgb_keys":
        text = await render_keys_dashboard(uid, name)
        await safe_edit(query.message, text, dashboard_keyboard())
        await query.answer("Refreshed")

    elif data == "mgb_newclient":
        user, primary = await get_or_create_user(uid, name)
        if user.get("is_banned"):
            return await query.answer("Account suspended.", show_alert=True)
        active = await count_active_user_keys(uid)
        if active >= user["max_keys"]:
            return await query.answer(f"Limit reached ({active}/{user['max_keys']}).", show_alert=True)

        created = await create_api_key(
            owner_id=uid,
            label=f"MusicBot-{active + 1}",
            daily_limit=user["max_limit_per_key"],
            valid_days=config.DEFAULT_KEY_VALID_DAYS,
            is_primary=False,
            can_provision=False,
            issued_via_key=primary["api_key"],
        )
        await safe_edit(
            query.message,
            "**Nayi Client Key Generate Ho Gayi:**\n\n"
            f"**Label:** `{created['label']}`\n"
            f"**API Key:** `{created['api_key']}`\n"
            f"**Daily Limit:** `{created['daily_limit']}`",
            dashboard_keyboard(),
        )
        await query.answer("New client key created!", show_alert=True)

    elif data == "mgb_docs":
        await safe_edit(query.message, render_music_docs(), dashboard_keyboard())
        await query.answer()

    elif data == "mgb_reseller_docs":
        await safe_edit(query.message, render_reseller_docs(), dashboard_keyboard())
        await query.answer()


def _is_owner(_, __, message: Message) -> bool:
    return bool(message.from_user and config.OWNER_ID and message.from_user.id == config.OWNER_ID)


owner_only = filters.create(_is_owner)


@app.on_message(filters.command("stats") & owner_only)
async def stats_cmd(_, message: Message):
    s = await get_global_stats()
    await message.reply_text(
        "**MGB API Platform Stats**\n\n"
        f"• **Total Users:** `{s['total_users']}`\n"
        f"• **Resellers:** `{s['resellers']}`\n"
        f"• **Active API Keys:** `{s['active_keys']}`\n"
        f"• **Total API Requests:** `{s['total_hits']}`"
    )


@app.on_message(filters.command("reseller") & owner_only)
async def reseller_cmd(_, message: Message):
    if len(message.command) != 4:
        return await message.reply_text("Usage: `/reseller <user_id> <max_keys> <daily_limit_per_key>`")
    try:
        uid = int(message.command[1])
        max_keys = int(message.command[2])
        per_key_limit = int(message.command[3])
    except ValueError:
        return await message.reply_text("Teeno values valid integers honi chahiye.")

    ok = await promote_reseller(uid, max_keys, per_key_limit)
    if ok:
        await message.reply_text(
            f"User `{uid}` ko **Reseller** bana diya gaya hai.\n"
            f"Max Keys: `{max_keys}` | Limit/Key: `{per_key_limit}/day`"
        )
    else:
        await message.reply_text("User database mein nahi mila (pehle unse `/start` karwayein).")


@app.on_message(filters.command("setplan") & owner_only)
async def setplan_cmd(_, message: Message):
    if len(message.command) != 4:
        return await message.reply_text("Usage: `/setplan <api_key> <daily_limit> <valid_days>`")
    try:
        key = message.command[1].strip()
        limit = int(message.command[2])
        days = int(message.command[3])
    except ValueError:
        return await message.reply_text("Daily limit aur days valid integers hone chahiye.")

    ok = await update_key_plan(key, limit, days)
    if ok:
        await message.reply_text(f"Key updated: `{limit}` req/day, `{days}` days validity.")
    else:
        await message.reply_text("API key database mein nahi mili.")


@app.on_message(filters.command(["ban", "unban"]) & owner_only)
async def ban_cmd(_, message: Message):
    if len(message.command) != 2:
        return await message.reply_text(f"Usage: `/{message.command[0]} <user_id>`")
    try:
        uid = int(message.command[1])
    except ValueError:
        return await message.reply_text("Valid numeric user_id dein.")

    banned = message.command[0].lower() == "ban"
    ok = await set_user_ban(uid, banned)
    if ok:
        action = "banned (saari keys disabled)" if banned else "unbanned (keys re-enabled)"
        await message.reply_text(f"User `{uid}` -> **{action}**.")
    else:
        await message.reply_text("User nahi mila.")


async def main():
    await init_db()
    await app.start()
    logger.info("MGB API Manager Bot running...")
    try:
        await idle()
    finally:
        await app.stop()
        logger.info("MGB API Manager Bot stopped cleanly.")


if __name__ == "__main__":
    _loop.run_until_complete(main())
