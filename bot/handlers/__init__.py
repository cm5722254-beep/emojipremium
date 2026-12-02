"""Router registration for all Telegram bot handlers."""

from __future__ import annotations

from aiogram import Dispatcher, Router

from bot.handlers import admin, media, packs, start


def create_root_router() -> Router:
    """Create and assemble a fresh root router in deterministic priority order."""
    router = Router(name="root")
    # Order matters: specific commands/states first, generic fallbacks last
    router.include_router(start.create_router())
    router.include_router(packs.create_router())
    router.include_router(media.create_router())
    router.include_router(admin.create_router())
    return router


def register_routers(dp: Dispatcher) -> None:
    """Attach application routers to the dispatcher."""
    dp.include_router(create_root_router())
