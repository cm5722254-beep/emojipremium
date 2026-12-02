"""Telegram Custom Emoji pack creation, management, and error translation service."""

from __future__ import annotations

import asyncio
import logging
import re
import secrets
import string
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Literal

from aiogram import Bot
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramBadRequest,
    TelegramEntityTooLarge,
    TelegramForbiddenError,
    TelegramNetworkError,
    TelegramNotFound,
    TelegramRetryAfter,
)
from aiogram.types import FSInputFile, InputSticker, StickerSet

from bot.db import Database, PackRecord
from bot.i18n import DEFAULT_LANG, t

logger = logging.getLogger(__name__)

MAX_PACK_NAME_LEN = 64
MAX_PACK_TITLE_LEN = 64
MAX_STICKERS_PER_PACK = 200
MAX_RETRIES = 3

_ALNUM_LOWER = string.ascii_lowercase + string.digits
_VALID_PACK_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class PackServiceError(RuntimeError):
    """Error carrying a localized user-facing message from Telegram pack operations."""

    def __init__(self, user_message: str, raw_error: str = "") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.raw_error = raw_error


@dataclass(slots=True)
class StickerUploadSpec:
    """Single converted emoji file queued for Telegram upload."""

    file_path: Path
    sticker_format: Literal["video", "static", "animated"]
    emoji: str
    emoji_list: list[str] = field(default_factory=list)

    def normalized_emojis(self) -> list[str]:
        items = [e for e in (self.emoji_list or [self.emoji]) if e]
        return (items or ["😀"])[:20]


@dataclass(slots=True)
class PackCreationSummary:
    pack: PackRecord
    short_name: str
    title: str
    share_url: str
    uploaded_items: list[dict[str, Any]]
    failed_items: list[tuple[StickerUploadSpec, str]]
    custom_emoji_ids: list[tuple[str, str]]  # (custom_emoji_id, fallback_emoji)
    uploaded_specs: list[StickerUploadSpec] = field(default_factory=list)
    all_custom_emoji_ids: list[tuple[str, str]] = field(default_factory=list)


def _random_code(length: int = 4) -> str:
    return "".join(secrets.choice(_ALNUM_LOWER) for _ in range(length))


def make_pack_name(
    user_title: str,
    bot_username: str,
    *,
    random_suffix: str | None = None,
    add_random: bool = False,
) -> str:
    """Build a valid Telegram custom emoji pack short_name ending with _by_<bot_username>.

    Rules enforced:
    - lowercase a-z, 0-9, _
    - starts with a letter [a-z]
    - no double underscores '__'
    - ends with _by_<bot_username_lowercase>
    - <= 64 characters total
    """
    clean_bot = re.sub(r"[^a-z0-9_]", "", bot_username.lower()).strip("_")
    if not clean_bot:
        raise ValueError("Invalid bot_username for pack name generation")

    suffix = f"_by_{clean_bot}"
    rand_part = ""
    if random_suffix is not None:
        cleaned_rand = re.sub(r"[^a-z0-9]", "", random_suffix.lower())
        if cleaned_rand:
            rand_part = f"_{cleaned_rand}"
    elif add_random:
        rand_part = f"_{_random_code(4)}"

    max_base_len = MAX_PACK_NAME_LEN - len(suffix) - len(rand_part)
    if max_base_len < 1:
        raise ValueError("Bot username is too long to construct a valid pack short name")

    # Sanitize user title to ASCII a-z0-9_
    raw_slug = user_title.lower().strip()
    raw_slug = re.sub(r"[^a-z0-9_]+", "_", raw_slug)
    raw_slug = re.sub(r"_+", "_", raw_slug).strip("_")

    if not raw_slug:
        # Non-Latin titles (e.g. Khmer or pure emoji): deterministic-looking prefix + random/code
        raw_slug = f"emoji_{_random_code(4)}" if not rand_part else "emoji"
    elif not raw_slug[0].isalpha():
        raw_slug = f"p_{raw_slug}"

    base = raw_slug[:max_base_len].rstrip("_")
    base = re.sub(r"_+", "_", base)
    if not base or not base[0].isalpha():
        base = "p"

    short_name = f"{base}{rand_part}{suffix}"
    short_name = re.sub(r"_+", "_", short_name)
    if len(short_name) > MAX_PACK_NAME_LEN:
        overflow = len(short_name) - MAX_PACK_NAME_LEN
        trimmed_base = base[: max(1, len(base) - overflow)].rstrip("_") or "p"
        short_name = f"{trimmed_base}{rand_part}{suffix}"
        short_name = re.sub(r"_+", "_", short_name)

    if (
        len(short_name) > MAX_PACK_NAME_LEN
        or "__" in short_name
        or not _VALID_PACK_NAME_RE.match(short_name)
        or not short_name.endswith(suffix)
    ):
        raise ValueError(f"Generated invalid pack name: {short_name}")

    return short_name


