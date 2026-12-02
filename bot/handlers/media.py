"""Handlers for media ingestion, conversion, split mode, background cleanup, and emoji mapping."""

from __future__ import annotations

import asyncio
import html
import importlib.util
import logging
import mimetypes
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from bot.config import Settings
from bot.db import Database
from bot.handlers.common import (
    PackStates,
    RateLimiter,
    UserLockRegistry,
    collecting_keyboard,
    emoji_prompt_keyboard,
    extract_emojis,
    get_user_session_dir,
    safe_edit_text,
)
from bot.i18n import t
from bot.services.bg_remover import BgMode
from bot.services.converter import (
    ALL_SUPPORTED_EXTENSIONS,
    ConversionError,
    ConvertResult,
    MediaConverter,
    parse_split_grid,
)

logger = logging.getLogger(__name__)

_MIME_TO_EXT: dict[str, str] = {
    "image/gif": ".gif",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "video/quicktime": ".mov",
    "video/x-matroska": ".mkv",
    "application/x-tgsticker": ".tgs",
}

_VALID_BG_MODES = ("auto", "ai", "off")


@dataclass(slots=True)
class ExtractedMedia:
    file_id: str
    file_size: int | None
    extension: str
    is_tgs_sticker: bool = False


class AlbumCollector:
    """Buffers incoming media_group messages briefly so an album is processed as one batch."""

    def __init__(self, wait_sec: float = 0.5) -> None:
        self.wait_sec = wait_sec
        self._groups: dict[str, list[Message]] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def push(
        self,
        group_id: str,
        message: Message,
        handler_coro_factory,
    ) -> None:
        bucket = self._groups.setdefault(group_id, [])
        bucket.append(message)
        if group_id not in self._tasks:
            self._tasks[group_id] = asyncio.create_task(
                self._flush_after_delay(group_id, handler_coro_factory)
            )

    async def _flush_after_delay(self, group_id: str, handler_coro_factory) -> None:
        try:
            await asyncio.sleep(self.wait_sec)
            msgs = sorted(self._groups.pop(group_id, []), key=lambda m: m.message_id)
            if msgs:
                await handler_coro_factory(msgs)
        finally:
            self._tasks.pop(group_id, None)

    async def flush_user(self, user_id: int) -> None:
        """Await any pending album tasks for this user before finalizing /done."""
        prefix = f"{user_id}:"
        tasks = [task for gid, task in list(self._tasks.items()) if gid.startswith(prefix)]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)


def _has_rembg() -> bool:
    return importlib.util.find_spec("rembg") is not None


async def _get_user_bg_mode(db: Database, user_id: int) -> BgMode:
    raw = (await db.get_setting(f"nobg_{user_id}") or "auto").strip().lower()
    if raw in _VALID_BG_MODES:
        return raw  # type: ignore[return-value]
    return "auto"


def _format_convert_details(res: ConvertResult, lang: str, *, suffix: str = "") -> str:
    parts = [f"{res.width}x{res.height}", f"{res.size_bytes // 1024}KB"]
    if res.sticker_format == "video":
        parts.append(f"{res.duration:.1f}s")
    if res.bg_removed:
        parts.append(t("bg_cleaned_tag", lang))
    if suffix:
        parts.append(suffix)
    return ", ".join(parts)


def _build_emoji_kb(
    res: ConvertResult,
    lang: str,
    *,
    is_long_video: bool,
    bg_mode_used: BgMode,
) -> InlineKeyboardMarkup:
    return emoji_prompt_keyboard(
        lang,
        show_trim_option=is_long_video and res.mode_used != "trim",
        show_keep_bg=res.bg_removed,
        show_edge_bg=(not res.bg_removed and bg_mode_used != "edge"),
        show_ai_bg=(_has_rembg() and bg_mode_used != "ai"),
    )


