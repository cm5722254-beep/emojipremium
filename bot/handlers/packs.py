"""Handlers for /newpack, /done, /addto, /mypacks, /export, and /delete."""

from __future__ import annotations

import html
import logging
import shutil
from pathlib import Path

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LinkPreviewOptions,
    Message,
)

from bot.config import Settings
from bot.db import Database, PackRecord
from bot.handlers.common import (
    PackStates,
    UserLockRegistry,
    build_preview_message,
    button_texts_for,
    clear_session,
    collecting_keyboard,
    get_user_session_dir,
    main_menu_keyboard,
    safe_edit_text,
)
from bot.handlers.media import AlbumCollector
from bot.i18n import t
from bot.premium_emojis import pe, pe_id
from bot.services.converter import MAX_WEBM_BYTES, MediaConverter, to_emoji_webm
from bot.services.exporter import create_pack_zip, export_telegram_pack_zip
from bot.services.telegram_packs import (
    MAX_PACK_TITLE_LEN,
    MAX_STICKERS_PER_PACK,
    PackServiceError,
    StickerUploadSpec,
    TelegramPackService,
)

logger = logging.getLogger(__name__)

_MENU_BUTTON_TEXTS = (
    button_texts_for("btn_newpack")
    | button_texts_for("btn_mypacks")
    | button_texts_for("btn_help")
    | button_texts_for("btn_lang")
    | button_texts_for("btn_done")
    | button_texts_for("btn_cancel")
)


def _pack_action_keyboard(pack: PackRecord, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("btn_open_pack", lang),
                    url=f"https://t.me/addemoji/{pack.short_name}",
                    icon_custom_emoji_id=pe_id("play"),
                    style="primary",
                ),
                InlineKeyboardButton(
                    text=t("btn_add_pack", lang),
                    callback_data=f"pack:add:{pack.short_name}",
                    icon_custom_emoji_id=pe_id("plus"),
                    style="success",
                ),
            ],
            [
                InlineKeyboardButton(
                    text=t("btn_export_pack", lang),
                    callback_data=f"pack:export:{pack.short_name}",
                    icon_custom_emoji_id=pe_id("download"),
                ),
                InlineKeyboardButton(
                    text=t("btn_delete_pack", lang),
                    callback_data=f"pack:del_ask:{pack.short_name}",
                    icon_custom_emoji_id=pe_id("cancel"),
                    style="danger",
                ),
            ],
        ]
    )


def _delete_confirm_keyboard(short_name: str, lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("btn_confirm_delete", lang),
                    callback_data=f"pack:del_yes:{short_name}",
                    icon_custom_emoji_id=pe_id("cancel"),
                    style="danger",
                ),
                InlineKeyboardButton(
                    text=t("btn_cancel_delete", lang),
                    callback_data="pack:del_no",
                    icon_custom_emoji_id=pe_id("tick"),
                ),
            ]
        ]
    )


async def _begin_newpack(
    target_message: Message,
    user_id: int,
    state: FSMContext,
    db: Database,
    settings: Settings,
    lang: str,
) -> None:
    existing_count = await db.count_user_packs(user_id)
    if existing_count >= settings.max_packs_per_user:
        start_config = await db.get_json_setting("start_config")
        await target_message.answer(
            t("pack_limit_reached", lang, limit=settings.max_packs_per_user),
            reply_markup=main_menu_keyboard(lang, start_config=start_config),
        )
        return

    await clear_session(state, settings.temp_dir, user_id)
    await state.set_state(PackStates.waiting_title)
    await target_message.answer(t("ask_pack_title", lang))