def translate_telegram_error(exc: Exception, lang: str = DEFAULT_LANG) -> str:
    """Translate real Telegram API errors into clear localized user guidance."""
    raw = str(exc)
    upper = raw.upper()

    if (
        isinstance(exc, TelegramEntityTooLarge)
        or "STICKER_VIDEO_BIG" in upper
        or "VIDEO_BIG" in upper
        or "FILE_TOO_BIG" in upper
        or "TOO_BIG" in upper
        or "TOO_LARGE" in upper
    ):
        return t("tg_err_file_too_big", lang)
    if "PREMIUM" in upper:
        return t("tg_err_premium", lang, raw=raw)
    if "OCCUPIED" in upper or "ALREADY EXISTS" in upper:
        return t("tg_err_occupied", lang)
    if "PEER_ID_INVALID" in upper or "USER_NOT_FOUND" in upper or "BOT_WAS_BLOCKED" in upper:
        return t("tg_err_user_not_started", lang)
    if "STICKERS_TOO_MUCH" in upper or "TOO_MANY_STICKERS" in upper:
        return t("tg_err_too_many", lang)
    if "STICKERSET_INVALID" in upper or "SHORT_NAME" in upper:
        return t("tg_err_invalid_set", lang, raw=raw)
    return t("tg_err_generic", lang, raw=raw)


def _is_name_occupied_error(exc: Exception) -> bool:
    upper = str(exc).upper()
    return "OCCUPIED" in upper or "ALREADY EXISTS" in upper


