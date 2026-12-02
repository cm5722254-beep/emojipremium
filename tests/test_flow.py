"""End-to-end integration tests with a fake aiogram BaseSession."""

from __future__ import annotations

import asyncio
import datetime
import io
import json
import logging
import zipfile
from pathlib import Path
from typing import Any, AsyncGenerator

import pytest
from aiogram import Bot
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.base import BaseSession
from aiogram.enums import ParseMode
from aiogram.methods import (
    AddStickerToSet,
    AnswerCallbackQuery,
    CreateNewStickerSet,
    DeleteStickerSet,
    EditMessageText,
    GetFile,
    GetForumTopicIconStickers,
    GetMe,
    GetStickerSet,
    SendDocument,
    SendMessage,
    TelegramMethod,
    UploadStickerFile,
)
from aiogram.types import (
    Animation,
    CallbackQuery,
    Chat,
    File,
    Message,
    MessageEntity,
    PhotoSize,
    Sticker,
    StickerSet,
    Update,
    User,
)
from PIL import Image

from bot.__main__ import StartupContext, build_dispatcher
from bot.config import Settings, resolve_binary
from bot.db import Database
from bot.logging_setup import SecretRedactionFilter


class FakeTelegramSession(BaseSession):
    """In-memory Telegram Bot API session capturing all outgoing bot calls and serving test media."""

    def __init__(self, bot_id: int = 999000, bot_username: str = "TestEmojiBot") -> None:
        super().__init__()
        self.bot_id = bot_id
        self.bot_username = bot_username
        self.calls: list[TelegramMethod[Any]] = []
        self.sent_messages: list[SendMessage] = []
        self.edited_messages: list[EditMessageText] = []
        self.sent_documents: list[tuple[SendDocument, bytes]] = []
        self.file_blobs: dict[str, bytes] = {}
        self.created_sets: dict[str, dict[str, Any]] = {}
        self._msg_seq = 100
        self._file_seq = 0
        self.raise_on_next_send = False
        self.bad_request_count = 0

    def register_media(self, file_id: str, file_path: str, data: bytes) -> None:
        self.file_blobs[file_id] = data
        self.file_blobs[file_path] = data

    async def close(self) -> None:
        return None

    def _next_msg(self, chat_id: int, text: str = "") -> Message:
        self._msg_seq += 1
        return Message(
            message_id=self._msg_seq,
            date=datetime.datetime.now(datetime.timezone.utc),
            chat=Chat(id=chat_id, type="private"),
            from_user=User(
                id=self.bot_id,
                is_bot=True,
                first_name="TestBot",
                username=self.bot_username,
            ),
            text=text,
        )

    async def make_request(
        self,
        bot: Bot,
        method: TelegramMethod[Any],
        timeout: int | None = None,
    ) -> Any:
        self.calls.append(method)

        if isinstance(method, GetMe):
            return User(
                id=self.bot_id,
                is_bot=True,
                first_name="TestBot",
                username=self.bot_username,
            ).as_(bot)

        if isinstance(method, SendMessage):
            if self.raise_on_next_send:
                self.raise_on_next_send = False
                raise RuntimeError(f"Simulated crash with secret {bot.token}")
            if self.bad_request_count > 0:
                self.bad_request_count -= 1
                from aiogram.exceptions import TelegramBadRequest

                raise TelegramBadRequest(method, "Bad Request: BUTTON_ICON_INVALID")
            self.sent_messages.append(method)
            return self._next_msg(int(method.chat_id), method.text).as_(bot)

        if isinstance(method, EditMessageText):
            self.edited_messages.append(method)
            return self._next_msg(int(method.chat_id or 1), method.text).as_(bot)

        if isinstance(method, SendDocument):
            doc = method.document
            raw_bytes = b""
            if hasattr(doc, "path"):
                raw_bytes = Path(doc.path).read_bytes()
            elif hasattr(doc, "data"):
                raw_bytes = bytes(doc.data)
            self.sent_documents.append((method, raw_bytes))
            return self._next_msg(int(method.chat_id), method.caption or "").as_(bot)

        if isinstance(method, GetFile):
            file_id = method.file_id
            return File(
                file_id=file_id,
                file_unique_id=f"uniq_{file_id}",
                file_path=f"files/{file_id}",
            ).as_(bot)

        if isinstance(method, UploadStickerFile):
            self._file_seq += 1
            fid = f"uploaded_{self._file_seq}"
            return File(file_id=fid, file_unique_id=f"u_{fid}").as_(bot)

        if isinstance(method, CreateNewStickerSet):
            stickers = [
                Sticker(
                    file_id=str(s.sticker),
                    file_unique_id=f"su_{idx}",
                    type="custom_emoji",
                    width=100,
                    height=100,
                    is_animated=(s.format == "animated"),
                    is_video=(s.format == "video"),
                    emoji=s.emoji_list[0] if s.emoji_list else "😀",
                    custom_emoji_id=f"ce_{method.name}_{idx}",
                )
                for idx, s in enumerate(method.stickers, start=1)
            ]
            self.created_sets[method.name] = {
                "title": method.title,
                "sticker_type": method.sticker_type,
                "stickers": stickers,
            }
            return True

        if isinstance(method, AddStickerToSet):
            entry = self.created_sets[method.name]
            idx = len(entry["stickers"]) + 1
            s = method.sticker
            entry["stickers"].append(
                Sticker(
                    file_id=str(s.sticker),
                    file_unique_id=f"su_{idx}",
                    type="custom_emoji",
                    width=100,
                    height=100,
                    is_animated=(s.format == "animated"),
                    is_video=(s.format == "video"),
                    emoji=s.emoji_list[0] if s.emoji_list else "😀",
                    custom_emoji_id=f"ce_{method.name}_{idx}",
                )
            )
            return True

        if isinstance(method, GetStickerSet):
            entry = self.created_sets[method.name]
            return StickerSet(
                name=method.name,
                title=entry["title"],
                sticker_type=entry["sticker_type"],
                stickers=entry["stickers"],
            ).as_(bot)

        if isinstance(method, DeleteStickerSet):
            self.created_sets.pop(method.name, None)
            return True

        if isinstance(method, GetForumTopicIconStickers):
            return [
                Sticker(
                    file_id=f"ft_{i}",
                    file_unique_id=f"uft_{i}",
                    type="custom_emoji",
                    width=100,
                    height=100,
                    is_animated=True,
                    is_video=False,
                    emoji=em,
                    custom_emoji_id=f"54000000000000000{i}",
                ).as_(bot)
                for i, em in enumerate(("🔥", "✨", "🎉", "💎"), start=1)
            ]

        if isinstance(method, AnswerCallbackQuery):
            return True

        return True

    async def stream_content(
        self,
        url: str,
        headers: dict[str, Any] | None = None,
        timeout: int = 30,
        chunk_size: int = 65536,
        raise_for_status: bool = True,
    ) -> AsyncGenerator[bytes, None]:
        for key, blob in self.file_blobs.items():
            if key in url:
                yield blob
                return
        raise FileNotFoundError(f"No mock media registered for {url}")