async def _send_mypacks(
    target_message: Message,
    user_id: int,
    bot: Bot,
    db: Database,
    lang: str,
) -> None:
    packs = await db.list_user_packs(user_id)
    if not packs:
        start_config = await db.get_json_setting("start_config")
        await target_message.answer(
            t("mypacks_empty", lang),
            reply_markup=main_menu_keyboard(lang, start_config=start_config),
        )
        return

    await target_message.answer(t("mypacks_header", lang, count=len(packs)))
    for p in packs:
        try:
            live_set = await bot.get_sticker_set(name=p.short_name)
            live_count = len(live_set.stickers)
            if live_count != p.sticker_count:
                await db.update_pack_count(p.id, live_count)
                p.sticker_count = live_count
        except Exception:
            pass

        await target_message.answer(
            f"{pe('sparkle')} <b>{html.escape(p.title)}</b>\n"
            f"<code>{html.escape(p.short_name)}</code> • {p.sticker_count}/200 Emoji\n"
            f"{pe('play')} https://t.me/addemoji/{p.short_name}",
            reply_markup=_pack_action_keyboard(p, lang),
            link_preview_options=LinkPreviewOptions(is_disabled=True),
        )


async def _start_addto_session(
    target_message: Message,
    user_id: int,
    short_name: str,
    state: FSMContext,
    bot: Bot,
    db: Database,
    settings: Settings,
    lang: str,
) -> None:
    pack = await db.get_pack_by_short_name(short_name, user_id=user_id)
    if pack is None:
        await target_message.answer(t("pack_not_found", lang, short_name=html.escape(short_name)))
        return

    live_count = pack.sticker_count
    live_title = pack.title
    try:
        live_set = await bot.get_sticker_set(name=pack.short_name)
        live_count = len(live_set.stickers)
        live_title = live_set.title or pack.title
        if live_count != pack.sticker_count:
            await db.update_pack_count(pack.id, live_count)
    except TelegramBadRequest as exc:
        if "STICKERSET_INVALID" in str(exc).upper():
            await db.delete_pack(pack.short_name, user_id=user_id)
            await target_message.answer(
                t("pack_not_found", lang, short_name=html.escape(short_name))
            )
            return

    if live_count >= MAX_STICKERS_PER_PACK:
        await target_message.answer(t("tg_err_too_many", lang))
        return

    await clear_session(state, settings.temp_dir, user_id)
    get_user_session_dir(settings.temp_dir, user_id)
    await state.set_state(PackStates.collecting)
    await state.update_data(
        mode="addto",
        title=live_title,
        short_name=pack.short_name,
        items=[],
        pending_item=None,
        split_grid=None,
    )
    start_config = await db.get_json_setting("start_config")
    await target_message.answer(
        t(
            "addto_started",
            lang,
            title=html.escape(live_title),
            short_name=html.escape(pack.short_name),
            count=live_count,
        ),
        reply_markup=collecting_keyboard(lang, start_config=start_config),
    )


async def _run_export(
    target_message: Message,
    user_id: int,
    short_name: str,
    bot: Bot,
    db: Database,
    settings: Settings,
    lang: str,
) -> None:
    pack = await db.get_pack_by_short_name(short_name, user_id=user_id)
    if pack is None:
        await target_message.answer(t("pack_not_found", lang, short_name=html.escape(short_name)))
        return

    status_msg = await target_message.answer(t("exporting_pack", lang))
    export_dir = settings.temp_dir / f"export_{user_id}_{short_name}"
    try:
        zip_path = await export_telegram_pack_zip(bot, short_name, export_dir)
        await db.record_event(user_id, "export")
        await target_message.answer_document(
            FSInputFile(zip_path),
            caption=t("export_done", lang, title=html.escape(pack.title), short_name=short_name),
        )
        await safe_edit_text(
            status_msg,
            t("export_done", lang, title=html.escape(pack.title), short_name=short_name),
        )
    except Exception as exc:
        logger.exception("Export failed for pack %s", short_name)
        await safe_edit_text(status_msg, t("tg_err_generic", lang, raw=html.escape(str(exc))))
    finally:
        shutil.rmtree(export_dir, ignore_errors=True)


