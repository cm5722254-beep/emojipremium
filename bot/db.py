"""Async SQLite persistence layer using aiosqlite."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(slots=True)
class PackRecord:
    id: int
    user_id: int
    short_name: str
    title: str
    sticker_count: int
    created_at: str
    updated_at: str


@dataclass(slots=True)
class PackItemRecord:
    id: int
    pack_id: int
    file_id: str | None
    custom_emoji_id: str | None
    emoji: str
    format: str
    filename: str
    created_at: str


class Database:
    """Async SQLite repository for users, packs, items, and usage metrics."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def init(self) -> None:
        """Open connection and create tables/indexes if missing."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA foreign_keys = ON")
        await self._conn.execute("PRAGMA journal_mode = WAL")
        await self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                first_name TEXT,
                lang TEXT NOT NULL DEFAULT 'km',
                created_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS packs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                short_name TEXT NOT NULL UNIQUE,
                title TEXT NOT NULL,
                sticker_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_packs_user_id ON packs(user_id);

            CREATE TABLE IF NOT EXISTS pack_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pack_id INTEGER NOT NULL REFERENCES packs(id) ON DELETE CASCADE,
                file_id TEXT,
                custom_emoji_id TEXT,
                emoji TEXT NOT NULL,
                format TEXT NOT NULL,
                filename TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_pack_items_pack_id ON pack_items(pack_id);

            CREATE TABLE IF NOT EXISTS usage_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS bot_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not initialized")
        return self._conn

    async def upsert_user(
        self,
        user_id: int,
        username: str | None = None,
        first_name: str | None = None,
    ) -> str:
        """Create or update user record and return their active language."""
        now = _utcnow_iso()
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, lang, created_at, last_seen_at)
            VALUES (?, ?, ?, 'km', ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                first_name = excluded.first_name,
                last_seen_at = excluded.last_seen_at
            """,
            (user_id, username, first_name, now, now),
        )
        await self.conn.commit()
        return await self.get_user_lang(user_id)

    async def get_user_lang(self, user_id: int) -> str:
        async with self.conn.execute(
            "SELECT lang FROM users WHERE user_id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
            return str(row["lang"]) if row else "km"

    async def set_user_lang(self, user_id: int, lang: str) -> None:
        now = _utcnow_iso()
        await self.conn.execute(
            """
            INSERT INTO users (user_id, lang, created_at, last_seen_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                lang = excluded.lang,
                last_seen_at = excluded.last_seen_at
            """,
            (user_id, lang, now, now),
        )
        await self.conn.commit()

    async def create_pack(
        self,
        user_id: int,
        short_name: str,
        title: str,
        items: list[dict[str, Any]],
    ) -> PackRecord:
        now = _utcnow_iso()
        cur = await self.conn.execute(
            """
            INSERT INTO packs (user_id, short_name, title, sticker_count, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, short_name, title, len(items), now, now),
        )
        pack_id = cur.lastrowid
        assert pack_id is not None
        for item in items:
            await self.conn.execute(
                """
                INSERT INTO pack_items (pack_id, file_id, custom_emoji_id, emoji, format, filename, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pack_id,
                    item.get("file_id"),
                    item.get("custom_emoji_id"),
                    item["emoji"],
                    item["format"],
                    item["filename"],
                    now,
                ),
            )
        await self.conn.commit()
        return PackRecord(
            id=pack_id,
            user_id=user_id,
            short_name=short_name,
            title=title,
            sticker_count=len(items),
            created_at=now,
            updated_at=now,
        )

    async def add_pack_items(
        self,
        pack_id: int,
        items: list[dict[str, Any]],
        new_total: int | None = None,
    ) -> None:
        now = _utcnow_iso()
        for item in items:
            await self.conn.execute(
                """
                INSERT INTO pack_items (pack_id, file_id, custom_emoji_id, emoji, format, filename, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pack_id,
                    item.get("file_id"),
                    item.get("custom_emoji_id"),
                    item["emoji"],
                    item["format"],
                    item["filename"],
                    now,
                ),
            )
        if new_total is not None:
            await self.conn.execute(
                "UPDATE packs SET sticker_count = ?, updated_at = ? WHERE id = ?",
                (new_total, now, pack_id),
            )
        else:
            await self.conn.execute(
                "UPDATE packs SET sticker_count = sticker_count + ?, updated_at = ? WHERE id = ?",
                (len(items), now, pack_id),
            )
        await self.conn.commit()

    async def list_user_packs(self, user_id: int) -> list[PackRecord]:
        async with self.conn.execute(
            "SELECT * FROM packs WHERE user_id = ? ORDER BY id DESC", (user_id,)
        ) as cur:
            rows = await cur.fetchall()
            return [
                PackRecord(
                    id=row["id"],
                    user_id=row["user_id"],
                    short_name=row["short_name"],
                    title=row["title"],
                    sticker_count=row["sticker_count"],
                    created_at=row["created_at"],
                    updated_at=row["updated_at"],
                )
                for row in rows
            ]

    async def count_user_packs(self, user_id: int) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM packs WHERE user_id = ?", (user_id,)
        ) as cur:
            row = await cur.fetchone()
            return int(row["cnt"]) if row else 0

    async def get_pack_by_short_name(
        self, short_name: str, user_id: int | None = None
    ) -> PackRecord | None:
        if user_id is not None:
            sql = "SELECT * FROM packs WHERE short_name = ? AND user_id = ?"
            params: tuple[Any, ...] = (short_name, user_id)
        else:
            sql = "SELECT * FROM packs WHERE short_name = ?"
            params = (short_name,)
        async with self.conn.execute(sql, params) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            return PackRecord(
                id=row["id"],
                user_id=row["user_id"],
                short_name=row["short_name"],
                title=row["title"],
                sticker_count=row["sticker_count"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )

    async def get_pack_items(self, pack_id: int) -> list[PackItemRecord]:
        async with self.conn.execute(
            "SELECT * FROM pack_items WHERE pack_id = ? ORDER BY id ASC", (pack_id,)
        ) as cur:
            rows = await cur.fetchall()
            return [
                PackItemRecord(
                    id=row["id"],
                    pack_id=row["pack_id"],
                    file_id=row["file_id"],
                    custom_emoji_id=row["custom_emoji_id"],
                    emoji=row["emoji"],
                    format=row["format"],
                    filename=row["filename"],
                    created_at=row["created_at"],
                )
                for row in rows
            ]

    async def delete_pack(self, short_name: str, user_id: int | None = None) -> bool:
        if user_id is not None:
            cur = await self.conn.execute(
                "DELETE FROM packs WHERE short_name = ? AND user_id = ?",
                (short_name, user_id),
            )
        else:
            cur = await self.conn.execute(
                "DELETE FROM packs WHERE short_name = ?",
                (short_name,),
            )
        await self.conn.commit()
        return cur.rowcount > 0

    async def update_pack_count(self, pack_id: int, sticker_count: int) -> None:
        await self.conn.execute(
            "UPDATE packs SET sticker_count = ?, updated_at = ? WHERE id = ?",
            (sticker_count, _utcnow_iso(), pack_id),
        )
        await self.conn.commit()

    async def sync_pack_custom_emoji_ids(
        self, pack_id: int, custom_emoji_ids: list[str | None]
    ) -> None:
        """Persist custom_emoji_id values onto pack_items in creation order."""
        async with self.conn.execute(
            "SELECT id FROM pack_items WHERE pack_id = ? ORDER BY id ASC", (pack_id,)
        ) as cur:
            rows = await cur.fetchall()
        for row, ce_id in zip(rows, custom_emoji_ids):
            if ce_id:
                await self.conn.execute(
                    "UPDATE pack_items SET custom_emoji_id = ? WHERE id = ?",
                    (ce_id, row["id"]),
                )
        await self.conn.commit()

    async def record_event(self, user_id: int, event_type: str) -> None:
        await self.conn.execute(
            "INSERT INTO usage_events (user_id, event_type, created_at) VALUES (?, ?, ?)",
            (user_id, event_type, _utcnow_iso()),
        )
        await self.conn.commit()

    async def get_stats(self) -> dict[str, int]:
        stats: dict[str, int] = {"users": 0, "packs": 0, "items": 0, "conversions": 0}
        async with self.conn.execute("SELECT COUNT(*) AS c FROM users") as cur:
            row = await cur.fetchone()
            stats["users"] = int(row["c"]) if row else 0
        async with self.conn.execute("SELECT COUNT(*) AS c FROM packs") as cur:
            row = await cur.fetchone()
            stats["packs"] = int(row["c"]) if row else 0
        async with self.conn.execute("SELECT COUNT(*) AS c FROM pack_items") as cur:
            row = await cur.fetchone()
            stats["items"] = int(row["c"]) if row else 0
        async with self.conn.execute(
            "SELECT COUNT(*) AS c FROM usage_events WHERE event_type = 'convert'"
        ) as cur:
            row = await cur.fetchone()
            stats["conversions"] = int(row["c"]) if row else 0
        return stats

    async def get_setting(self, key: str) -> str | None:
        async with self.conn.execute(
            "SELECT value FROM bot_settings WHERE key = ?", (key,)
        ) as cur:
            row = await cur.fetchone()
            return str(row["value"]) if row else None

    async def set_setting(self, key: str, value: str) -> None:
        await self.conn.execute(
            """
            INSERT INTO bot_settings (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at
            """,
            (key, value, _utcnow_iso()),
        )
        await self.conn.commit()

    async def delete_setting(self, key: str) -> bool:
        cur = await self.conn.execute("DELETE FROM bot_settings WHERE key = ?", (key,))
        await self.conn.commit()
        return cur.rowcount > 0

    async def update_pack_count(self, pack_id: int, sticker_count: int) -> None:
        await self.conn.execute(
            "UPDATE packs SET sticker_count = ?, updated_at = ? WHERE id = ?",
            (sticker_count, _utcnow_iso(), pack_id),
        )
        await self.conn.commit()

    async def sync_pack_custom_emoji_ids(
        self, pack_id: int, custom_emoji_ids: list[str | None]
    ) -> None:
        """Persist custom_emoji_id values onto pack_items in creation order."""
        async with self.conn.execute(
            "SELECT id FROM pack_items WHERE pack_id = ? ORDER BY id ASC", (pack_id,)
        ) as cur:
            rows = await cur.fetchall()
        for row, ce_id in zip(rows, custom_emoji_ids):
            if ce_id:
                await self.conn.execute(
                    "UPDATE pack_items SET custom_emoji_id = ? WHERE id = ?",
                    (ce_id, row["id"]),
                )
        await self.conn.commit()

    async def get_json_setting(self, key: str) -> dict[str, Any] | None:
        raw = await self.get_setting(key)
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None

    async def set_json_setting(self, key: str, data: dict[str, Any]) -> None:
        await self.set_setting(key, json.dumps(data, ensure_ascii=False))
