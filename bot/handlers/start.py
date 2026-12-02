"""Handlers for /start, /help, /lang, and /cancel commands."""

from __future__ import annotations

import html
import logging
from typing import Any

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.config import Settings
from bot.db import Database
from bot.handlers.common import (
    button_texts_for,
    clear_session,
    main_menu_keyboard,
    start_inline_keyboard,
)
from bot.i18n import SUPPORTED_LANGS, t
from bot.premium_emojis import pe, pe_id, strip_tg_emoji_tags

logger = logging.getLogger(__name__)


def _lang_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="ភាសាខ្មែរ (Khmer)",
                    callback_data="lang:km",
                    icon_custom_emoji_id=pe_id("lang"),
                    style="primary",
                ),
                InlineKeyboardButton(
                    text="English",
                    callback_data="lang:en",
                    icon_custom_emoji_id=pe_id("sparkle"),
                ),
            ]
        ]
    )


def render_welcome_html(
    lang: str,
    safe_name: str,
    start_config: dict[str, Any] | None,
) -> str:
    """Build /start HTML message from custom start_config or Premium-emoji default welcome."""
    if start_config and start_config.get("disabled"):
        return strip_tg_emoji_tags(t("welcome", lang, name=safe_name))

    if start_config:
        custom_html = str(start_config.get("custom_html") or "").strip()
        if custom_html:
            return custom_html.replace("{name}", safe_name)

        emojis = start_config.get("welcome_emojis") or []
        if emojis:
            strip = " ".join(
                f'<tg-emoji emoji-id="{html.escape(str(eid))}">{html.escape(str(fb or "✨"))}</tg-emoji>'
                for eid, fb in emojis[:12]
                if eid
            )
            if strip:
                return f"{strip}\n\n{t('welcome', lang, name=safe_name)}"

    return t("welcome", lang, name=safe_name)


async def send_start_welcome(
    message: Message,
    bot: Bot,
    db: Database,
    lang: str,
    safe_name: str,
) -> None:
    """Send /start welcome with Premium emojis + inline/reply keyboards and safe fallbacks."""
    del bot  # retained for call-site compatibility
    start_config = await db.get_json_setting("start_config")
    text = render_welcome_html(lang, safe_name, start_config)
    reply_kb = main_menu_keyboard(lang, start_config=start_config)
    inline_kb = start_inline_keyboard(lang, start_config=start_config)

    if start_config and start_config.get("disabled"):
        await message.answer(text, reply_markup=reply_kb)
        return

    try:
        # 1) Send rich welcome with Premium <tg-emoji> + colored Premium inline buttons
        await message.answer(text, reply_markup=inline_kb)
    except TelegramBadRequest as exc:
        logger.warning("Premium inline /start rejected (%s); trying text-only Premium", exc)
        try:
            await message.answer(
                text,
                reply_markup=start_inline_keyboard(lang, plain_fallback=True),
            )
        except TelegramBadRequest as exc2:
            logger.warning("Premium <tg-emoji> rejected (%s); falling back to plain welcome", exc2)
            await message.answer(
                strip_tg_emoji_tags(t("welcome", lang, name=safe_name)),
                reply_markup=main_menu_keyboard(lang, plain_fallback=True),
            )
            return

    # 2) Also refresh bottom ReplyKeyboard with Premium custom emoji icons
    prompt = f"{pe('top')} បញ្ជាប្រើរហ័ស៖" if lang == "km" else f"{pe('top')} Quick menu:"
    try:
        await message.answer(prompt, reply_markup=reply_kb)
    except TelegramBadRequest as exc:
        logger.warning("Premium reply keyboard rejected (%s); falling back to plain keyboard", exc)
        plain_prompt = "បញ្ជាប្រើរហ័ស៖" if lang == "km" else "Quick menu:"
        await message.answer(plain_prompt, reply_markup=main_menu_keyboard(lang, plain_fallback=True))


def create_router() -> Router:
    """Build a fresh router for /start, /help, /lang, and /cancel handlers."""
    router = Router(name="start")

    @router.message(CommandStart())
    async def cmd_start(message: Message, bot: Bot, db: Database) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(
            user_id=user.id,
            username=user.username,
            first_name=user.first_name,
        )
        safe_name = html.escape(user.first_name or user.username or "មិត្ត")
        await send_start_welcome(message, bot, db, lang, safe_name)

    @router.message(Command("help"))
    @router.message(F.text.in_(button_texts_for("btn_help")))
    async def cmd_help(message: Message, db: Database) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        start_config = await db.get_json_setting("start_config")
        await message.answer(
            t("help_text", lang),
            reply_markup=main_menu_keyboard(lang, start_config=start_config),
        )

    @router.callback_query(F.data == "menu:help")
    async def cb_menu_help(callback: CallbackQuery, db: Database) -> None:
        user = callback.from_user
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        await callback.answer()
        if isinstance(callback.message, Message):
            start_config = await db.get_json_setting("start_config")
            await callback.message.answer(
                t("help_text", lang),
                reply_markup=main_menu_keyboard(lang, start_config=start_config),
            )

    @router.message(Command("lang"))
    @router.message(F.text.in_(button_texts_for("btn_lang")))
    async def cmd_lang(message: Message, db: Database) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        await message.answer(t("lang_prompt", lang), reply_markup=_lang_keyboard())

    @router.callback_query(F.data == "menu:lang")
    async def cb_menu_lang(callback: CallbackQuery, db: Database) -> None:
        user = callback.from_user
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.answer(t("lang_prompt", lang), reply_markup=_lang_keyboard())

    @router.callback_query(F.data.startswith("lang:"))
    async def cb_set_lang(callback: CallbackQuery, db: Database) -> None:
        user = callback.from_user
        chosen = (callback.data or "").split(":", 1)[1]
        if chosen not in SUPPORTED_LANGS:
            chosen = "km"
        await db.set_user_lang(user.id, chosen)
        await callback.answer()
        if isinstance(callback.message, Message):
            start_config = await db.get_json_setting("start_config")
            await callback.message.answer(
                t("lang_updated", chosen),
                reply_markup=main_menu_keyboard(chosen, start_config=start_config),
            )

    @router.message(Command("cancel"))
    @router.message(F.text.in_(button_texts_for("btn_cancel")))
    async def cmd_cancel(
        message: Message,
        state: FSMContext,
        db: Database,
        settings: Settings,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        current = await state.get_state()
        await clear_session(state, settings.temp_dir, user.id)
        start_config = await db.get_json_setting("start_config")
        if current is None:
            await message.answer(
                t("nothing_to_cancel", lang),
                reply_markup=main_menu_keyboard(lang, start_config=start_config),
            )
        else:
            await message.answer(
                t("cancelled", lang),
                reply_markup=main_menu_keyboard(lang, start_config=start_config),
            )

    return router
