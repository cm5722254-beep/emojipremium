"""Tests for bot.services.converter using real ffmpeg lavfi-generated samples."""

from __future__ import annotations

import asyncio
import gzip
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from bot.config import resolve_binary
from bot.services.converter import (
    MAX_DURATION_SEC,
    MAX_FPS,
    MAX_STATIC_BYTES,
    MAX_WEBM_BYTES,
    ConversionError,
    MediaConverter,
    parse_split_grid,
    probe_media,
    to_emoji_webm,
    to_static_webp,
    validate_tgs_passthrough,
)


def _ffmpeg() -> str:
    exe = resolve_binary("", "ffmpeg")
    assert exe, "ffmpeg must be available for converter tests"
    return exe


def _ffprobe() -> str:
    exe = resolve_binary("", "ffprobe", sibling_of=_ffmpeg())
    assert exe, "ffprobe must be available for converter tests"
    return exe


async def _gen_lavfi(cmd_args: list[str]) -> None:
    proc = await asyncio.create_subprocess_exec(
        _ffmpeg(),
        "-y",
        *cmd_args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr_b = await proc.communicate()
    assert proc.returncode == 0, stderr_b.decode("utf-8", errors="replace")


def _assert_valid_webm(result) -> None:
    assert result.sticker_format == "video"
    assert result.codec_name == "vp9"
    assert result.width == 100
    assert result.height == 100
    assert 0 < result.duration <= MAX_DURATION_SEC
    assert 0 < result.fps <= MAX_FPS
    assert 0 < result.size_bytes <= MAX_WEBM_BYTES
    assert result.has_audio is False


@pytest.mark.asyncio
async def test_gif_to_emoji_webm(tmp_path: Path) -> None:
    src_gif = tmp_path / "sample.gif"
    out_webm = tmp_path / "emoji.webm"
    await _gen_lavfi(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1.8:size=180x100:rate=20",
            str(src_gif),
        ]
    )

    res = await to_emoji_webm(
        src_gif,
        out_webm,
        ffmpeg_bin=_ffmpeg(),
        ffprobe_bin=_ffprobe(),
    )
    _assert_valid_webm(res)


@pytest.mark.asyncio
async def test_mp4_long_with_audio_speedup_and_trim(tmp_path: Path) -> None:
    src_mp4 = tmp_path / "long_with_audio.mp4"
    await _gen_lavfi(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc2=duration=5.5:size=320x180:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=5.5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(src_mp4),
        ]
    )

    info = await probe_media(src_mp4, ffprobe_bin=_ffprobe())
    assert info.has_audio is True
    assert info.duration > 5.0

    # Default speedup mode
    out_speed = tmp_path / "speedup.webm"
    res_speed = await to_emoji_webm(
        src_mp4,
        out_speed,
        mode="speedup",
        ffmpeg_bin=_ffmpeg(),
        ffprobe_bin=_ffprobe(),
    )
    _assert_valid_webm(res_speed)
    assert res_speed.mode_used == "speedup"

    # Trim mode
    out_trim = tmp_path / "trim.webm"
    res_trim = await to_emoji_webm(
        src_mp4,
        out_trim,
        mode="trim",
        ffmpeg_bin=_ffmpeg(),
        ffprobe_bin=_ffprobe(),
    )
    _assert_valid_webm(res_trim)
    assert res_trim.mode_used == "trim"


@pytest.mark.asyncio
async def test_high_fps_clamped_to_30(tmp_path: Path) -> None:
    src_mp4 = tmp_path / "high_fps.mp4"
    out_webm = tmp_path / "clamped.webm"
    await _gen_lavfi(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1.5:size=128x128:rate=60",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(src_mp4),
        ]
    )

    res = await to_emoji_webm(
        src_mp4,
        out_webm,
        ffmpeg_bin=_ffmpeg(),
        ffprobe_bin=_ffprobe(),
    )
    _assert_valid_webm(res)
    assert res.fps <= 30.0