async def _make_sample_gif(path: Path) -> bytes:
    ffmpeg = resolve_binary("", "ffmpeg")
    assert ffmpeg
    proc = await asyncio.create_subprocess_exec(
        ffmpeg,
        "-y",
        "-f",
        "lavfi",
        "-i",
        "testsrc=duration=1.2:size=120x80:rate=15",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, err = await proc.communicate()
    assert proc.returncode == 0, err.decode("utf-8", errors="replace")
    return path.read_bytes()


def _make_sample_png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (180, 120), (255, 120, 0, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _msg_update(update_id: int, user_id: int, **msg_kwargs: Any) -> Update:
    user = User(id=user_id, is_bot=False, first_name="Sokha", username="sokha")
    chat = Chat(id=user_id, type="private")
    msg = Message(
        message_id=update_id + 1000,
        date=datetime.datetime.now(datetime.timezone.utc),
        chat=chat,
        from_user=user,
        **msg_kwargs,
    )
    return Update(update_id=update_id, message=msg)


def _cb_update(update_id: int, user_id: int, data: str) -> Update:
    user = User(id=user_id, is_bot=False, first_name="Sokha", username="sokha")
    chat = Chat(id=user_id, type="private")
    msg = Message(
        message_id=update_id + 500,
        date=datetime.datetime.now(datetime.timezone.utc),
        chat=chat,
        from_user=User(id=999000, is_bot=True, first_name="Bot", username="TestEmojiBot"),
        text="prompt",
    )
    cb = CallbackQuery(
        id=f"cb_{update_id}",
        from_user=user,
        chat_instance="ci_1",
        message=msg,
        data=data,
    )
    return Update(update_id=update_id, callback_query=cb)


@pytest.mark.asyncio
async def test_full_newpack_media_done_flow(tmp_path: Path) -> None:
    ffmpeg = resolve_binary("", "ffmpeg")
    ffprobe = resolve_binary("", "ffprobe", sibling_of=ffmpeg)
    assert ffmpeg and ffprobe

    settings = Settings(
        BOT_TOKEN="123456789:FakeIntegrationTokenABCDEF12345",
        DATA_DIR=tmp_path / "data",
        ADMIN_IDS="777",
        RATE_LIMIT_PER_MIN=20,
    )
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.temp_dir.mkdir(parents=True, exist_ok=True)

    db = Database(settings.db_path)
    await db.init()

    session = FakeTelegramSession(bot_username="TestEmojiBot")
    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    ctx = StartupContext(
        settings=settings,
        bot=bot,
        bot_username="TestEmojiBot",
        bot_id=999000,
        ffmpeg_bin=ffmpeg,
        ffprobe_bin=ffprobe,
        db=db,
    )
    dp = build_dispatcher(ctx, album_wait_sec=0.05)

    try:
        gif_bytes = await _make_sample_gif(tmp_path / "sample.gif")
        png_bytes = _make_sample_png_bytes()
        session.register_media("gif_1", "files/gif_1", gif_bytes)
        session.register_media("png_1", "files/png_1", png_bytes)

        uid = 5001

        # 1. /start
        await dp.feed_update(bot, _msg_update(1, uid, text="/start"))
        assert any("Custom Emoji Pack" in m.text for m in session.sent_messages)

        # 2. /newpack -> title
        await dp.feed_update(bot, _msg_update(2, uid, text="/newpack"))
        await dp.feed_update(bot, _msg_update(3, uid, text="Khmer Memes"))
        assert any("Khmer Memes" in m.text for m in session.sent_messages)

        # 3. Send GIF animation -> converts to WEBM -> asks emoji -> user sends 🔥
        await dp.feed_update(
            bot,
            _msg_update(
                4,
                uid,
                animation=Animation(
                    file_id="gif_1",
                    file_unique_id="ugif_1",
                    width=120,
                    height=80,
                    duration=1,
                    file_name="dance.gif",
                    mime_type="image/gif",
                    file_size=len(gif_bytes),
                ),
            ),
        )
        assert any("100x100" in m.text for m in session.edited_messages)
        await dp.feed_update(bot, _msg_update(5, uid, text="🔥"))

        # 4. Send Photo -> converts to static WEBP -> click default 😀 callback
        await dp.feed_update(
            bot,
            _msg_update(
                6,
                uid,
                photo=[
                    PhotoSize(
                        file_id="png_1",
                        file_unique_id="upng_1",
                        width=180,
                        height=120,
                        file_size=len(png_bytes),
                    )
                ],
            ),
        )
        await dp.feed_update(bot, _cb_update(7, uid, "emoji:default"))

        # 5. /done -> creates pack, sends t.me/addemoji link, sends ZIP, sends preview, cleans temp
        await dp.feed_update(bot, _msg_update(8, uid, text="/done"))

        assert len(session.created_sets) == 1
        pack_name = next(iter(session.created_sets.keys()))
        assert pack_name == "khmer_memes_by_testemojibot"
        created = session.created_sets[pack_name]
        assert created["sticker_type"] == "custom_emoji"
        assert len(created["stickers"]) == 2
        assert created["stickers"][0].is_video is True
        assert created["stickers"][0].emoji == "🔥"
        assert created["stickers"][1].is_video is False
        assert created["stickers"][1].emoji == "😀"

        # Share link sent
        assert any(
            f"https://t.me/addemoji/{pack_name}" in m.text for m in session.edited_messages
        )

        # ZIP sent with manifest.json + converted files
        assert len(session.sent_documents) == 1
        _, zip_bytes = session.sent_documents[0]
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = set(zf.namelist())
            assert "manifest.json" in names
            assert "emojis/001.webm" in names
            assert "emojis/002.webp" in names
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            assert manifest["name"] == pack_name
            assert manifest["emojis"] == ["🔥", "😀"]

        # Preview message with custom_emoji entities sent (header 👀 + 2 created emojis)
        preview_msgs = [
            m
            for m in session.sent_messages
            if m.entities and any(e.type == "custom_emoji" for e in m.entities)
        ]
        assert len(preview_msgs) == 1
        assert len(preview_msgs[0].entities or []) == 3

        # Temp directory cleaned up after /done
        user_tmp = settings.temp_dir / f"user_{uid}"
        assert not user_tmp.exists()

        # 6. /stats admin vs non-admin
        await dp.feed_update(bot, _msg_update(9, uid, text="/stats"))
        assert any("Admin" in m.text for m in session.sent_messages)

        await dp.feed_update(bot, _msg_update(10, 777, text="/stats"))
        assert any("Pack សរុប" in m.text and "1" in m.text for m in session.sent_messages)

        # 7. /lang switch to English & /mypacks & addto flow & /delete confirmation
        await dp.feed_update(bot, _cb_update(11, uid, "lang:en"))
        await dp.feed_update(bot, _msg_update(12, uid, text="/mypacks"))
        assert any("Your Packs" in m.text for m in session.sent_messages)

        # 7b. Click 'Add' inline button on pack -> upload 3rd emoji -> /done -> verify sync & preview
        session.sent_messages.clear()
        session.edited_messages.clear()
        await dp.feed_update(bot, _cb_update(13, uid, f"pack:add:{pack_name}"))
        assert any("Adding emojis" in m.text for m in session.sent_messages)

        await dp.feed_update(
            bot,
            _msg_update(
                14,
                uid,
                photo=[
                    PhotoSize(
                        file_id="png_1",
                        file_unique_id="upng_2",
                        width=180,
                        height=120,
                        file_size=len(png_bytes),
                    )
                ],
            ),
        )
        await dp.feed_update(bot, _cb_update(15, uid, "emoji:default"))
        await dp.feed_update(bot, _msg_update(16, uid, text="/done"))

        assert len(session.created_sets[pack_name]["stickers"]) == 3
        pack_rec = await db.get_pack_by_short_name(pack_name, user_id=uid)
        assert pack_rec is not None and pack_rec.sticker_count == 3
        db_items = await db.get_pack_items(pack_rec.id)
        assert len(db_items) == 3 and all(it.custom_emoji_id for it in db_items)

        # Verify stale link preview disabled & open button shows (3/200)
        updated_edits = [
            e for e in session.edited_messages if "Emojis Added to Pack" in e.text
        ]
        assert len(updated_edits) == 1
        assert updated_edits[0].link_preview_options.is_disabled is True
        assert "(3/200)" in updated_edits[0].reply_markup.inline_keyboard[0][0].text

        # Preview contains header 👀 + all 3 emojis in the pack (4 entities)
        add_previews = [
            m
            for m in session.sent_messages
            if m.entities and any(e.type == "custom_emoji" for e in m.entities)
        ]
        assert len(add_previews) == 1
        assert len(add_previews[0].entities or []) == 4

        await dp.feed_update(bot, _cb_update(17, uid, f"pack:del_yes:{pack_name}"))
        assert pack_name not in session.created_sets
    finally:
        await db.close()
        await bot.session.close()


@pytest.mark.asyncio
async def test_album_split_unknown_and_error_redaction(tmp_path: Path, caplog) -> None:
    ffmpeg = resolve_binary("", "ffmpeg")
    ffprobe = resolve_binary("", "ffprobe", sibling_of=ffmpeg)
    assert ffmpeg and ffprobe

    settings = Settings(
        BOT_TOKEN="123456789:SuperSecretBotTokenDoNotLog12345",
        DATA_DIR=tmp_path / "data",
        RATE_LIMIT_PER_MIN=20,
    )
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.temp_dir.mkdir(parents=True, exist_ok=True)

    db = Database(settings.db_path)
    await db.init()

    session = FakeTelegramSession(bot_username="AlbumBot")
    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    ctx = StartupContext(
        settings=settings,
        bot=bot,
        bot_username="AlbumBot",
        bot_id=999000,
        ffmpeg_bin=ffmpeg,
        ffprobe_bin=ffprobe,
        db=db,
    )
    dp = build_dispatcher(ctx, album_wait_sec=0.05)

    root_logger = logging.getLogger()
    redactor = SecretRedactionFilter(secret=settings.bot_token)
    caplog.handler.addFilter(redactor)

    try:
        png_bytes = _make_sample_png_bytes()
        session.register_media("alb_1", "files/alb_1", png_bytes)
        session.register_media("alb_2", "files/alb_2", png_bytes)
        session.register_media("split_img", "files/split_img", png_bytes)

        uid = 6002
        await dp.feed_update(bot, _msg_update(1, uid, text="/newpack"))
        await dp.feed_update(bot, _msg_update(2, uid, text="Album Pack"))

        # Send 2-item album
        await dp.feed_update(
            bot,
            _msg_update(
                3,
                uid,
                media_group_id="grp_1",
                caption="🎉",
                photo=[PhotoSize(file_id="alb_1", file_unique_id="ua1", width=180, height=120)],
            ),
        )
        await dp.feed_update(
            bot,
            _msg_update(
                4,
                uid,
                media_group_id="grp_1",
                photo=[PhotoSize(file_id="alb_2", file_unique_id="ua2", width=180, height=120)],
            ),
        )

        # Enable /split 2x2 and send a photo -> adds 4 tiles
        await dp.feed_update(bot, _msg_update(5, uid, text="/split 2x2"))
        await dp.feed_update(
            bot,
            _msg_update(
                6,
                uid,
                photo=[PhotoSize(file_id="split_img", file_unique_id="us1", width=180, height=120)],
            ),
        )

        # Send /done right away (album_collector.flush_user ensures album finished)
        await dp.feed_update(bot, _msg_update(7, uid, text="/done"))

        pack_name = next(iter(session.created_sets.keys()))
        assert len(session.created_sets[pack_name]["stickers"]) == 6

        # Unknown message outside pack state should not crash
        await dp.feed_update(bot, _msg_update(8, uid, text="random unknown chat"))

        # Trigger global error handler and verify no secret leaks in logs
        with caplog.at_level(logging.ERROR, logger="bot"):
            session.raise_on_next_send = True
            await dp.feed_update(bot, _msg_update(9, uid, text="/start"))

        assert settings.bot_token not in caplog.text
        assert any("បច្ចេកទេស" in m.text for m in session.sent_messages)
        root_logger.info("Checked log redaction safely")
    finally:
        caplog.handler.removeFilter(redactor)
        await db.close()
        await bot.session.close()


@pytest.mark.asyncio
async def test_rate_limit_oversize_and_tgs_passthrough(tmp_path: Path) -> None:
    import gzip

    ffmpeg = resolve_binary("", "ffmpeg")
    ffprobe = resolve_binary("", "ffprobe", sibling_of=ffmpeg)
    assert ffmpeg and ffprobe

    settings = Settings(
        BOT_TOKEN="123456789:FakeRateLimitTokenABCDEF123456",
        DATA_DIR=tmp_path / "data",
        MAX_FILE_MB=1,
        RATE_LIMIT_PER_MIN=2,
    )
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.temp_dir.mkdir(parents=True, exist_ok=True)

    db = Database(settings.db_path)
    await db.init()
    session = FakeTelegramSession(bot_username="RateBot")
    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    ctx = StartupContext(
        settings=settings,
        bot=bot,
        bot_username="RateBot",
        bot_id=999000,
        ffmpeg_bin=ffmpeg,
        ffprobe_bin=ffprobe,
        db=db,
    )
    dp = build_dispatcher(ctx, album_wait_sec=0.05)

    try:
        tgs_bytes = gzip.compress(
            json.dumps({"v": "5.7.4", "fr": 60, "ip": 0, "op": 60, "w": 512, "h": 512, "layers": []}).encode("utf-8")
        )
        session.register_media("tgs_1", "files/tgs_1", tgs_bytes)

        uid = 7003
        await dp.feed_update(bot, _msg_update(1, uid, text="/newpack"))
        await dp.feed_update(bot, _msg_update(2, uid, text="TGS Pack"))

        # 1. Oversized photo (>1 MB limit) rejected before download
        await dp.feed_update(
            bot,
            _msg_update(
                3,
                uid,
                photo=[PhotoSize(file_id="big", file_unique_id="ubig", width=500, height=500, file_size=2 * 1024 * 1024)],
            ),
        )
        assert any("ធំពេក" in m.text for m in session.sent_messages)

        # 2. Valid .tgs animated sticker passes through directly
        await dp.feed_update(
            bot,
            _msg_update(
                4,
                uid,
                sticker=Sticker(
                    file_id="tgs_1",
                    file_unique_id="utgs_1",
                    type="regular",
                    width=512,
                    height=512,
                    is_animated=True,
                    is_video=False,
                    file_size=len(tgs_bytes),
                ),
            ),
        )
        assert any(".tgs" in m.text for m in session.edited_messages)

        # 3. Third media in 1 minute hits RATE_LIMIT_PER_MIN=2
        await dp.feed_update(
            bot,
            _msg_update(
                5,
                uid,
                photo=[PhotoSize(file_id="tgs_1", file_unique_id="up2", width=100, height=100, file_size=100)],
            ),
        )
        assert any("លឿនពេក" in m.text for m in session.sent_messages)
    finally:
        await db.close()
        await bot.session.close()


@pytest.mark.asyncio
async def test_emojiid_and_custom_start_premium_flow(tmp_path: Path) -> None:
    ffmpeg = resolve_binary("", "ffmpeg")
    ffprobe = resolve_binary("", "ffprobe", sibling_of=ffmpeg)
    assert ffmpeg and ffprobe

    settings = Settings(
        BOT_TOKEN="123456789:FakeCustomStartTokenABCDEF1234",
        DATA_DIR=tmp_path / "data",
        ADMIN_IDS="9001",
    )
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.temp_dir.mkdir(parents=True, exist_ok=True)

    db = Database(settings.db_path)
    await db.init()
    session = FakeTelegramSession(bot_username="StartBot")
    session.created_sets["cool_pack"] = {
        "title": "Cool Pack",
        "sticker_type": "custom_emoji",
        "stickers": [
            Sticker(
                file_id="s1",
                file_unique_id="us1",
                type="custom_emoji",
                width=100,
                height=100,
                is_animated=False,
                is_video=True,
                emoji="😎",
                custom_emoji_id="777111222333",
            )
        ],
    }

    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    ctx = StartupContext(
        settings=settings,
        bot=bot,
        bot_username="StartBot",
        bot_id=999000,
        ffmpeg_bin=ffmpeg,
        ffprobe_bin=ffprobe,
        db=db,
    )
    dp = build_dispatcher(ctx, album_wait_sec=0.05)

    try:
        admin_id = 9001
        guest_id = 9002

        # 0. Fresh /start uses curated Premium custom emojis on text, inline buttons, and reply keyboard
        await dp.feed_update(bot, _msg_update(0, guest_id, text="/start"))
        welcome_msg = session.sent_messages[-2]
        menu_msg = session.sent_messages[-1]
        assert "<tg-emoji emoji-id=" in welcome_msg.text
        assert welcome_msg.reply_markup.inline_keyboard[0][0].icon_custom_emoji_id is not None
        assert menu_msg.reply_markup.keyboard[0][0].icon_custom_emoji_id is not None

        # 1. Idle custom emoji sent directly -> bot extracts custom_emoji_id
        await dp.feed_update(
            bot,
            _msg_update(
                1,
                admin_id,
                text="🔥😎",
                entities=[
                    MessageEntity(type="custom_emoji", offset=0, length=2, custom_emoji_id="111222333444"),
                    MessageEntity(type="custom_emoji", offset=2, length=2, custom_emoji_id="555666777888"),
                ],
            ),
        )
        assert any("111222333444" in m.text and "555666777888" in m.text for m in session.sent_messages)

        # 2. Idle t.me/addemoji/cool_pack link -> fetches pack custom_emoji_ids
        await dp.feed_update(bot, _msg_update(2, admin_id, text="https://t.me/addemoji/cool_pack"))
        assert any("777111222333" in m.text for m in session.sent_messages)

        # 3. Non-admin cannot access /setstart
        await dp.feed_update(bot, _msg_update(3, guest_id, text="/setstart"))
        assert any("Admin" in m.text for m in session.sent_messages)

        # 4. Admin opens /setstart -> chooses custom_msg -> sends welcome with Premium Emoji
        await dp.feed_update(bot, _msg_update(4, admin_id, text="/setstart"))
        await dp.feed_update(bot, _cb_update(5, admin_id, "setstart:custom_msg"))
        await dp.feed_update(
            bot,
            _msg_update(
                6,
                admin_id,
                text="🔥 សួស្តី {name}!",
                entities=[
                    MessageEntity(type="custom_emoji", offset=0, length=2, custom_emoji_id="999888777666"),
                ],
            ),
        )

        # Verify /start renders <tg-emoji> and sets icon_custom_emoji_id on both inline & reply buttons
        session.sent_messages.clear()
        await dp.feed_update(bot, _msg_update(7, guest_id, text="/start"))
        start_msg = session.sent_messages[-2]
        kb_msg = session.sent_messages[-1]
        assert '<tg-emoji emoji-id="999888777666">🔥</tg-emoji>' in start_msg.text
        assert "Sokha" in start_msg.text
        assert start_msg.reply_markup.inline_keyboard[0][0].icon_custom_emoji_id == "999888777666"
        assert kb_msg.reply_markup.keyboard[0][0].icon_custom_emoji_id == "999888777666"

        # 5a. If Telegram rejects button icons, stage-2 sends custom <tg-emoji> text without inline icons
        session.sent_messages.clear()
        session.bad_request_count = 1
        await dp.feed_update(bot, _msg_update(8, guest_id, text="/start"))
        assert any('<tg-emoji emoji-id="999888777666">' in m.text for m in session.sent_messages)

        # 5b. If both buttons and <tg-emoji> fail, stage-3 falls back to plain default /start
        session.sent_messages.clear()
        session.bad_request_count = 2
        await dp.feed_update(bot, _msg_update(9, guest_id, text="/start"))
        assert any("Custom Emoji Pack" in m.text for m in session.sent_messages)

        # 6. Admin applies Telegram forum topic animated icons
        await dp.feed_update(bot, _cb_update(10, admin_id, "setstart:use_forum"))
        cfg = await db.get_json_setting("start_config")
        assert cfg is not None and len(cfg["button_icons"]) == 4

        # 7. /nobg command toggles background mode cleanly
        await dp.feed_update(bot, _msg_update(11, guest_id, text="/nobg off"))
        assert await db.get_setting(f"nobg_{guest_id}") == "off"
        await dp.feed_update(bot, _msg_update(12, guest_id, text="/nobg auto"))
        assert await db.get_setting(f"nobg_{guest_id}") == "auto"
    finally:
        await db.close()
        await bot.session.close()
