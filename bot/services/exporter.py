"""ZIP backup exporter producing emoji media files + manifest.json."""

from __future__ import annotations

import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from aiogram import Bot

from bot.services.telegram_packs import StickerUploadSpec


def build_manifest(
    *,
    short_name: str,
    title: str,
    entries: list[dict[str, Any]],
) -> dict[str, Any]:
    """Construct manifest.json payload containing {name, emojis, files} and rich metadata."""
    return {
        "name": short_name,
        "title": title,
        "short_name": short_name,
        "share_url": f"https://t.me/addemoji/{short_name}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "emojis": [e["emoji"] for e in entries],
        "files": [e["file"] for e in entries],
        "items": entries,
    }


def create_pack_zip(
    output_zip: Path,
    *,
    short_name: str,
    title: str,
    specs: list[StickerUploadSpec],
) -> Path:
    """Package local converted emoji files + manifest.json into a portable ZIP archive."""
    output_zip.parent.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, Any]] = []

    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, spec in enumerate(specs, start=1):
            if not spec.file_path.is_file():
                continue
            ext = spec.file_path.suffix.lower() or ".webm"
            arc_name = f"emojis/{idx:03d}{ext}"
            zf.write(spec.file_path, arcname=arc_name)
            entries.append(
                {
                    "index": idx,
                    "file": arc_name,
                    "emoji": spec.normalized_emojis()[0],
                    "emoji_list": spec.normalized_emojis(),
                    "format": spec.sticker_format,
                }
            )

        manifest = build_manifest(short_name=short_name, title=title, entries=entries)
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    return output_zip


async def export_telegram_pack_zip(
    bot: Bot,
    short_name: str,
    work_dir: Path,
) -> Path:
    """Download all stickers of an existing Telegram pack and create a ZIP backup."""
    work_dir.mkdir(parents=True, exist_ok=True)
    sticker_set = await bot.get_sticker_set(name=short_name)
    entries: list[dict[str, Any]] = []

    output_zip = work_dir / f"{short_name}.zip"
    with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for idx, sticker in enumerate(sticker_set.stickers, start=1):
            if sticker.is_video:
                ext = ".webm"
                fmt = "video"
            elif sticker.is_animated:
                ext = ".tgs"
                fmt = "animated"
            else:
                ext = ".webp"
                fmt = "static"

            local_file = work_dir / f"{idx:03d}{ext}"
            await bot.download(sticker.file_id, destination=local_file)
            arc_name = f"emojis/{idx:03d}{ext}"
            if local_file.is_file():
                zf.write(local_file, arcname=arc_name)
                entries.append(
                    {
                        "index": idx,
                        "file": arc_name,
                        "emoji": sticker.emoji or "😀",
                        "format": fmt,
                        "custom_emoji_id": sticker.custom_emoji_id,
                    }
                )

        manifest = build_manifest(
            short_name=sticker_set.name,
            title=sticker_set.title,
            entries=entries,
        )
        zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))

    return output_zip