@pytest.mark.asyncio
async def test_animated_webp_to_webm(tmp_path: Path) -> None:
    src_webp = tmp_path / "anim.webp"
    frames: list[Image.Image] = []
    for i in range(12):
        im = Image.new("RGBA", (150, 90), (0, 0, 0, 0))
        ImageDraw.Draw(im).ellipse([10 + i * 3, 10, 70 + i * 3, 70], fill=(30, 180, 255, 255))
        frames.append(im)
    frames[0].save(src_webp, save_all=True, append_images=frames[1:], duration=90, loop=0)

    converter = MediaConverter(ffmpeg_bin=_ffmpeg(), ffprobe_bin=_ffprobe())
    res = await converter.convert(src_webp, tmp_path, "anim_emoji")
    _assert_valid_webm(res)


@pytest.mark.asyncio
async def test_static_png_to_webp(tmp_path: Path) -> None:
    src_png = tmp_path / "logo.png"
    im = Image.new("RGBA", (240, 120), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([20, 10, 220, 110], fill=(255, 90, 0, 255))
    im.save(src_png)

    out_webp = tmp_path / "static.webp"
    res = await to_static_webp(src_png, out_webp)
    assert res.sticker_format == "static"
    assert res.width == 100
    assert res.height == 100
    assert 0 < res.size_bytes <= MAX_STATIC_BYTES
    with Image.open(out_webp) as out_im:
        assert out_im.size == (100, 100)


@pytest.mark.asyncio
async def test_tgs_passthrough_validation(tmp_path: Path) -> None:
    src_tgs = tmp_path / "valid.tgs"
    payload = {"v": "5.7.4", "fr": 60, "ip": 0, "op": 60, "w": 512, "h": 512, "layers": []}
    src_tgs.write_bytes(gzip.compress(json.dumps(payload).encode("utf-8")))

    out_tgs = tmp_path / "copied.tgs"
    res = await validate_tgs_passthrough(src_tgs, out_tgs)
    assert res.sticker_format == "animated"
    assert out_tgs.is_file()

    bad_tgs = tmp_path / "bad.tgs"
    bad_tgs.write_bytes(b"not a valid tgs")
    with pytest.raises(ConversionError):
        await validate_tgs_passthrough(bad_tgs, tmp_path / "bad_out.tgs")


@pytest.mark.asyncio
async def test_split_mode_video_and_image(tmp_path: Path) -> None:
    converter = MediaConverter(ffmpeg_bin=_ffmpeg(), ffprobe_bin=_ffprobe(), concurrency=2)

    # Static 2x2 split
    src_png = tmp_path / "grid.png"
    Image.new("RGBA", (300, 300), (20, 200, 120, 255)).save(src_png)
    static_tiles = await converter.split(src_png, tmp_path / "s_tiles", "s", cols=2, rows=2)
    assert len(static_tiles) == 4
    for tile in static_tiles:
        assert tile.sticker_format == "static"
        assert tile.width == 100 and tile.height == 100

    # Video 2x2 split
    src_mp4 = tmp_path / "grid.mp4"
    await _gen_lavfi(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1.2:size=200x200:rate=20",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(src_mp4),
        ]
    )
    progress_calls: list[tuple[int, int]] = []

    async def on_progress(done: int, total: int) -> None:
        progress_calls.append((done, total))

    video_tiles = await converter.split(
        src_mp4,
        tmp_path / "v_tiles",
        "v",
        cols=2,
        rows=2,
        progress_cb=on_progress,
    )
    assert len(video_tiles) == 4
    assert progress_calls == [(1, 4), (2, 4), (3, 4), (4, 4)]
    for tile in video_tiles:
        _assert_valid_webm(tile)


@pytest.mark.asyncio
async def test_crf_and_fps_fallback_ladder(tmp_path: Path) -> None:
    """Force a strict byte ceiling so adaptive CRF/FPS reduction triggers and succeeds."""
    src_mp4 = tmp_path / "noisy.mp4"
    out_webm = tmp_path / "tight.webm"
    await _gen_lavfi(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc2=duration=2.5:size=200x200:rate=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(src_mp4),
        ]
    )

    res = await to_emoji_webm(
        src_mp4,
        out_webm,
        max_bytes=20_000,
        ffmpeg_bin=_ffmpeg(),
        ffprobe_bin=_ffprobe(),
    )
    assert res.size_bytes <= 20_000
    assert res.crf_used is not None and res.crf_used >= 30
    assert res.codec_name == "vp9"
    assert res.width == 100 and res.height == 100


