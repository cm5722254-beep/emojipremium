"""Unit tests for startup self-check sequence and secret redaction."""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramUnauthorizedError
from aiogram.methods import GetMe
from aiogram.types import User

from bot.__main__ import StartupError, perform_startup_checks
from bot.config import Settings, resolve_binary
from bot.logging_setup import SecretRedactionFilter


@pytest.mark.asyncio
async def test_startup_rejects_missing_and_invalid_token(tmp_path: Path) -> None:
    s_empty = Settings(BOT_TOKEN="", DATA_DIR=tmp_path / "d1")
    with pytest.raises(StartupError, match="BOT_TOKEN"):
        await perform_startup_checks(s_empty)

    s_bad = Settings(BOT_TOKEN="not-a-valid-token", DATA_DIR=tmp_path / "d2")
    with pytest.raises(StartupError, match="ទ្រង់ទ្រាយ"):
        await perform_startup_checks(s_bad)


@pytest.mark.asyncio
async def test_startup_rejects_unauthorized_token(tmp_path: Path) -> None:
    settings = Settings(
        BOT_TOKEN="123456789:FakeInvalidTokenForUnitTest12345",
        DATA_DIR=tmp_path / "d3",
    )
    mock_bot = AsyncMock()
    mock_bot.get_me.side_effect = TelegramUnauthorizedError(GetMe(), "Unauthorized")

    with pytest.raises(StartupError, match="Telegram Bot API"):
        await perform_startup_checks(settings, bot=mock_bot)


@pytest.mark.asyncio
async def test_startup_checks_ffmpeg_and_creates_db(tmp_path: Path) -> None:
    ffmpeg = resolve_binary("", "ffmpeg")
    ffprobe = resolve_binary("", "ffprobe", sibling_of=ffmpeg)
    assert ffmpeg and ffprobe

    settings = Settings(
        BOT_TOKEN="123456789:ValidFormatTokenForStartupCheck123",
        DATA_DIR=tmp_path / "app_data",
        FFMPEG_PATH=ffmpeg,
        FFPROBE_PATH=ffprobe,
    )
    mock_bot = AsyncMock()
    mock_bot.get_me.return_value = User(
        id=123456,
        is_bot=True,
        first_name="Cheatz",
        username="cheatzpremuin_bot",
    )

    ctx = await perform_startup_checks(settings, bot=mock_bot)
    try:
        assert ctx.bot_username == "cheatzpremuin_bot"
        assert settings.data_dir.is_dir()
        assert settings.db_path.is_file()
    finally:
        await ctx.db.close()


def test_secret_redaction_filter() -> None:
    secret = "987654321:FakeSecretTokenUsedForRedactionUnitTest"
    f = SecretRedactionFilter(secret=secret)
    rec = logging.LogRecord(
        name="test",
        level=logging.ERROR,
        pathname=__file__,
        lineno=1,
        msg=f"Failed request to https://api.telegram.org/bot{secret}/getMe with token {secret}",
        args=(),
        exc_info=None,
    )
    f.filter(rec)
    assert secret not in rec.msg
    assert "<REDACTED_TOKEN>" in rec.msg
