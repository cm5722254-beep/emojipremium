"""Shared FSM states, keyboards, emoji helpers, and rate limiter for handlers."""

from __future__ import annotations

import asyncio
import logging
import re
import shutil
import time
import unicodedata
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    MessageEntity,
    ReplyKeyboardMarkup,
)

from bot.i18n import STRINGS, t
from bot.premium_emojis import DEFAULT_BUTTON_ICONS, pe_id


class PackStates(StatesGroup):
    """FSM states for pack creation, editing, and admin start customization."""

    waiting_title = State()
    collecting = State()
    waiting_emoji = State()
    waiting_start_content = State()


class RateLimiter:
    """Sliding-window per-user rate limiter."""

    def __init__(self, limit_per_min: int = 20, window_sec: float = 60.0) -> None:
        self.limit = max(1, limit_per_min)
        self.window_sec = window_sec
        self._hits: dict[int, deque[float]] = defaultdict(deque)

    def check(self, user_id: int) -> bool:
        """Record an action for user_id; return True if allowed, False if rate-limited."""
        now = time.monotonic()
        bucket = self._hits[user_id]
        cutoff = now - self.window_sec
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.limit:
            return False
        bucket.append(now)
        return True


class UserLockRegistry:
    """Per-user asyncio locks to prevent FSM race conditions between media and /done."""

    def __init__(self) -> None:
        self._locks: dict[int, asyncio.Lock] = {}

    def get(self, user_id: int) -> asyncio.Lock:
        lock = self._locks.get(user_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[user_id] = lock
        return lock


def _resolve_button_icons(
    start_config: dict[str, Any] | None = None,
    *,
    plain_fallback: bool = False,
) -> dict[str, str]:
    if plain_fallback or (start_config and start_config.get("disabled")):
        return {}
    icons = dict(DEFAULT_BUTTON_ICONS)
    custom = (start_config or {}).get("button_icons") or {}
    for key, val in custom.items():
        if val:
            icons[key] = str(val)
    return icons


def main_menu_keyboard(
    lang: str,
    start_config: dict[str, Any] | None = None,
    *,
    plain_fallback: bool = False,
) -> ReplyKeyboardMarkup:
    icons = _resolve_button_icons(start_config, plain_fallback=plain_fallback)
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(
                    text=t("btn_newpack", lang),
                    icon_custom_emoji_id=icons.get("btn_newpack"),
                    style=None if plain_fallback else "primary",
                ),
                KeyboardButton(
                    text=t("btn_mypacks", lang),
                    icon_custom_emoji_id=icons.get("btn_mypacks"),
                ),
            ],
            [
                KeyboardButton(
                    text=t("btn_help", lang),
                    icon_custom_emoji_id=icons.get("btn_help"),
                ),
                KeyboardButton(
                    text=t("btn_lang", lang),
                    icon_custom_emoji_id=icons.get("btn_lang"),
                ),
            ],
        ],
        resize_keyboard=True,
    )


def start_inline_keyboard(
    lang: str,
    start_config: dict[str, Any] | None = None,
    *,
    plain_fallback: bool = False,
) -> InlineKeyboardMarkup:
    icons = _resolve_button_icons(start_config, plain_fallback=plain_fallback)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("btn_newpack", lang),
                    callback_data="menu:newpack",
                    icon_custom_emoji_id=icons.get("btn_newpack"),
                    style=None if plain_fallback else "primary",
                ),
                InlineKeyboardButton(
                    text=t("btn_mypacks", lang),
                    callback_data="menu:mypacks",
                    icon_custom_emoji_id=icons.get("btn_mypacks"),
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t("btn_help", lang),
                    callback_data="menu:help",
                    icon_custom_emoji_id=icons.get("btn_help"),
                ),
                InlineKeyboardButton(
                    text=t("btn_lang", lang),
                    callback_data="menu:lang",
                    icon_custom_emoji_id=icons.get("btn_lang"),
                ),
            ],
        ]
    )


def collecting_keyboard(
    lang: str,
    start_config: dict[str, Any] | None = None,
) -> ReplyKeyboardMarkup:
    icons = _resolve_button_icons(start_config)
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(
                    text=t("btn_done", lang),
                    icon_custom_emoji_id=icons.get("btn_done"),
                    style="success",
                ),
                KeyboardButton(
                    text=t("btn_cancel", lang),
                    icon_custom_emoji_id=icons.get("btn_cancel"),
                    style="danger",
                ),
            ],
            [
                KeyboardButton(
                    text=t("btn_mypacks", lang),
                    icon_custom_emoji_id=icons.get("btn_mypacks"),
                ),
                KeyboardButton(
                    text=t("btn_help", lang),
                    icon_custom_emoji_id=icons.get("btn_help"),
                ),
            ],
        ],
        resize_keyboard=True,
    )


def emoji_prompt_keyboard(
    lang: str,
    *,
    show_trim_option: bool = False,
    show_keep_bg: bool = False,
    show_edge_bg: bool = False,
    show_ai_bg: bool = False,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=t("emoji_default_btn", lang),
                callback_data="emoji:default",
                icon_custom_emoji_id=pe_id("smile"),
                style="primary",
            )
        ]
    ]
    bg_row: list[InlineKeyboardButton] = []
    if show_edge_bg:
        bg_row.append(
            InlineKeyboardButton(
                text=t("btn_rmbg_edge", lang),
                callback_data="emoji:rmbg_edge",
                icon_custom_emoji_id=pe_id("sparkle"),
            )
        )
    if show_ai_bg:
        bg_row.append(
            InlineKeyboardButton(
                text=t("btn_rmbg_ai", lang),
                callback_data="emoji:rmbg_ai",
                icon_custom_emoji_id=pe_id("bolt"),
            )
        )
    if show_keep_bg:
        bg_row.append(
            InlineKeyboardButton(
                text=t("btn_keep_bg", lang),
                callback_data="emoji:keep_bg",
                icon_custom_emoji_id=pe_id("cancel"),
            )
        )
    if bg_row:
        rows.append(bg_row)

    if show_trim_option:
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("btn_trim", lang),
                    callback_data="emoji:trim_last",
                    icon_custom_emoji_id=pe_id("edit"),
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def button_texts_for(key: str) -> set[str]:
    """Return all localized labels for a reply-keyboard button key."""
    return {table[key] for table in STRINGS.values() if key in table}