@pytest.mark.asyncio
async def test_noisy_3s_video_compressed_under_64kb(tmp_path: Path) -> None:
    """High-entropy random-pixel 3s video triggers 2-pass fallback and fits under 64KB."""
    src_mp4 = tmp_path / "random_noise.mp4"
    out_webm = tmp_path / "noise_emoji.webm"
    await _gen_lavfi(
        [
            "-f",
            "lavfi",
            "-i",
            "color=c=black:size=120x120:rate=30:duration=3.0",
            "-vf",
            "geq=r='random(1)*255':g='random(2)*255':b='random(3)*255'",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(src_mp4),
        ]
    )

    res = await to_emoji_webm(
        src_mp4,
        out_webm,
        ffmpeg_bin=_ffmpeg(),
        ffprobe_bin=_ffprobe(),
    )
    _assert_valid_webm(res)
    assert res.size_bytes <= MAX_WEBM_BYTES


@pytest.mark.asyncio
async def test_auto_remove_black_background_video_and_static(tmp_path: Path) -> None:
    """Solid black outer frame on MP4/PNG is auto-removed while preserving interior dark details."""
    # 1. Static PNG with black border, green badge, and black center dot
    src_png = tmp_path / "badge.png"
    im = Image.new("RGB", (200, 200), (4, 0, 5))
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle([45, 45, 155, 155], radius=16, fill=(20, 220, 60))
    draw.ellipse([85, 85, 115, 115], fill=(0, 0, 0))
    im.save(src_png)

    res_auto = await to_static_webp(src_png, tmp_path / "auto.webp", bg_mode="auto")
    assert res_auto.bg_removed is True
    with Image.open(res_auto.output_path) as out_im:
        rgba = out_im.convert("RGBA")
        assert rgba.getpixel((0, 0))[3] == 0
        # Center dark dot inside badge must remain solid (not punched through!)
        assert rgba.getpixel((50, 50))[3] > 200

    res_off = await to_static_webp(src_png, tmp_path / "off.webp", bg_mode="off")
    assert res_off.bg_removed is False
    with Image.open(res_off.output_path) as out_off:
        assert out_off.convert("RGBA").getpixel((0, 0))[3] == 255

    # 2. MP4 video with black outer background -> auto-cleaned VP9 WEBM with alpha=0 corners
    src_mp4 = tmp_path / "black_bg.mp4"
    await _gen_lavfi(
        [
            "-loop",
            "1",
            "-t",
            "1.0",
            "-i",
            str(src_png),
            "-vf",
            "fps=15",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(src_mp4),
        ]
    )
    out_webm = tmp_path / "clean.webm"
    res_vid = await to_emoji_webm(
        src_mp4,
        out_webm,
        bg_mode="auto",
        ffmpeg_bin=_ffmpeg(),
        ffprobe_bin=_ffprobe(),
    )
    _assert_valid_webm(res_vid)
    assert res_vid.bg_removed is True

    # Decode first frame of resulting WEBM and verify corner transparency + solid interior
    check_png = tmp_path / "decoded_frame.png"
    proc = await asyncio.create_subprocess_exec(
        _ffmpeg(),
        "-y",
        "-c:v",
        "libvpx-vp9",
        "-i",
        str(out_webm),
        "-frames:v",
        "1",
        str(check_png),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    await proc.communicate()
    assert check_png.is_file()
    with Image.open(check_png) as df:
        d_rgba = df.convert("RGBA")
        assert d_rgba.getpixel((0, 0))[3] == 0
        assert d_rgba.getpixel((50, 50))[3] > 200


def test_parse_split_grid() -> None:
    assert parse_split_grid("3x3") == (3, 3)
    assert parse_split_grid("2×3") == (2, 3)
    assert parse_split_grid("1x1") is None
    assert parse_split_grid("6x6") is None
    assert parse_split_grid("abc") is None
