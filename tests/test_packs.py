"""Unit tests for pack name validation, retry logic, error translation, and pack service."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest, TelegramEntityTooLarge, TelegramRetryAfter
from aiogram.methods import CreateNewStickerSet

from bot.db import Database
from bot.services.telegram_packs import (
    PackServiceError,
    StickerUploadSpec,
    TelegramPackService,
    make_pack_name,
    translate_telegram_error,
)


def test_make_pack_name_rules() -> None:
    bot_user = "CheatzPremuin_Bot"
    # Normal ASCII title
    n1 = make_pack_name("Funny Cat Pack!", bot_user)
    assert n1 == "funny_cat_pack_by_cheatzpremuin_bot"
    assert "__" not in n1
    assert len(n1) <= 64
    assert n1[0].isalpha()

    # Numeric start
    n2 = make_pack_name("12345 Cool", bot_user)
    assert n2.startswith("p_12345_cool_by_cheatzpremuin_bot")
    assert n2[0].isalpha()
    assert "__" not in n2

    # Pure Khmer / non-ASCII title
    n3 = make_pack_name("សត្វគួរឱ្យស្រលាញ់ 🔥", bot_user)
    assert re.match(r"^[a-z][a-z0-9_]*_by_cheatzpremuin_bot$", n3)
    assert "__" not in n3
    assert len(n3) <= 64

    # Double underscores collapsed and max length <= 64 enforced
    long_title = "a" * 80 + "__extra___words"
    n4 = make_pack_name(long_title, bot_user, random_suffix="ab12")
    assert len(n4) <= 64
    assert "__" not in n4
    assert n4.endswith("_ab12_by_cheatzpremuin_bot")

    # Random suffix mode generates 4-char code
    n5 = make_pack_name("khmer", bot_user, add_random=True)
    assert re.match(r"^khmer_[a-z0-9]{4}_by_cheatzpremuin_bot$", n5)


def test_translate_telegram_errors_to_khmer() -> None:
    dummy_method = CreateNewStickerSet(
        user_id=1,
        name="a_by_bot",
        title="t",
        stickers=[],
    )

    msg_premium = translate_telegram_error(
        TelegramBadRequest(dummy_method, "Bad Request: USER_IS_NOT_PREMIUM"), lang="km"
    )
    assert "Telegram Premium" in msg_premium

    msg_occupied = translate_telegram_error(
        TelegramBadRequest(dummy_method, "Bad Request: STICKERSET_NAME_OCCUPIED"), lang="km"
    )
    assert "ឈ្មោះ Pack" in msg_occupied

    msg_invalid = translate_telegram_error(
        TelegramBadRequest(dummy_method, "Bad Request: STICKERSET_INVALID"), lang="km"
    )
    assert "STICKERSET_INVALID" in msg_invalid

    msg_too_many = translate_telegram_error(
        TelegramBadRequest(dummy_method, "Bad Request: STICKERS_TOO_MUCH"), lang="km"
    )
    assert "200" in msg_too_many

    msg_too_big = translate_telegram_error(
        TelegramEntityTooLarge(dummy_method, "Request Entity Too Large"), lang="km"
    )
    assert "64KB" in msg_too_big
    assert "256KB" in msg_too_big

    msg_video_big = translate_telegram_error(
        TelegramBadRequest(dummy_method, "Bad Request: STICKER_VIDEO_BIG"), lang="km"
    )
    assert "64KB" in msg_video_big

    msg_video_err = translate_telegram_error(
        TelegramBadRequest(dummy_method, "Bad Request: STICKER_VIDEO_LONG"), lang="km"
    )
    assert "STICKER_VIDEO_LONG" in msg_video_err
    assert "STICKERSET_INVALID" not in msg_video_err


@pytest.mark.asyncio
async def test_retry_after_and_pack_lifecycle(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    await db.init()
    try:
        bot = AsyncMock()
        sleep_calls: list[float] = []

        async def fake_sleep(sec: float) -> None:
            sleep_calls.append(sec)

        dummy_method = CreateNewStickerSet(
            user_id=101,
            name="test_by_mybot",
            title="Test",
            stickers=[],
        )

        # upload_sticker_file succeeds immediately
        upload_counter = 0

        async def fake_upload(**kwargs):
            nonlocal upload_counter
            upload_counter += 1
            return SimpleNamespace(file_id=f"uploaded_file_{upload_counter}")

        bot.upload_sticker_file.side_effect = fake_upload

        # create_new_sticker_set fails twice with RetryAfter, then succeeds on 3rd call
        create_calls = 0

        async def fake_create(**kwargs):
            nonlocal create_calls
            create_calls += 1
            if create_calls <= 2:
                raise TelegramRetryAfter(dummy_method, "Too Many Requests", retry_after=2)
            return True

        bot.create_new_sticker_set.side_effect = fake_create
        bot.add_sticker_to_set.return_value = True
        bot.get_sticker_set.return_value = SimpleNamespace(
            name="demo_by_mybot",
            title="Demo",
            stickers=[
                SimpleNamespace(custom_emoji_id="ce_1", emoji="😀", file_id="f1", is_video=True, is_animated=False),
                SimpleNamespace(custom_emoji_id="ce_2", emoji="🔥", file_id="f2", is_video=True, is_animated=False),
            ],
        )
        bot.delete_sticker_set.return_value = True

        service = TelegramPackService(bot, db, "MyBot", max_retries=3, sleep_fn=fake_sleep)

        f1 = tmp_path / "e1.webm"
        f2 = tmp_path / "e2.webm"
        f1.write_bytes(b"webm1")
        f2.write_bytes(b"webm2")

        summary = await service.create_pack_batch(
            user_id=101,
            title="Demo",
            items=[
                StickerUploadSpec(file_path=f1, sticker_format="video", emoji="😀"),
                StickerUploadSpec(file_path=f2, sticker_format="video", emoji="🔥"),
            ],
        )

        assert create_calls == 3
        assert sleep_calls == [2.0, 2.0]
        assert summary.short_name == "demo_by_mybot"
        assert summary.share_url == "https://t.me/addemoji/demo_by_mybot"
        assert len(summary.uploaded_items) == 2
        assert summary.custom_emoji_ids == [("ce_1", "😀"), ("ce_2", "🔥")]

        # First item uses create_new_sticker_set (3 attempts with 2 retries), second uses add_sticker_to_set
        assert bot.create_new_sticker_set.await_count == 3
        assert len(bot.create_new_sticker_set.call_args.kwargs["stickers"]) == 1
        assert bot.add_sticker_to_set.await_count == 1

        packs = await service.list_packs(101)
        assert len(packs) == 1
        assert packs[0].sticker_count == 2

        deleted = await service.delete_pack(101, summary.short_name)
        assert deleted is True
        assert await service.list_packs(101) == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_retry_after_exhausted_raises_error(tmp_path: Path) -> None:
    db = Database(tmp_path / "test_exhaust.db")
    await db.init()
    try:
        bot = AsyncMock()
        sleep_calls: list[float] = []

        async def fake_sleep(sec: float) -> None:
            sleep_calls.append(sec)

        dummy_method = CreateNewStickerSet(
            user_id=101,
            name="x_by_mybot",
            title="X",
            stickers=[],
        )
        bot.upload_sticker_file.side_effect = TelegramRetryAfter(
            dummy_method, "Too Many Requests", retry_after=1
        )

        service = TelegramPackService(bot, db, "MyBot", max_retries=3, sleep_fn=fake_sleep)
        f1 = tmp_path / "e1.webm"
        f1.write_bytes(b"webm1")

        with pytest.raises(PackServiceError):
            await service.create_pack(
                user_id=101,
                title="X",
                first_sticker=StickerUploadSpec(file_path=f1, sticker_format="video", emoji="😀"),
            )
        assert len(sleep_calls) == 3
        assert bot.upload_sticker_file.await_count == 4
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_name_occupied_auto_retries_with_random_suffix(tmp_path: Path) -> None:
    db = Database(tmp_path / "test_occ.db")
    await db.init()
    try:
        bot = AsyncMock()
        dummy_method = CreateNewStickerSet(
            user_id=101,
            name="dup_by_mybot",
            title="Dup",
            stickers=[],
        )
        bot.upload_sticker_file.return_value = SimpleNamespace(file_id="f_id")
        bot.create_new_sticker_set.side_effect = [
            TelegramBadRequest(dummy_method, "Bad Request: STICKERSET_NAME_OCCUPIED"),
            True,
        ]

        service = TelegramPackService(bot, db, "MyBot")
        f1 = tmp_path / "e1.webm"
        f1.write_bytes(b"webm1")

        pack, _ = await service.create_pack(
            user_id=101,
            title="Dup",
            first_sticker=StickerUploadSpec(file_path=f1, sticker_format="video", emoji="😀"),
        )
        assert pack.short_name != "dup_by_mybot"
        assert re.match(r"^dup_[a-z0-9]{4}_by_mybot$", pack.short_name)
    finally:
        await db.close()


def test_exporter_create_pack_zip(tmp_path: Path) -> None:
    import json
    import zipfile

    from bot.services.exporter import create_pack_zip

    f1 = tmp_path / "a.webm"
    f2 = tmp_path / "b.webp"
    f1.write_bytes(b"webm_data")
    f2.write_bytes(b"webp_data")

    zip_path = create_pack_zip(
        tmp_path / "backup.zip",
        short_name="demo_by_mybot",
        title="Demo Pack",
        specs=[
            StickerUploadSpec(file_path=f1, sticker_format="video", emoji="😀"),
            StickerUploadSpec(file_path=f2, sticker_format="static", emoji="🔥"),
        ],
    )
    assert zip_path.is_file()
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        assert "manifest.json" in names
        assert "emojis/001.webm" in names
        assert "emojis/002.webp" in names
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        assert manifest["name"] == "demo_by_mybot"
        assert manifest["emojis"] == ["😀", "🔥"]
        assert manifest["files"] == ["emojis/001.webm", "emojis/002.webp"]


@pytest.mark.asyncio
async def test_add_batch_zero_uploaded_raises_error(tmp_path: Path) -> None:
    db = Database(tmp_path / "test_zero.db")
    await db.init()
    try:
        bot = AsyncMock()
        dummy_method = CreateNewStickerSet(
            user_id=101,
            name="z_by_mybot",
            title="Z",
            stickers=[],
        )
        bot.upload_sticker_file.return_value = SimpleNamespace(file_id="f_up")
        bot.create_new_sticker_set.return_value = True
        bot.get_sticker_set.return_value = SimpleNamespace(
            name="z_by_mybot",
            title="Z",
            stickers=[
                SimpleNamespace(custom_emoji_id="ce_1", emoji="😀", file_id="f1", is_video=True, is_animated=False)
            ],
        )

        service = TelegramPackService(bot, db, "MyBot")
        f1 = tmp_path / "e1.webm"
        f1.write_bytes(b"webm1")
        await service.create_pack(
            user_id=101,
            title="Z",
            first_sticker=StickerUploadSpec(file_path=f1, sticker_format="video", emoji="😀"),
        )

        bot.add_sticker_to_set.side_effect = TelegramBadRequest(
            dummy_method, "Bad Request: STICKER_VIDEO_LONG"
        )
        with pytest.raises(PackServiceError) as exc_info:
            await service.add_batch_to_pack(
                user_id=101,
                short_name="z_by_mybot",
                items=[StickerUploadSpec(file_path=f1, sticker_format="video", emoji="🔥")],
            )
        assert "STICKER_VIDEO_LONG" in exc_info.value.user_message
    finally:
        await db.close()
