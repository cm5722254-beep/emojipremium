"""Admin commands, custom emoji inspector (/emojiid, /setstart), fallbacks, and error boundary."""

from __future__ import annotations

import html
import logging
from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    ErrorEvent,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from bot.config import Settings
from bot.db import Database
from bot.handlers.common import (
    PackStates,
    button_texts_for,
    extract_message_custom_emojis,
    extract_pack_short_name,
)
from bot.handlers.start import send_start_welcome
from bot.i18n import DEFAULT_LANG, t
from bot.premium_emojis import pe_id

logger = logging.getLogger(__name__)

_MENU_BUTTON_KEYS = ("btn_newpack", "btn_mypacks", "btn_help", "btn_lang")
_MENU_BUTTON_TEXTS = (
    button_texts_for("btn_newpack")
    | button_texts_for("btn_mypacks")
    | button_texts_for("btn_help")
    | button_texts_for("btn_lang")
    | button_texts_for("btn_done")
    | button_texts_for("btn_cancel")
)


def _build_button_icons_map(pairs: list[tuple[str, str]]) -> dict[str, str]:
    """Map up to 4 custom emoji IDs onto the main menu keyboard buttons."""
    icons: dict[str, str] = {}
    for key, (emoji_id, _) in zip(_MENU_BUTTON_KEYS, pairs):
        if emoji_id:
            icons[key] = emoji_id
    return icons


def _setstart_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("btn_setstart_custom", lang),
                    callback_data="setstart:custom_msg",
                    icon_custom_emoji_id=pe_id("edit"),
                    style="primary",
                )
            ],
            [
                InlineKeyboardButton(
                    text=t("btn_setstart_forum", lang),
                    callback_data="setstart:use_forum",
                    icon_custom_emoji_id=pe_id("bolt"),
                )
            ],
            [
                InlineKeyboardButton(
                    text=t("btn_setstart_reset", lang),
                    callback_data="setstart:reset",
                    icon_custom_emoji_id=pe_id("cancel"),
                    style="danger",
                )
            ],
        ]
    )


def _format_inspected_emojis(
    header: str,
    pairs: list[tuple[str, str]],
) -> str:
    lines = [header]
    for idx, (eid, fb) in enumerate(pairs[:20], start=1):
        safe_fb = html.escape(fb or "😀")
        safe_id = html.escape(eid)
        lines.append(
            f'{idx}. <tg-emoji emoji-id="{safe_id}">{safe_fb}</tg-emoji> → <code>{safe_id}</code>'
        )
    return "\n".join(lines)


async def _reply_with_inspected_emojis(
    message: Message,
    db: Database,
    settings: Settings,
    lang: str,
    header: str,
    pairs: list[tuple[str, str]],
) -> None:
    user = message.from_user
    is_admin = bool(user and user.id in settings.admin_ids)

    markup: InlineKeyboardMarkup | None = None
    if is_admin and pairs:
        await db.set_json_setting(
            f"last_inspected_{user.id}",
            {"emojis": [[eid, fb] for eid, fb in pairs[:20]]},
        )
        markup = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=t("btn_apply_to_start", lang),
                        callback_data="setstart:use_last",
                        icon_custom_emoji_id=pe_id("sparkle"),
                        style="success",
                    )
                ]
            ]
        )

    body = _format_inspected_emojis(header, pairs)
    try:
        await message.answer(body, reply_markup=markup)
    except TelegramBadRequest:
        # Fallback if Telegram rejects rendering a third-party custom_emoji tag for non-premium
        plain_lines = [header]
        for idx, (eid, fb) in enumerate(pairs[:20], start=1):
            plain_lines.append(f"{idx}. {html.escape(fb or '😀')} → <code>{html.escape(eid)}</code>")
        await message.answer("\n".join(plain_lines), reply_markup=markup)