class TelegramPackService:
    """High-level async service wrapping Telegram Bot API sticker set operations."""

    def __init__(
        self,
        bot: Bot,
        db: Database,
        bot_username: str,
        *,
        max_retries: int = MAX_RETRIES,
        sleep_fn: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.bot = bot
        self.db = db
        self.bot_username = bot_username
        self.max_retries = max_retries
        self._sleep = sleep_fn

    async def _with_retry(
        self,
        operation: Callable[[], Awaitable[Any]],
        *,
        lang: str = DEFAULT_LANG,
    ) -> Any:
        """Execute a Telegram Bot API call retrying up to max_retries on TelegramRetryAfter."""
        attempt = 0
        while True:
            try:
                return await operation()
            except TelegramRetryAfter as exc:
                attempt += 1
                if attempt > self.max_retries:
                    raise PackServiceError(
                        translate_telegram_error(exc, lang),
                        raw_error=str(exc),
                    ) from exc
                wait_sec = max(0.1, float(exc.retry_after))
                logger.warning(
                    "Telegram rate limit hit (retry_after=%ss), attempt %d/%d",
                    exc.retry_after,
                    attempt,
                    self.max_retries,
                )
                await self._sleep(wait_sec)
            except (TelegramBadRequest, TelegramForbiddenError, TelegramNotFound, TelegramEntityTooLarge) as exc:
                logger.warning("Telegram API pack error [%s]: %s", type(exc).__name__, exc)
                raise PackServiceError(
                    translate_telegram_error(exc, lang),
                    raw_error=str(exc),
                ) from exc
            except (TelegramNetworkError, TelegramAPIError) as exc:
                logger.warning("Telegram API network/server error [%s]: %s", type(exc).__name__, exc)
                raise PackServiceError(
                    translate_telegram_error(exc, lang),
                    raw_error=str(exc),
                ) from exc

    async def _upload_input_sticker(
        self,
        user_id: int,
        spec: StickerUploadSpec,
        *,
        lang: str = DEFAULT_LANG,
    ) -> tuple[InputSticker, str]:
        try:
            file_bytes = spec.file_path.stat().st_size
        except OSError:
            file_bytes = -1
        logger.info(
            "Uploading %s (%s, %d bytes) for user %s",
            spec.file_path.name,
            spec.sticker_format,
            file_bytes,
            user_id,
        )
        uploaded = await self._with_retry(
            lambda: self.bot.upload_sticker_file(
                user_id=user_id,
                sticker=FSInputFile(spec.file_path),
                sticker_format=spec.sticker_format,
            ),
            lang=lang,
        )
        sticker = InputSticker(
            sticker=uploaded.file_id,
            format=spec.sticker_format,
            emoji_list=spec.normalized_emojis(),
        )
        return sticker, uploaded.file_id

    async def create_pack(
        self,
        user_id: int,
        title: str,
        first_sticker: StickerUploadSpec,
        *,
        short_name: str | None = None,
        lang: str = DEFAULT_LANG,
    ) -> tuple[PackRecord, dict[str, Any]]:
        """Create a new custom emoji pack using its first sticker, resolving occupied names automatically."""
        clean_title = title.strip()[:MAX_PACK_TITLE_LEN] or "Custom Emoji Pack"
        input_sticker, file_id = await self._upload_input_sticker(user_id, first_sticker, lang=lang)

        auto_named = short_name is None
        candidate_name = short_name or make_pack_name(clean_title, self.bot_username)

        last_err: PackServiceError | None = None
        for attempt in range(4 if auto_named else 1):
            try:
                await self._with_retry(
                    lambda name=candidate_name: self.bot.create_new_sticker_set(
                        user_id=user_id,
                        name=name,
                        title=clean_title,
                        stickers=[input_sticker],
                        sticker_type="custom_emoji",
                    ),
                    lang=lang,
                )
                first_item = {
                    "file_id": file_id,
                    "custom_emoji_id": None,
                    "emoji": first_sticker.normalized_emojis()[0],
                    "format": first_sticker.sticker_format,
                    "filename": first_sticker.file_path.name,
                }
                pack = await self.db.create_pack(
                    user_id=user_id,
                    short_name=candidate_name,
                    title=clean_title,
                    items=[first_item],
                )
                return pack, first_item
            except PackServiceError as exc:
                last_err = exc
                if auto_named and _is_name_occupied_error(Exception(exc.raw_error)) and attempt < 3:
                    candidate_name = make_pack_name(
                        clean_title,
                        self.bot_username,
                        add_random=True,
                    )
                    continue
                raise

        assert last_err is not None
        raise last_err

    async def add_to_pack(
        self,
        user_id: int,
        short_name: str,
        sticker_spec: StickerUploadSpec,
        *,
        lang: str = DEFAULT_LANG,
        persist_db: bool = True,
    ) -> dict[str, Any]:
        """Upload and append a single sticker to an existing custom emoji pack."""
        input_sticker, file_id = await self._upload_input_sticker(user_id, sticker_spec, lang=lang)
        await self._with_retry(
            lambda: self.bot.add_sticker_to_set(
                user_id=user_id,
                name=short_name,
                sticker=input_sticker,
            ),
            lang=lang,
        )
        item = {
            "file_id": file_id,
            "custom_emoji_id": None,
            "emoji": sticker_spec.normalized_emojis()[0],
            "format": sticker_spec.sticker_format,
            "filename": sticker_spec.file_path.name,
        }
        if persist_db:
            pack = await self.db.get_pack_by_short_name(short_name, user_id=user_id)
            if pack is not None:
                await self.db.add_pack_items(pack.id, [item])
        return item

    async def create_pack_batch(
        self,
        user_id: int,
        title: str,
        items: list[StickerUploadSpec],
        *,
        lang: str = DEFAULT_LANG,
        progress_cb: Callable[[int, int], Awaitable[None]] | None = None,
    ) -> PackCreationSummary:
        """Create a pack with item[0] then append items[1..N], fetching custom_emoji_ids afterwards."""
        if not items:
            raise PackServiceError(t("no_items_collected", lang))

        total = min(len(items), MAX_STICKERS_PER_PACK)
        pack, first_record = await self.create_pack(user_id, title, items[0], lang=lang)
        uploaded_items: list[dict[str, Any]] = [first_record]
        uploaded_specs: list[StickerUploadSpec] = [items[0]]
        failed_items: list[tuple[StickerUploadSpec, str]] = []

        if progress_cb is not None:
            await progress_cb(1, total)

        for idx, spec in enumerate(items[1:total], start=2):
            try:
                rec = await self.add_to_pack(
                    user_id,
                    pack.short_name,
                    spec,
                    lang=lang,
                    persist_db=True,
                )
                uploaded_items.append(rec)
                uploaded_specs.append(spec)
            except PackServiceError as exc:
                failed_items.append((spec, exc.user_message))
                if "TOO_MANY" in exc.raw_error.upper() or "TOO_MUCH" in exc.raw_error.upper():
                    break
            if progress_cb is not None:
                await progress_cb(idx, total)

        custom_emoji_ids = await self._sync_custom_emoji_ids(pack.short_name, pack.id, lang=lang)
        updated_pack = await self.db.get_pack_by_short_name(pack.short_name, user_id=user_id) or pack
        return PackCreationSummary(
            pack=updated_pack,
            short_name=updated_pack.short_name,
            title=updated_pack.title,
            share_url=f"https://t.me/addemoji/{updated_pack.short_name}",
            uploaded_items=uploaded_items,
            failed_items=failed_items,
            custom_emoji_ids=custom_emoji_ids,
            uploaded_specs=uploaded_specs,
            all_custom_emoji_ids=custom_emoji_ids,
        )

    async def add_batch_to_pack(
        self,
        user_id: int,
        short_name: str,
        items: list[StickerUploadSpec],
        *,
        lang: str = DEFAULT_LANG,
        progress_cb: Callable[[int, int], Awaitable[None]] | None = None,
    ) -> PackCreationSummary:
        """Append multiple emojis to an existing user-owned pack."""
        pack = await self.db.get_pack_by_short_name(short_name, user_id=user_id)
        if pack is None:
            raise PackServiceError(t("pack_not_found", lang, short_name=short_name))

        sticker_set = await self.get_pack_info(short_name, lang=lang)
        existing_count = len(sticker_set.stickers)
        remaining = max(0, MAX_STICKERS_PER_PACK - existing_count)
        if remaining == 0:
            raise PackServiceError(t("tg_err_too_many", lang))

        batch = items[:remaining]
        total = len(batch)
        uploaded_items: list[dict[str, Any]] = []
        uploaded_specs: list[StickerUploadSpec] = []
        failed_items: list[tuple[StickerUploadSpec, str]] = []

        for idx, spec in enumerate(batch, start=1):
            try:
                rec = await self.add_to_pack(
                    user_id,
                    short_name,
                    spec,
                    lang=lang,
                    persist_db=True,
                )
                uploaded_items.append(rec)
                uploaded_specs.append(spec)
            except PackServiceError as exc:
                failed_items.append((spec, exc.user_message))
            if progress_cb is not None:
                await progress_cb(idx, total)

        if not uploaded_items and failed_items:
            raise PackServiceError(
                t("pack_add_all_failed", lang, reason=failed_items[0][1]),
                raw_error=failed_items[0][1],
            )

        custom_emoji_ids = await self._sync_custom_emoji_ids(short_name, pack.id, lang=lang)
        updated_pack = await self.db.get_pack_by_short_name(short_name, user_id=user_id) or pack
        return PackCreationSummary(
            pack=updated_pack,
            short_name=short_name,
            title=sticker_set.title or updated_pack.title,
            share_url=f"https://t.me/addemoji/{short_name}",
            uploaded_items=uploaded_items,
            failed_items=failed_items,
            custom_emoji_ids=custom_emoji_ids[-len(uploaded_items) :] if uploaded_items else [],
            uploaded_specs=uploaded_specs,
            all_custom_emoji_ids=custom_emoji_ids,
        )

    async def get_pack_info(self, short_name: str, *, lang: str = DEFAULT_LANG) -> StickerSet:
        return await self._with_retry(
            lambda: self.bot.get_sticker_set(name=short_name),
            lang=lang,
        )

    async def _sync_custom_emoji_ids(
        self,
        short_name: str,
        pack_id: int | None = None,
        *,
        lang: str = DEFAULT_LANG,
    ) -> list[tuple[str, str]]:
        """Query Telegram for created custom_emoji_ids so previews and DB records stay up to date."""
        try:
            sticker_set: StickerSet = await self.get_pack_info(short_name, lang=lang)
        except PackServiceError:
            return []

        if pack_id is not None:
            await self.db.update_pack_count(pack_id, len(sticker_set.stickers))
            await self.db.sync_pack_custom_emoji_ids(
                pack_id,
                [s.custom_emoji_id for s in sticker_set.stickers],
            )

        pairs: list[tuple[str, str]] = []
        for s in sticker_set.stickers:
            if s.custom_emoji_id:
                pairs.append((s.custom_emoji_id, s.emoji or "😀"))
        return pairs

    async def delete_pack(
        self,
        user_id: int,
        short_name: str,
        *,
        lang: str = DEFAULT_LANG,
    ) -> bool:
        """Delete a pack from Telegram and remove it from local DB."""
        pack = await self.db.get_pack_by_short_name(short_name, user_id=user_id)
        if pack is None:
            raise PackServiceError(t("pack_not_found", lang, short_name=short_name))

        try:
            await self._with_retry(
                lambda: self.bot.delete_sticker_set(name=short_name),
                lang=lang,
            )
        except PackServiceError as exc:
            # If Telegram reports the pack was already deleted externally, clean local DB anyway.
            if "STICKERSET_INVALID" not in exc.raw_error.upper():
                raise

        return await self.db.delete_pack(short_name, user_id=user_id)

    async def list_packs(self, user_id: int) -> list[PackRecord]:
        return await self.db.list_user_packs(user_id)