def _extract_media(message: Message) -> ExtractedMedia | None:
    if message.animation is not None:
        ext = Path(message.animation.file_name or "").suffix.lower()
        if ext not in ALL_SUPPORTED_EXTENSIONS:
            ext = _MIME_TO_EXT.get((message.animation.mime_type or "").lower(), ".mp4")
        return ExtractedMedia(
            file_id=message.animation.file_id,
            file_size=message.animation.file_size,
            extension=ext,
        )

    if message.video is not None:
        ext = Path(message.video.file_name or "").suffix.lower()
        if ext not in ALL_SUPPORTED_EXTENSIONS:
            ext = _MIME_TO_EXT.get((message.video.mime_type or "").lower(), ".mp4")
        return ExtractedMedia(
            file_id=message.video.file_id,
            file_size=message.video.file_size,
            extension=ext,
        )

    if message.video_note is not None:
        return ExtractedMedia(
            file_id=message.video_note.file_id,
            file_size=message.video_note.file_size,
            extension=".mp4",
        )

    if message.photo:
        largest = message.photo[-1]
        return ExtractedMedia(
            file_id=largest.file_id,
            file_size=largest.file_size,
            extension=".jpg",
        )

    if message.sticker is not None:
        st = message.sticker
        if st.is_animated:
            return ExtractedMedia(
                file_id=st.file_id,
                file_size=st.file_size,
                extension=".tgs",
                is_tgs_sticker=True,
            )
        if st.is_video:
            return ExtractedMedia(
                file_id=st.file_id,
                file_size=st.file_size,
                extension=".webm",
            )
        return ExtractedMedia(
            file_id=st.file_id,
            file_size=st.file_size,
            extension=".webp",
        )

    if message.document is not None:
        doc = message.document
        mime = (doc.mime_type or "").lower()
        ext = Path(doc.file_name or "").suffix.lower()
        if ext not in ALL_SUPPORTED_EXTENSIONS:
            ext = _MIME_TO_EXT.get(mime) or (mimetypes.guess_extension(mime) or "")
        if ext in ALL_SUPPORTED_EXTENSIONS or mime.startswith("video/"):
            if ext not in ALL_SUPPORTED_EXTENSIONS:
                ext = ".mp4"
            return ExtractedMedia(
                file_id=doc.file_id,
                file_size=doc.file_size,
                extension=ext,
                is_tgs_sticker=(ext == ".tgs"),
            )

    return None


async def _flush_pending_item_if_needed(state: FSMContext) -> list[dict]:
    data = await state.get_data()
    items: list[dict] = list(data.get("items") or [])
    pending = data.get("pending_item")
    if pending:
        raw_src = pending.get("raw_source_path")
        if raw_src:
            Path(raw_src).unlink(missing_ok=True)
        item = dict(pending)
        item.pop("raw_source_path", None)
        item.setdefault("emoji", "😀")
        items.append(item)
        await state.update_data(items=items, pending_item=None)
    return items