async def _inspect_pack_by_short_name(
    message: Message,
    bot: Bot,
    db: Database,
    settings: Settings,
    lang: str,
    short_name: str,
) -> None:
    try:
        sticker_set = await bot.get_sticker_set(name=short_name)
    except TelegramBadRequest:
        await message.answer(
            t("emojiid_pack_not_found", lang, short_name=html.escape(short_name))
        )
        return

    pairs = [
        (st.custom_emoji_id, st.emoji or "😀")
        for st in sticker_set.stickers
        if st.custom_emoji_id
    ]
    if not pairs:
        await message.answer(
            t("emojiid_pack_not_found", lang, short_name=html.escape(short_name))
        )
        return

    header = t(
        "emojiid_pack_header",
        lang,
        title=html.escape(sticker_set.title),
        short_name=html.escape(sticker_set.name),
        total=len(pairs),
    )
    await _reply_with_inspected_emojis(message, db, settings, lang, header, pairs)


def create_router() -> Router:
    """Build a fresh router for admin commands, custom emoji inspector, and error boundary."""
    router = Router(name="admin")

    @router.message(Command("stats"))
    async def cmd_stats(
        message: Message,
        db: Database,
        settings: Settings,
    ) -> None:
        user = message.from_user
        if user is None:
            return
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        if user.id not in settings.admin_ids:
            await message.answer(t("admin_only", lang))
            return

        stats = await db.get_stats()
        await message.answer(
            t(
                "admin_stats",
                lang,
                users=stats["users"],
                packs=stats["packs"],
                items=stats["items"],
                conversions=stats["conversions"],
            )
        )

    @router.message(Command("emojiid"))
    async def cmd_emojiid(
        message: Message,
        command: CommandObject,
        bot: Bot,
        db: Database,
        settings: Settings,
    ) -> None:
        user = message.from_user
        if user is None:
            return
        lang = await db.upsert_user(user.id, user.username, user.first_name)

        arg = (command.args or "").strip()
        if arg:
            short_name = extract_pack_short_name(arg, allow_bare=True)
            if short_name:
                await _inspect_pack_by_short_name(message, bot, db, settings, lang, short_name)
                return

        # Check emojis placed directly in the /emojiid command line or replied message
        pairs = extract_message_custom_emojis(message)
        if not pairs and message.reply_to_message:
            pairs = extract_message_custom_emojis(message.reply_to_message)
            if not pairs and message.reply_to_message.text:
                rep_pack = extract_pack_short_name(message.reply_to_message.text, allow_bare=False)
                if rep_pack:
                    await _inspect_pack_by_short_name(message, bot, db, settings, lang, rep_pack)
                    return

        if pairs:
            await _reply_with_inspected_emojis(
                message,
                db,
                settings,
                lang,
                t("emojiid_found_header", lang, count=len(pairs)),
                pairs,
            )
            return

        await message.answer(t("emojiid_usage", lang))

    @router.message(Command("setstart"))
    async def cmd_setstart(
        message: Message,
        command: CommandObject,
        state: FSMContext,
        db: Database,
        settings: Settings,
    ) -> None:
        user = message.from_user
        if user is None:
            return
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        if user.id not in settings.admin_ids:
            await message.answer(t("admin_only", lang))
            return

        arg = (command.args or "").strip().lower()
        if arg == "reset":
            await state.clear()
            await db.set_json_setting("start_config", {"disabled": True})
            await message.answer(t("setstart_reset_done", lang))
            return

        current = await db.get_json_setting("start_config")
        is_active = bool(current and not current.get("disabled"))
        status_label = (
            t("setstart_status_custom", lang)
            if is_active
            else t("setstart_status_default", lang)
        )
        await message.answer(
            t("setstart_menu", lang, status=status_label),
            reply_markup=_setstart_menu_keyboard(lang),
        )

    @router.callback_query(F.data.startswith("setstart:"))
    async def cb_setstart_action(
        callback: CallbackQuery,
        state: FSMContext,
        bot: Bot,
        db: Database,
        settings: Settings,
    ) -> None:
        user = callback.from_user
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        if user.id not in settings.admin_ids:
            await callback.answer(t("admin_only", lang), show_alert=True)
            return

        await callback.answer()
        action = (callback.data or "").split(":", 1)[1]
        if not isinstance(callback.message, Message):
            return

        if action == "custom_msg":
            await state.set_state(PackStates.waiting_start_content)
            await callback.message.answer(t("setstart_ask_content", lang))
            return

        if action == "reset":
            await state.clear()
            await db.set_json_setting("start_config", {"disabled": True})
            await callback.message.answer(t("setstart_reset_done", lang))
            return

        if action == "use_forum":
            stickers = await bot.get_forum_topic_icon_stickers()
            pairs = [
                (st.custom_emoji_id, st.emoji or "✨")
                for st in stickers
                if st.custom_emoji_id
            ][:8]
            if not pairs:
                await callback.message.answer(t("setstart_no_last", lang))
                return
            cfg: dict[str, Any] = {
                "welcome_emojis": [[eid, fb] for eid, fb in pairs],
                "button_icons": _build_button_icons_map(pairs),
            }
            await db.set_json_setting("start_config", cfg)
            await callback.message.answer(t("setstart_saved", lang))
            safe_name = html.escape(user.first_name or user.username or "មិត្ត")
            await send_start_welcome(callback.message, bot, db, lang, safe_name)
            return

        if action == "use_last":
            stored = await db.get_json_setting(f"last_inspected_{user.id}")
            raw_list = (stored or {}).get("emojis") or []
            pairs = [(str(item[0]), str(item[1])) for item in raw_list if len(item) >= 2]
            if not pairs:
                await callback.message.answer(t("setstart_no_last", lang))
                return
            cfg = {
                "welcome_emojis": [[eid, fb] for eid, fb in pairs[:12]],
                "button_icons": _build_button_icons_map(pairs),
            }
            await db.set_json_setting("start_config", cfg)
            await callback.message.answer(t("setstart_saved", lang))
            safe_name = html.escape(user.first_name or user.username or "មិត្ត")
            await send_start_welcome(callback.message, bot, db, lang, safe_name)

    @router.message(
        PackStates.waiting_start_content,
        F.text,
        ~F.text.startswith("/"),
        ~F.text.in_(_MENU_BUTTON_TEXTS),
    )
    async def receive_custom_start_content(
        message: Message,
        state: FSMContext,
        bot: Bot,
        db: Database,
        settings: Settings,
    ) -> None:
        user = message.from_user
        if user is None or user.id not in settings.admin_ids:
            await state.clear()
            return
        lang = await db.upsert_user(user.id, user.username, user.first_name)

        pairs = extract_message_custom_emojis(message)
        custom_html = message.html_text
        cfg: dict[str, Any] = {
            "custom_html": custom_html,
            "welcome_emojis": [[eid, fb] for eid, fb in pairs[:12]],
            "button_icons": _build_button_icons_map(pairs),
        }
        await db.set_json_setting("start_config", cfg)
        await state.clear()
        await message.answer(t("setstart_saved", lang))
        safe_name = html.escape(user.first_name or user.username or "មិត្ត")
        await send_start_welcome(message, bot, db, lang, safe_name)

    @router.message()
    async def fallback_any_message(
        message: Message,
        bot: Bot,
        db: Database,
        settings: Settings,
    ) -> None:
        """Inspect idle custom emojis / pack links cleanly, or guide unknown messages."""
        user = message.from_user
        if user is None:
            return
        lang = await db.upsert_user(user.id, user.username, user.first_name)

        pairs = extract_message_custom_emojis(message)
        if pairs:
            await _reply_with_inspected_emojis(
                message,
                db,
                settings,
                lang,
                t("emojiid_found_header", lang, count=len(pairs)),
                pairs,
            )
            return

        if message.text:
            short_name = extract_pack_short_name(message.text, allow_bare=False)
            if short_name:
                await _inspect_pack_by_short_name(message, bot, db, settings, lang, short_name)
                return

        await message.answer(t("not_collecting", lang))

    @router.errors()
    async def global_error_handler(event: ErrorEvent, db: Database) -> bool:
        """Global aiogram error boundary: log full traceback internally, show clean message to user."""
        logger.exception(
            "Unhandled exception while processing update: %s",
            event.exception,
            exc_info=event.exception,
        )
        msg = event.update.message or (
            event.update.callback_query.message
            if event.update.callback_query
            else None
        )
        user = None
        if event.update.message:
            user = event.update.message.from_user
        elif event.update.callback_query:
            user = event.update.callback_query.from_user

        lang = DEFAULT_LANG
        if user is not None:
            try:
                lang = await db.get_user_lang(user.id)
            except Exception:
                pass

        if isinstance(msg, Message):
            try:
                await msg.answer(t("unexpected_error", lang))
            except Exception:
                pass
        return True

    return router
