"""Entry point and startup self-check for the Telegram Custom Emoji Pack Bot."""

from __future__ import annotations

import asyncio
import logging
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import (
    TelegramAPIError,
    TelegramNetworkError,
    TelegramNotFound,
    TelegramUnauthorizedError,
)
from aiogram.fsm.storage.memory import MemoryStorage

from bot.config import Settings, load_settings
from bot.db import Database
from bot.handlers import register_routers
from bot.handlers.common import RateLimiter, UserLockRegistry
from bot.handlers.media import AlbumCollector
from bot.i18n import t
from bot.logging_setup import setup_logging
from bot.services.converter import MediaConverter


def _configure_stdio_utf8() -> None:
    """Ensure Windows consoles can output Khmer text and emojis without UnicodeEncodeError."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


class StartupError(RuntimeError):
    """Raised when a startup self-check fails with a user-facing message."""


@dataclass(slots=True)
class StartupContext:
    settings: Settings
    bot: Bot
    bot_username: str
    bot_id: int
    ffmpeg_bin: str
    ffprobe_bin: str
    db: Database


async def _run_check_cmd(executable: str, *args: str) -> tuple[int, str, str]:
    proc = await asyncio.create_subprocess_exec(
        executable,
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=15)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return 1, "", "timeout"
    return (
        proc.returncode or 0,
        stdout_b.decode("utf-8", errors="replace"),
        stderr_b.decode("utf-8", errors="replace"),
    )


async def check_ffmpeg(settings: Settings) -> tuple[str, str]:
    """Verify ffmpeg & ffprobe executables exist and ffmpeg supports libvpx-vp9."""
    ffmpeg_bin = settings.resolve_ffmpeg()
    ffprobe_bin = settings.resolve_ffprobe(ffmpeg_resolved=ffmpeg_bin)
    if not ffmpeg_bin or not ffprobe_bin:
        raise StartupError(t("startup_no_ffmpeg"))

    rc_ver, _, _ = await _run_check_cmd(ffmpeg_bin, "-version")
    rc_probe, _, _ = await _run_check_cmd(ffprobe_bin, "-version")
    if rc_ver != 0 or rc_probe != 0:
        raise StartupError(t("startup_no_ffmpeg"))

    rc_enc, enc_out, _ = await _run_check_cmd(ffmpeg_bin, "-encoders")
    if rc_enc != 0 or "libvpx-vp9" not in enc_out:
        raise StartupError(t("startup_no_vp9"))

    return ffmpeg_bin, ffprobe_bin


def cleanup_temp_dir(temp_dir: Path) -> None:
    """Remove leftover temporary session directories on startup or shutdown."""
    if not temp_dir.exists():
        return
    for child in temp_dir.iterdir():
        try:
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink(missing_ok=True)
        except OSError:
            pass


async def perform_startup_checks(settings: Settings, bot: Bot | None = None) -> StartupContext:
    """Execute ordered startup self-checks:
    1. Validate BOT_TOKEN presence & format.
    2. Call getMe to authenticate and fetch bot username.
    3. Verify ffmpeg (-version + libvpx-vp9 encoder) and ffprobe.
    4. Initialize DATA_DIR, temp dir, rotating logs, and SQLite tables.
    """
    if not settings.bot_token:
        raise StartupError(t("startup_missing_token"))
    if not settings.validate_token_format():
        raise StartupError(t("startup_invalid_token_format"))

    created_bot = bot is None
    active_bot = bot or Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    try:
        try:
            me = await active_bot.get_me()
        except (TelegramUnauthorizedError, TelegramNotFound) as exc:
            raise StartupError(t("startup_auth_failed")) from exc
        except (TelegramNetworkError, TelegramAPIError, OSError, asyncio.TimeoutError) as exc:
            raise StartupError(t("startup_network_failed", detail=str(exc))) from exc

        if not me.username:
            raise StartupError(t("startup_auth_failed"))

        ffmpeg_bin, ffprobe_bin = await check_ffmpeg(settings)

        settings.data_dir.mkdir(parents=True, exist_ok=True)
        settings.temp_dir.mkdir(parents=True, exist_ok=True)
        cleanup_temp_dir(settings.temp_dir)
        setup_logging(settings.log_dir, level=settings.log_level, bot_token=settings.bot_token)

        db = Database(settings.db_path)
        await db.init()

        return StartupContext(
            settings=settings,
            bot=active_bot,
            bot_username=me.username,
            bot_id=me.id,
            ffmpeg_bin=ffmpeg_bin,
            ffprobe_bin=ffprobe_bin,
            db=db,
        )
    except Exception:
        if created_bot:
            await active_bot.session.close()
        raise


def build_dispatcher(ctx: StartupContext, *, album_wait_sec: float = 0.5) -> Dispatcher:
    """Create Dispatcher, wire dependencies, and register routers."""
    dp = Dispatcher(storage=MemoryStorage())
    converter = MediaConverter(
        ffmpeg_bin=ctx.ffmpeg_bin,
        ffprobe_bin=ctx.ffprobe_bin,
        concurrency=ctx.settings.ffmpeg_concurrency,
        timeout_sec=ctx.settings.ffmpeg_timeout_sec,
    )
    dp.workflow_data.update(
        {
            "settings": ctx.settings,
            "db": ctx.db,
            "bot_username": ctx.bot_username,
            "ffmpeg_bin": ctx.ffmpeg_bin,
            "ffprobe_bin": ctx.ffprobe_bin,
            "converter": converter,
            "rate_limiter": RateLimiter(limit_per_min=ctx.settings.rate_limit_per_min),
            "user_locks": UserLockRegistry(),
            "album_collector": AlbumCollector(wait_sec=album_wait_sec),
        }
    )
    register_routers(dp)
    return dp


async def run_bot(settings: Settings | None = None) -> int:
    """Run startup checks, delete old webhook, and start long polling."""
    cfg = settings or load_settings()
    try:
        ctx = await perform_startup_checks(cfg)
    except StartupError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    logger = logging.getLogger("bot")
    dp = build_dispatcher(ctx)

    try:
        await ctx.bot.delete_webhook(drop_pending_updates=True)
        logger.info("✅ Bot @%s ready", ctx.bot_username)
        await dp.start_polling(
            ctx.bot,
            handle_signals=True,
            close_bot_session=False,
        )
    except (KeyboardInterrupt, asyncio.CancelledError):
        logger.info("Shutting down @%s...", ctx.bot_username)
    finally:
        cleanup_temp_dir(ctx.settings.temp_dir)
        await ctx.db.close()
        await ctx.bot.session.close()
        logger.info("Bot @%s stopped cleanly.", ctx.bot_username)

    return 0


def main() -> None:
    _configure_stdio_utf8()
    try:
        exit_code = asyncio.run(run_bot())
    except KeyboardInterrupt:
        exit_code = 0
    raise SystemExit(exit_code)


if __name__ == "__main__":
    main()
