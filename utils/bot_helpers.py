"""Pyrogram-specific helper utilities — MGB MUSIC API."""

import html
import logging
import re
from pyrogram import enums
from pyrogram.types import InlineKeyboardButton
from pyrogram.enums import ButtonStyle

from config import (
    API_NAME,
    API_IMAGE,
    OWNER_URL,
    GROUP_URL,
    CHANNEL_URL,
    BASE_URL,
)

logger = logging.getLogger("mgb_music_api.bot_helpers")


def build_brand_banner_html(subtitle: str = "") -> str:
    """Return top rich-HTML banner block with API image and title."""
    sub = f"<blockquote>{subtitle}</blockquote>" if subtitle else ""
    img_block = f'<p><img src="{html.escape(API_IMAGE)}" alt="{html.escape(API_NAME)}" /></p>' if API_IMAGE else ""
    return f'{img_block}<h1>🎵 {html.escape(API_NAME)}</h1>{sub}'


def build_brand_url_buttons(include_website: bool = True) -> list[list[InlineKeyboardButton]]:
    """Return styled Telegram URL buttons for Owner, Group, Channel, and API Website."""
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton("💬 Support Group", url=GROUP_URL, style=ButtonStyle.PRIMARY),
            InlineKeyboardButton("📢 Updates Channel", url=CHANNEL_URL, style=ButtonStyle.PRIMARY),
        ],
    ]
    bottom_row = [
        InlineKeyboardButton("👑 Owner", url=OWNER_URL, style=ButtonStyle.SUCCESS),
    ]
    if include_website and BASE_URL and BASE_URL.startswith(("http://", "https://")) and "0.0.0.0" not in BASE_URL:
        bottom_row.append(
            InlineKeyboardButton("🌐 API Website", url=BASE_URL, style=ButtonStyle.DEFAULT)
        )
    rows.append(bottom_row)
    return rows


def _rich_html_to_telegram_html(raw_html: str) -> str:
    """Convert InputRichMessage HTML subset cleanly into standard Telegram HTML fallback."""
    if not raw_html:
        return ""
    text = raw_html
    text = re.sub(r"<img[^>]*>", "", text, flags=re.I)
    text = re.sub(r"<h1[^>]*>(.*?)</h1>", r"<b>\1</b>\n\n", text, flags=re.I | re.S)
    text = re.sub(r"<h2[^>]*>(.*?)</h2>", r"\n<b>▸ \1</b>\n", text, flags=re.I | re.S)
    text = re.sub(r"<h3[^>]*>(.*?)</h3>", r"\n<b>• \1</b>\n", text, flags=re.I | re.S)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = re.sub(r"<p[^>]*>", "", text, flags=re.I)
    text = re.sub(r"<details[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"</details>", "\n", text, flags=re.I)
    text = re.sub(r"<summary[^>]*>(.*?)</summary>", r"<b>\1</b>\n", text, flags=re.I | re.S)
    text = re.sub(r"<tr[^>]*>", "", text, flags=re.I)
    text = re.sub(r"</tr>", "\n", text, flags=re.I)
    text = re.sub(r"<th[^>]*>(.*?)</th>", r"<b>\1</b> | ", text, flags=re.I | re.S)
    text = re.sub(r"<td[^>]*>(.*?)</td>", r"\1 | ", text, flags=re.I | re.S)
    text = re.sub(r"</?table[^>]*>", "", text, flags=re.I)
    text = re.sub(r"\|\s*\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


async def send_smart_rich_message(
    client,
    chat_id: int,
    receiver_user_id: int | None = None,
    rich_message=None,
    fallback_rich_message=None,
    reply_markup=None,
    with_photo_fallback: bool = True,
):
    """Send a rich HTML message with ephemeral group support and safe Telegram HTML/photo fallback."""
    if receiver_user_id and rich_message:
        try:
            await client.send_rich_message(
                chat_id=chat_id,
                receiver_user_id=receiver_user_id,
                rich_message=rich_message,
                reply_markup=reply_markup,
            )
            return
        except Exception as e:
            logger.debug(f"[EPHEMERAL FAIL] {e} — falling back to regular rich message")

    target = fallback_rich_message or rich_message
    if not target:
        return

    try:
        await client.send_rich_message(
            chat_id=chat_id,
            rich_message=target,
            reply_markup=reply_markup,
        )
    except Exception as e:
        logger.debug(f"[RICH MSG FAIL] {e} — falling back to standard HTML message")
        raw_html = getattr(target, "html", "") or ""
        tg_html = _rich_html_to_telegram_html(raw_html)
        if with_photo_fallback and API_IMAGE and len(tg_html) <= 1020:
            try:
                await client.send_photo(
                    chat_id=chat_id,
                    photo=API_IMAGE,
                    caption=tg_html,
                    parse_mode=enums.ParseMode.HTML,
                    reply_markup=reply_markup,
                )
                return
            except Exception:
                pass
        await client.send_message(
            chat_id=chat_id,
            text=tg_html[:4090],
            parse_mode=enums.ParseMode.HTML,
            reply_markup=reply_markup,
            disable_web_page_preview=False,
        )