def create_router() -> Router:
    """Build a fresh router for pack management commands and callbacks."""
    router = Router(name="packs")

    @router.message(Command("newpack"))
    @router.message(F.text.in_(button_texts_for("btn_newpack")))
    async def cmd_newpack(
        message: Message,
        state: FSMContext,
        db: Database,
        settings: Settings,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        await _begin_newpack(message, user.id, state, db, settings, lang)

    @router.callback_query(F.data == "menu:newpack")
    async def cb_menu_newpack(
        callback: CallbackQuery,
        state: FSMContext,
        db: Database,
        settings: Settings,
    ) -> None:
        user = callback.from_user
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        await callback.answer()
        if isinstance(callback.message, Message):
            await _begin_newpack(callback.message, user.id, state, db, settings, lang)

    @router.message(
        PackStates.waiting_title,
        F.text,
        ~F.text.startswith("/"),
        ~F.text.in_(_MENU_BUTTON_TEXTS),
    )
    async def receive_pack_title(
        message: Message,
        state: FSMContext,
        db: Database,
        settings: Settings,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        title = (message.text or "").strip()

        if not (1 <= len(title) <= MAX_PACK_TITLE_LEN):
            await message.answer(t("invalid_pack_title", lang))
            return

        get_user_session_dir(settings.temp_dir, user.id)
        await state.set_state(PackStates.collecting)
        await state.update_data(
            mode="create",
            title=title,
            short_name=None,
            items=[],
            pending_item=None,
            split_grid=None,
        )
        start_config = await db.get_json_setting("start_config")
        await message.answer(
            t("collecting_started", lang, title=html.escape(title)),
            reply_markup=collecting_keyboard(lang, start_config=start_config),
        )

    @router.message(Command("addto"))
    async def cmd_addto(
        message: Message,
        command: CommandObject,
        state: FSMContext,
        bot: Bot,
        db: Database,
        settings: Settings,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        short_name = (command.args or "").strip()
        if not short_name:
            await message.answer(t("addto_usage", lang))
            return

        await _start_addto_session(message, user.id, short_name, state, bot, db, settings, lang)

    @router.message(Command("done"))
    @router.message(F.text.in_(button_texts_for("btn_done")))
    async def cmd_done(
        message: Message,
        state: FSMContext,
        bot: Bot,
        db: Database,
        settings: Settings,
        bot_username: str,
        user_locks: UserLockRegistry,
        album_collector: AlbumCollector | None = None,
        converter: MediaConverter | None = None,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        start_config = await db.get_json_setting("start_config")

        if album_collector is not None:
            await album_collector.flush_user(user.id)

        async with user_locks.get(user.id):
            cur_state = await state.get_state()
            if cur_state not in (PackStates.collecting.state, PackStates.waiting_emoji.state):
                await message.answer(
                    t("not_collecting", lang),
                    reply_markup=main_menu_keyboard(lang, start_config=start_config),
                )
                return

            data = await state.get_data()
            items_raw: list[dict] = list(data.get("items") or [])
            pending = data.get("pending_item")
            if pending:
                raw_src = pending.get("raw_source_path")
                if raw_src:
                    Path(raw_src).unlink(missing_ok=True)
                pending_item = dict(pending)
                pending_item.setdefault("emoji", "😀")
                items_raw.append(pending_item)

            if not items_raw:
                await message.answer(t("no_items_collected", lang))
                return

            specs: list[StickerUploadSpec] = []
            for entry in items_raw[:MAX_STICKERS_PER_PACK]:
                path = Path(entry["file_path"])
                if path.is_file():
                    # Safety guard: ensure any queued video WEBM complies with Telegram's 64 KiB custom_emoji cap
                    if entry["sticker_format"] == "video" and path.stat().st_size > MAX_WEBM_BYTES:
                        reenc_path = path.with_name(f"reenc_{path.name}")
                        try:
                            await to_emoji_webm(
                                path,
                                reenc_path,
                                bg_mode="off",
                                ffmpeg_bin=converter.ffmpeg_bin if converter else None,
                                ffprobe_bin=converter.ffprobe_bin if converter else None,
                                timeout_sec=converter.timeout_sec if converter else 60,
                                semaphore=converter.semaphore if converter else None,
                            )
                            shutil.move(str(reenc_path), str(path))
                        except Exception as exc:
                            logger.warning("Pre-upload WEBM shrink failed for %s: %s", path.name, exc)
                            reenc_path.unlink(missing_ok=True)
                    specs.append(
                        StickerUploadSpec(
                            file_path=path,
                            sticker_format=entry["sticker_format"],
                            emoji=entry.get("emoji") or "😀",
                        )
                    )

            if not specs:
                await message.answer(t("no_items_collected", lang))
                return

            mode = data.get("mode", "create")
            title = str(data.get("title") or "Custom Emoji Pack")
            existing_short_name = data.get("short_name")

            status_msg = await message.answer(
                t("creating_pack", lang, done=0, total=len(specs))
            )

            async def on_progress(done: int, total: int) -> None:
                await safe_edit_text(
                    status_msg,
                    t("creating_pack", lang, done=done, total=total),
                )

            pack_service = TelegramPackService(bot, db, bot_username)
            session_dir = get_user_session_dir(settings.temp_dir, user.id)

            try:
                if mode == "addto" and existing_short_name:
                    summary = await pack_service.add_batch_to_pack(
                        user_id=user.id,
                        short_name=existing_short_name,
                        items=specs,
                        lang=lang,
                        progress_cb=on_progress,
                    )
                    await db.record_event(user.id, "pack_add")
                    open_kb = InlineKeyboardMarkup(
                        inline_keyboard=[
                            [
                                InlineKeyboardButton(
                                    text=f"{t('btn_open_pack', lang)} ({summary.pack.sticker_count}/200)",
                                    url=summary.share_url,
                                    icon_custom_emoji_id=pe_id("play"),
                                    style="primary",
                                )
                            ]
                        ]
                    )
                    await safe_edit_text(
                        status_msg,
                        t(
                            "pack_updated_success",
                            lang,
                            title=html.escape(summary.title),
                            short_name=summary.short_name,
                            added=len(summary.uploaded_items),
                            total=summary.pack.sticker_count,
                        ),
                        reply_markup=open_kb,
                        link_preview_options=LinkPreviewOptions(is_disabled=True),
                    )
                else:
                    summary = await pack_service.create_pack_batch(
                        user_id=user.id,
                        title=title,
                        items=specs,
                        lang=lang,
                        progress_cb=on_progress,
                    )
                    await db.record_event(user.id, "pack_create")
                    await safe_edit_text(
                        status_msg,
                        t(
                            "pack_created_success",
                            lang,
                            title=html.escape(summary.title),
                            short_name=summary.short_name,
                            count=len(summary.uploaded_items),
                        ),
                    )

                if summary.failed_items:
                    await message.answer(
                        t(
                            "pack_partial_warning",
                            lang,
                            failed=len(summary.failed_items),
                            reason=summary.failed_items[0][1],
                        )
                    )

                zip_specs = summary.uploaded_specs or specs
                session_dir.mkdir(parents=True, exist_ok=True)
                zip_path = create_pack_zip(
                    session_dir / f"{summary.short_name}.zip",
                    short_name=summary.short_name,
                    title=summary.title,
                    specs=zip_specs,
                )
                await message.answer_document(
                    FSInputFile(zip_path),
                    caption=f"{pe('bag')} {summary.short_name}.zip",
                    reply_markup=main_menu_keyboard(lang, start_config=start_config),
                )

                preview_emojis = summary.all_custom_emoji_ids or summary.custom_emoji_ids
                if preview_emojis:
                    preview_text, entities = build_preview_message(
                        t("preview_header", lang),
                        preview_emojis,
                    )
                    try:
                        await message.answer(
                            preview_text,
                            entities=entities,
                            parse_mode=None,
                        )
                    except TelegramBadRequest as exc:
                        logger.info("Skipping custom emoji entity preview: %s", exc)
            except PackServiceError as exc:
                try:
                    await status_msg.delete()
                except TelegramAPIError:
                    pass
                await message.answer(
                    exc.user_message,
                    reply_markup=main_menu_keyboard(lang, start_config=start_config),
                )
            finally:
                await clear_session(state, settings.temp_dir, user.id)

    @router.message(Command("mypacks"))
    @router.message(F.text.in_(button_texts_for("btn_mypacks")))
    async def cmd_mypacks(message: Message, bot: Bot, db: Database) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        await _send_mypacks(message, user.id, bot, db, lang)

    @router.callback_query(F.data == "menu:mypacks")
    async def cb_menu_mypacks(callback: CallbackQuery, bot: Bot, db: Database) -> None:
        user = callback.from_user
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        await callback.answer()
        if isinstance(callback.message, Message):
            await _send_mypacks(callback.message, user.id, bot, db, lang)

    @router.message(Command("export"))
    async def cmd_export(
        message: Message,
        command: CommandObject,
        bot: Bot,
        db: Database,
        settings: Settings,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        short_name = (command.args or "").strip()
        if not short_name:
            await message.answer(t("export_usage", lang))
            return

        await _run_export(message, user.id, short_name, bot, db, settings, lang)

    @router.message(Command("delete"))
    async def cmd_delete(
        message: Message,
        command: CommandObject,
        db: Database,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        short_name = (command.args or "").strip()
        if not short_name:
            await message.answer(t("delete_usage", lang))
            return

        pack = await db.get_pack_by_short_name(short_name, user_id=user.id)
        if pack is None:
            await message.answer(t("pack_not_found", lang, short_name=html.escape(short_name)))
            return

        await message.answer(
            t("delete_confirm", lang, title=html.escape(pack.title), short_name=html.escape(pack.short_name)),
            reply_markup=_delete_confirm_keyboard(pack.short_name, lang),
        )

    @router.callback_query(F.data.startswith("pack:"))
    async def cb_pack_action(
        callback: CallbackQuery,
        state: FSMContext,
        bot: Bot,
        db: Database,
        settings: Settings,
        bot_username: str,
    ) -> None:
        user = callback.from_user
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        parts = (callback.data or "").split(":", 2)
        action = parts[1] if len(parts) > 1 else ""
        short_name = parts[2] if len(parts) > 2 else ""

        await callback.answer()
        if not isinstance(callback.message, Message):
            return

        if action == "add" and short_name:
            await _start_addto_session(callback.message, user.id, short_name, state, bot, db, settings, lang)
        elif action == "export" and short_name:
            await _run_export(callback.message, user.id, short_name, bot, db, settings, lang)
        elif action == "del_ask" and short_name:
            pack = await db.get_pack_by_short_name(short_name, user_id=user.id)
            if pack is None:
                await callback.message.answer(t("pack_not_found", lang, short_name=html.escape(short_name)))
                return
            await callback.message.answer(
                t("delete_confirm", lang, title=html.escape(pack.title), short_name=html.escape(pack.short_name)),
                reply_markup=_delete_confirm_keyboard(pack.short_name, lang),
            )
        elif action == "del_yes" and short_name:
            service = TelegramPackService(bot, db, bot_username)
            try:
                await service.delete_pack(user.id, short_name, lang=lang)
                await safe_edit_text(
                    callback.message,
                    t("pack_deleted", lang, short_name=html.escape(short_name)),
                )
            except PackServiceError as exc:
                await safe_edit_text(callback.message, exc.user_message)
        elif action == "del_no":
            await safe_edit_text(callback.message, t("cancelled", lang))

    return router