async def _process_single_media(
    message: Message,
    media: ExtractedMedia,
    state: FSMContext,
    bot: Bot,
    db: Database,
    settings: Settings,
    converter: MediaConverter,
    lang: str,
) -> None:
    user = message.from_user
    assert user is not None

    if media.file_size is not None and media.file_size > settings.max_file_bytes:
        await message.answer(
            t(
                "file_too_big_input",
                lang,
                size_mb=media.file_size / (1024 * 1024),
                max_mb=settings.max_file_mb,
            )
        )
        return

    items = await _flush_pending_item_if_needed(state)
    if len(items) >= 200:
        await message.answer(t("pack_item_limit", lang))
        return

    data = await state.get_data()
    split_grid = data.get("split_grid")
    bg_mode = await _get_user_bg_mode(db, user.id)
    session_dir = get_user_session_dir(settings.temp_dir, user.id)
    uid = uuid.uuid4().hex[:10]
    raw_path = session_dir / f"src_{uid}{media.extension}"

    status_msg = await message.answer(
        t("processing_media", lang, step=t("step_downloading", lang))
    )

    try:
        raw_path.parent.mkdir(parents=True, exist_ok=True)
        await bot.download(media.file_id, destination=raw_path)
        if not raw_path.is_file():
            raise ConversionError("Failed to download media file from Telegram")
        actual_size = raw_path.stat().st_size
        if actual_size > settings.max_file_bytes:
            raise ConversionError(
                t(
                    "file_too_big_input",
                    lang,
                    size_mb=actual_size / (1024 * 1024),
                    max_mb=settings.max_file_mb,
                )
            )

        caption_emojis = extract_emojis(message.caption or "", limit=1)
        default_emoji = caption_emojis[0] if caption_emojis else "😀"

        if split_grid and isinstance(split_grid, (list, tuple)) and len(split_grid) == 2:
            cols, rows = int(split_grid[0]), int(split_grid[1])
            grid_label = f"{cols}x{rows}"
            await safe_edit_text(
                status_msg,
                t(
                    "processing_media",
                    lang,
                    step=t("step_splitting", lang, grid=grid_label, done=0, total=cols * rows),
                ),
            )

            async def on_split_progress(done: int, total: int) -> None:
                await safe_edit_text(
                    status_msg,
                    t(
                        "processing_media",
                        lang,
                        step=t("step_splitting", lang, grid=grid_label, done=done, total=total),
                    ),
                )

            results = await converter.split(
                raw_path,
                session_dir,
                f"tile_{uid}",
                cols=cols,
                rows=rows,
                progress_cb=on_split_progress,
            )
            for res in results:
                if len(items) >= 200:
                    break
                items.append(
                    {
                        "file_path": str(res.output_path),
                        "sticker_format": res.sticker_format,
                        "emoji": default_emoji,
                        "filename": res.output_path.name,
                    }
                )
                await db.record_event(user.id, "convert")
            await state.set_state(PackStates.collecting)
            await state.update_data(items=items, split_grid=None, pending_item=None)
            raw_path.unlink(missing_ok=True)
            await safe_edit_text(
                status_msg,
                t(
                    "split_ready",
                    lang,
                    grid=grid_label,
                    count=len(results),
                    emoji=default_emoji,
                ),
            )
            return

        src_duration = 0.0
        if not media.is_tgs_sticker and media.extension not in (".png", ".jpg", ".jpeg", ".bmp"):
            await safe_edit_text(
                status_msg,
                t("processing_media", lang, step=t("step_probing", lang)),
            )
            probe = await converter.probe(raw_path)
            src_duration = probe.duration

        await safe_edit_text(
            status_msg,
            t("processing_media", lang, step=t("step_encoding", lang)),
        )
        res = await converter.convert(
            raw_path,
            session_dir,
            f"emoji_{uid}",
            mode="speedup",
            bg_mode=bg_mode,
        )
        await db.record_event(user.id, "convert")

        is_long_video = src_duration > 3.0 and res.sticker_format == "video"
        keep_raw_for_options = res.sticker_format in ("video", "static") and not caption_emojis
        if not keep_raw_for_options:
            raw_path.unlink(missing_ok=True)

        pending_payload = {
            "file_path": str(res.output_path),
            "sticker_format": res.sticker_format,
            "emoji": default_emoji,
            "filename": res.output_path.name,
            "raw_source_path": str(raw_path) if keep_raw_for_options else None,
            "uid": uid,
            "is_long_video": is_long_video,
            "time_mode": "speedup",
            "bg_mode_used": bg_mode,
        }

        if caption_emojis:
            pending_payload.pop("raw_source_path", None)
            items.append(pending_payload)
            await state.set_state(PackStates.collecting)
            await state.update_data(items=items, pending_item=None)
            await safe_edit_text(
                status_msg,
                t("emoji_assigned", lang, emoji=default_emoji, total=len(items)),
            )
            return

        await state.set_state(PackStates.waiting_emoji)
        await state.update_data(pending_item=pending_payload)

        if res.sticker_format == "animated":
            await safe_edit_text(
                status_msg,
                t("tgs_passthrough_notice", lang),
                reply_markup=emoji_prompt_keyboard(lang),
            )
        else:
            details = _format_convert_details(res, lang)
            await safe_edit_text(
                status_msg,
                t("converted_ready", lang, details=details),
                reply_markup=_build_emoji_kb(
                    res,
                    lang,
                    is_long_video=is_long_video,
                    bg_mode_used=bg_mode,
                ),
            )
    except ConversionError as exc:
        raw_path.unlink(missing_ok=True)
        await safe_edit_text(
            status_msg,
            t("conversion_failed", lang, reason=html.escape(str(exc))),
        )
    except Exception:
        raw_path.unlink(missing_ok=True)
        logger.exception("Unexpected error processing media for user %s", user.id)
        await safe_edit_text(status_msg, t("unexpected_error", lang))