def utf16_len(text: str) -> int:
    """Compute UTF-16 code unit length required by Telegram MessageEntity offsets."""
    return len(text.encode("utf-16-le")) // 2


def slice_utf16(text: str, offset: int, length: int) -> str:
    """Slice a string by Telegram UTF-16 code-unit offset and length."""
    raw = text.encode("utf-16-le")
    return raw[offset * 2 : (offset + length) * 2].decode("utf-16-le", errors="replace")


def extract_message_custom_emojis(message: Message) -> list[tuple[str, str]]:
    """Return list of (custom_emoji_id, fallback_emoji) embedded in a message."""
    pairs: list[tuple[str, str]] = []
    text = message.text or message.caption or ""
    entities = message.entities or message.caption_entities or []
    for ent in entities:
        if ent.type == "custom_emoji" and ent.custom_emoji_id:
            fb = slice_utf16(text, ent.offset, ent.length) or "😀"
            pairs.append((ent.custom_emoji_id, fb))
    if not pairs and message.sticker and message.sticker.custom_emoji_id:
        pairs.append((message.sticker.custom_emoji_id, message.sticker.emoji or "😀"))
    return pairs


_PACK_LINK_RE = re.compile(
    r"(?:https?://)?(?:t\.me|telegram\.me)/(?:addemoji|addstickers)/([A-Za-z0-9_]+)",
    re.IGNORECASE,
)


def extract_pack_short_name(text: str, *, allow_bare: bool = False) -> str | None:
    """Extract sticker/custom-emoji pack short_name from a t.me link or optional bare name."""
    match = _PACK_LINK_RE.search(text or "")
    if match:
        return match.group(1)
    if allow_bare:
        cleaned = (text or "").strip()
        if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", cleaned):
            return cleaned
    return None


# Match regional indicators, standard emoji ranges, dingbats, and ZWJ/VS16 clusters
_EMOJI_CLUSTER_RE = re.compile(
    r"(?:[\U0001F1E6-\U0001F1FF]{2}|"
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u231A-\u23FF\u2B50\u2B55\u2934-\u2935\u3030\u303D\u3297\u3299]"
    r"(?:[\uFE0F\u200D\U0001F3FB-\U0001F3FF\U0001F300-\U0001FAFF\u2600-\u27BF\u20E3])*)"
)


def extract_emojis(text: str, limit: int = 5) -> list[str]:
    """Extract up to `limit` emoji clusters from user input text."""
    stripped = text.strip()
    if not stripped:
        return []
    clusters = _EMOJI_CLUSTER_RE.findall(stripped)
    if not clusters:
        return []
    remainder = _EMOJI_CLUSTER_RE.sub("", stripped)
    for ch in remainder:
        if not (ch.isspace() or unicodedata.category(ch) in ("Cf", "Mn")):
            return []
    deduped: list[str] = []
    for c in clusters:
        if c not in deduped:
            deduped.append(c)
        if len(deduped) >= limit:
            break
    return deduped


def build_preview_message(
    header_text: str,
    custom_emojis: list[tuple[str, str]],
) -> tuple[str, list[MessageEntity]]:
    """Build text + UTF-16 MessageEntity list for custom emoji preview (including header icon)."""
    entities: list[MessageEntity] = []
    if header_text.startswith("👀"):
        eye_len = utf16_len("👀")
        entities.append(
            MessageEntity(
                type="custom_emoji",
                offset=0,
                length=eye_len,
                custom_emoji_id=pe_id("eyes"),
            )
        )

    text = header_text
    offset = utf16_len(text)

    for idx, (emoji_id, fallback) in enumerate(custom_emojis[:30]):
        fb = fallback or "😀"
        if idx > 0:
            text += " "
            offset += 1
        fb_len = utf16_len(fb)
        text += fb
        entities.append(
            MessageEntity(
                type="custom_emoji",
                offset=offset,
                length=fb_len,
                custom_emoji_id=emoji_id,
            )
        )
        offset += fb_len

    return text, entities


def get_user_session_dir(temp_root: Path, user_id: int) -> Path:
    d = temp_root / f"user_{user_id}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def cleanup_user_session_dir(temp_root: Path, user_id: int) -> None:
    d = temp_root / f"user_{user_id}"
    if d.exists():
        shutil.rmtree(d, ignore_errors=True)


async def clear_session(state: FSMContext, temp_root: Path, user_id: int) -> None:
    await state.clear()
    cleanup_user_session_dir(temp_root, user_id)


async def safe_edit_text(msg: Message, text: str, **kwargs) -> None:
    """Edit status message ignoring benign Telegram edit errors."""
    try:
        await msg.edit_text(text, **kwargs)
    except TelegramAPIError as exc:
        if "message is not modified" not in str(exc).lower():
            logging.getLogger(__name__).debug("Message edit skipped: %s", exc)