async def _process_album_messages(
    messages: list[Message],
    state: FSMContext,
    bot: Bot,
    db: Database,
    settings: Settings,
    converter: MediaConverter,
    user_locks: UserLockRegistry,
) -> None:
    first = messages[0]
    user = first.from_user
    if user is None:
        return
    lang = await db.upsert_user(user.id, user.username, user.first_name)
    bg_mode = await _get_user_bg_mode(db, user.id)

    async with user_locks.get(user.id):
        items = await _flush_pending_item_if_needed(state)
        session_dir = get_user_session_dir(settings.temp_dir, user.id)
        total = len(messages)
        status_msg = await first.answer(
            t("processing_media", lang, step=f"0/{total}")
        )
        added = 0
        shared_caption_emoji = next(
            (extract_emojis(m.caption or "", limit=1)[0] for m in messages if extract_emojis(m.caption or "", limit=1)),
            "😀",
        )

        for idx, msg in enumerate(messages, start=1):
            if len(items) >= 200:
                break
            media = _extract_media(msg)
            if media is None:
                continue
            if media.file_size is not None and media.file_size > settings.max_file_bytes:
                continue

            uid = uuid.uuid4().hex[:10]
            raw_path = session_dir / f"alb_{uid}{media.extension}"
            try:
                raw_path.parent.mkdir(parents=True, exist_ok=True)
                await bot.download(media.file_id, destination=raw_path)
                if not raw_path.is_file() or raw_path.stat().st_size > settings.max_file_bytes:
                    continue
                res = await converter.convert(
                    raw_path,
                    session_dir,
                    f"emoji_{uid}",
                    mode="speedup",
                    bg_mode=bg_mode,
                )
                await db.record_event(user.id, "convert")
                item_emojis = extract_emojis(msg.caption or "", limit=1)
                emoji_val = item_emojis[0] if item_emojis else shared_caption_emoji
                items.append(
                    {
                        "file_path": str(res.output_path),
                        "sticker_format": res.sticker_format,
                        "emoji": emoji_val,
                        "filename": res.output_path.name,
                    }
                )
                added += 1
            except Exception as exc:
                logger.warning("Album item failed for user %s: %s", user.id, exc)
            finally:
                raw_path.unlink(missing_ok=True)

            await safe_edit_text(
                status_msg,
                t("processing_media", lang, step=f"{idx}/{total}"),
            )

        await state.set_state(PackStates.collecting)
        await state.update_data(items=items, pending_item=None)
        if added > 0:
            await safe_edit_text(
                status_msg,
                t("emoji_assigned", lang, emoji=shared_caption_emoji, total=len(items)),
            )
        else:
            await safe_edit_text(status_msg, t("unsupported_media", lang))


async def _reconvert_pending_item(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    settings: Settings,
    converter: MediaConverter,
    user_locks: UserLockRegistry,
    *,
    time_mode: Literal["speedup", "trim"] | None = None,
    bg_mode: BgMode | None = None,
) -> None:
    user = callback.from_user
    lang = await db.upsert_user(user.id, user.username, user.first_name)
    await callback.answer()

    async with user_locks.get(user.id):
        data = await state.get_data()
        pending = data.get("pending_item")
        if not pending or not pending.get("raw_source_path"):
            return
        raw_path = Path(pending["raw_source_path"])
        if not raw_path.is_file():
            return

        if bg_mode == "ai" and not _has_rembg():
            if isinstance(callback.message, Message):
                await callback.message.answer(t("ai_bg_unavailable", lang))
            return

        active_time_mode: Literal["speedup", "trim"] = time_mode or pending.get("time_mode") or "speedup"
        active_bg_mode: BgMode = bg_mode or pending.get("bg_mode_used") or "auto"
        session_dir = get_user_session_dir(settings.temp_dir, user.id)
        uid = uuid.uuid4().hex[:10]

        if isinstance(callback.message, Message):
            await safe_edit_text(
                callback.message,
                t("processing_media", lang, step=t("step_encoding", lang)),
            )
        try:
            res = await converter.convert(
                raw_path,
                session_dir,
                f"emoji_{uid}",
                mode=active_time_mode,
                bg_mode=active_bg_mode,
            )
            Path(pending["file_path"]).unlink(missing_ok=True)
            pending["file_path"] = str(res.output_path)
            pending["filename"] = res.output_path.name
            pending["time_mode"] = active_time_mode
            pending["bg_mode_used"] = active_bg_mode
            await state.update_data(pending_item=pending)

            if isinstance(callback.message, Message):
                is_long = bool(pending.get("is_long_video"))
                suffix = "trim" if active_time_mode == "trim" else ""
                details = _format_convert_details(res, lang, suffix=suffix)
                await safe_edit_text(
                    callback.message,
                    t("converted_ready", lang, details=details),
                    reply_markup=_build_emoji_kb(
                        res,
                        lang,
                        is_long_video=is_long,
                        bg_mode_used=active_bg_mode,
                    ),
                )
        except Exception as exc:
            logger.warning("Reconvert failed for user %s: %s", user.id, exc)
            if isinstance(callback.message, Message):
                await safe_edit_text(
                    callback.message,
                    t("conversion_failed", lang, reason=html.escape(str(exc))),
                )


def create_router() -> Router:
    """Build a fresh router for media ingestion, split mode, bg removal, and emoji assignment."""
    router = Router(name="media")

    @router.message(Command("nobg"))
    async def cmd_nobg(
        message: Message,
        command: CommandObject,
        db: Database,
    ) -> None:
        user = message.from_user
        if user is None:
            return
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        arg = (command.args or "").strip().lower()
        if not arg:
            cur = await _get_user_bg_mode(db, user.id)
            await message.answer(t("nobg_usage", lang, mode=cur))
            return
        if arg in ("on", "auto", "edge"):
            chosen = "auto"
        elif arg in ("ai", "rembg"):
            if not _has_rembg():
                await message.answer(t("ai_bg_unavailable", lang))
                return
            chosen = "ai"
        elif arg in ("off", "none", "keep"):
            chosen = "off"
        else:
            cur = await _get_user_bg_mode(db, user.id)
            await message.answer(t("nobg_usage", lang, mode=cur))
            return

        await db.set_setting(f"nobg_{user.id}", chosen)
        await message.answer(t("nobg_updated", lang, mode=chosen))

    @router.message(PackStates.collecting, Command("split"))
    @router.message(PackStates.waiting_emoji, Command("split"))
    async def cmd_split(
        message: Message,
        command: CommandObject,
        state: FSMContext,
        db: Database,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        arg = (command.args or "").strip().lower()
        if arg in ("off", "0", "none"):
            await state.update_data(split_grid=None)
            await message.answer(t("split_disabled", lang))
            return

        parsed = parse_split_grid(arg)
        if parsed is None:
            await message.answer(t("split_usage", lang))
            return

        cols, rows = parsed
        await state.update_data(split_grid=[cols, rows])
        await message.answer(
            t("split_enabled", lang, cols=cols, rows=rows, total=cols * rows)
        )

    @router.message(
        PackStates.collecting,
        F.content_type.in_(
            {"animation", "video", "video_note", "photo", "sticker", "document"}
        ),
    )
    @router.message(
        PackStates.waiting_emoji,
        F.content_type.in_(
            {"animation", "video", "video_note", "photo", "sticker", "document"}
        ),
    )
    async def handle_collecting_media(
        message: Message,
        state: FSMContext,
        bot: Bot,
        db: Database,
        settings: Settings,
        converter: MediaConverter,
        rate_limiter: RateLimiter,
        user_locks: UserLockRegistry,
        album_collector: AlbumCollector,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)

        if not rate_limiter.check(user.id):
            await message.answer(t("rate_limited", lang, limit=settings.rate_limit_per_min))
            return

        media = _extract_media(message)
        if media is None:
            await message.answer(t("unsupported_media", lang))
            return

        if message.media_group_id:
            album_collector.push(
                f"{user.id}:{message.media_group_id}",
                message,
                lambda msgs: _process_album_messages(
                    msgs,
                    state=state,
                    bot=bot,
                    db=db,
                    settings=settings,
                    converter=converter,
                    user_locks=user_locks,
                ),
            )
            return

        async with user_locks.get(user.id):
            await _process_single_media(
                message=message,
                media=media,
                state=state,
                bot=bot,
                db=db,
                settings=settings,
                converter=converter,
                lang=lang,
            )

    @router.callback_query(PackStates.waiting_emoji, F.data == "emoji:default")
    async def cb_default_emoji(
        callback: CallbackQuery,
        state: FSMContext,
        db: Database,
        user_locks: UserLockRegistry,
    ) -> None:
        user = callback.from_user
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        await callback.answer()

        async with user_locks.get(user.id):
            data = await state.get_data()
            pending = data.get("pending_item")
            if not pending:
                return
            raw_src = pending.get("raw_source_path")
            if raw_src:
                Path(raw_src).unlink(missing_ok=True)
            items = list(data.get("items") or [])
            items.append(
                {
                    "file_path": pending["file_path"],
                    "sticker_format": pending["sticker_format"],
                    "emoji": "😀",
                    "filename": pending["filename"],
                }
            )
            await state.set_state(PackStates.collecting)
            await state.update_data(items=items, pending_item=None)

            if isinstance(callback.message, Message):
                await safe_edit_text(
                    callback.message,
                    t("emoji_assigned", lang, emoji="😀", total=len(items)),
                )

    @router.callback_query(PackStates.waiting_emoji, F.data == "emoji:trim_last")
    async def cb_trim_last_video(
        callback: CallbackQuery,
        state: FSMContext,
        db: Database,
        settings: Settings,
        converter: MediaConverter,
        user_locks: UserLockRegistry,
    ) -> None:
        await _reconvert_pending_item(
            callback, state, db, settings, converter, user_locks, time_mode="trim"
        )

    @router.callback_query(PackStates.waiting_emoji, F.data == "emoji:keep_bg")
    async def cb_keep_bg(
        callback: CallbackQuery,
        state: FSMContext,
        db: Database,
        settings: Settings,
        converter: MediaConverter,
        user_locks: UserLockRegistry,
    ) -> None:
        await _reconvert_pending_item(
            callback, state, db, settings, converter, user_locks, bg_mode="off"
        )

    @router.callback_query(PackStates.waiting_emoji, F.data == "emoji:rmbg_edge")
    async def cb_rmbg_edge(
        callback: CallbackQuery,
        state: FSMContext,
        db: Database,
        settings: Settings,
        converter: MediaConverter,
        user_locks: UserLockRegistry,
    ) -> None:
        await _reconvert_pending_item(
            callback, state, db, settings, converter, user_locks, bg_mode="edge"
        )

    @router.callback_query(PackStates.waiting_emoji, F.data == "emoji:rmbg_ai")
    async def cb_rmbg_ai(
        callback: CallbackQuery,
        state: FSMContext,
        db: Database,
        settings: Settings,
        converter: MediaConverter,
        user_locks: UserLockRegistry,
    ) -> None:
        await _reconvert_pending_item(
            callback, state, db, settings, converter, user_locks, bg_mode="ai"
        )

    @router.message(PackStates.waiting_emoji, F.text, ~F.text.startswith("/"))
    async def receive_emoji_text(
        message: Message,
        state: FSMContext,
        db: Database,
        user_locks: UserLockRegistry,
    ) -> None:
        user = message.from_user
        assert user is not None
        lang = await db.upsert_user(user.id, user.username, user.first_name)

        emojis = extract_emojis(message.text or "", limit=5)
        if not emojis:
            await message.answer(
                t("invalid_emoji", lang),
                reply_markup=emoji_prompt_keyboard(lang),
            )
            return

        async with user_locks.get(user.id):
            data = await state.get_data()
            pending = data.get("pending_item")
            if not pending:
                await state.set_state(PackStates.collecting)
                return
            raw_src = pending.get("raw_source_path")
            if raw_src:
                Path(raw_src).unlink(missing_ok=True)
            chosen_emoji = emojis[0]
            items = list(data.get("items") or [])
            items.append(
                {
                    "file_path": pending["file_path"],
                    "sticker_format": pending["sticker_format"],
                    "emoji": chosen_emoji,
                    "filename": pending["filename"],
                }
            )
            await state.set_state(PackStates.collecting)
            await state.update_data(items=items, pending_item=None)
            start_config = await db.get_json_setting("start_config")
            await message.answer(
                t("emoji_assigned", lang, emoji=chosen_emoji, total=len(items)),
                reply_markup=collecting_keyboard(lang, start_config=start_config),
            )

    @router.message(PackStates.collecting)
    async def fallback_collecting_unknown(message: Message, db: Database) -> None:
        """Handle unexpected or unsupported message types while collecting without crashing."""
        user = message.from_user
        if user is None:
            return
        lang = await db.upsert_user(user.id, user.username, user.first_name)
        await message.answer(t("unknown_message_collecting", lang))

    return router
