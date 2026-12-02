"""Media probing and conversion service for Telegram Custom Emojis."""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Awaitable, Callable, Literal

from PIL import Image, ImageOps

from bot.config import resolve_binary
from bot.services.bg_remover import (
    BgMode,
    clean_static_image_rgba,
    prepare_transparent_sequence,
)

logger = logging.getLogger(__name__)

EMOJI_SIZE = 100
# Telegram's live custom_emoji endpoint enforces 64 KiB (65,536 bytes) on 100x100 WEBM files
# (STICKER_VIDEO_BIG above 64 KiB), stricter than 256 KB regular 512x512 video stickers.
MAX_WEBM_BYTES = 64_000
MAX_STATIC_BYTES = 64_000
MAX_TGS_BYTES = 64 * 1024
MAX_DURATION_SEC = 3.0
SAFE_MAX_OUTPUT_DURATION_SEC = 2.95
TARGET_SPEEDUP_DURATION_SEC = 2.85
MAX_FPS = 30.0
CRF_LADDER: tuple[int, ...] = (32, 38, 44, 50, 56)
FPS_FALLBACK_LADDER: tuple[float, ...] = (20.0, 15.0, 12.0)

STATIC_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"}
ANIM_IMAGE_EXTENSIONS = {".gif", ".webp"}
ALL_SUPPORTED_EXTENSIONS = STATIC_EXTENSIONS | VIDEO_EXTENSIONS | ANIM_IMAGE_EXTENSIONS | {".tgs"}


class ConversionError(RuntimeError):
    """Raised when media probing, conversion, or output validation fails."""


@dataclass(slots=True)
class ProbeInfo:
    width: int
    height: int
    duration: float
    fps: float
    size_bytes: int
    codec_name: str
    has_alpha: bool
    has_audio: bool
    is_animated: bool
    format_name: str


@dataclass(slots=True)
class ConvertResult:
    output_path: Path
    sticker_format: Literal["video", "static", "animated"]
    width: int
    height: int
    duration: float
    fps: float
    size_bytes: int
    codec_name: str
    has_audio: bool
    crf_used: int | None = None
    mode_used: str = "speedup"
    bg_removed: bool = False


# Per-event-loop default semaphores so tests across multiple loops remain isolated.
_LOOP_SEMAPHORES: dict[int, asyncio.Semaphore] = {}


def _get_default_semaphore(limit: int = 2) -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    loop_id = id(loop)
    sem = _LOOP_SEMAPHORES.get(loop_id)
    if sem is None:
        sem = asyncio.Semaphore(limit)
        _LOOP_SEMAPHORES[loop_id] = sem
    return sem


def _parse_rate(rate_str: str | None) -> float:
    if not rate_str or rate_str in ("0/0", "N/A"):
        return 0.0
    if "/" in rate_str:
        num_s, den_s = rate_str.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
            if den <= 0:
                return 0.0
            return num / den
        except ValueError:
            return 0.0
    try:
        return float(rate_str)
    except ValueError:
        return 0.0


def _inspect_pillow_animation(path: Path) -> tuple[bool, float, float]:
    """Return (is_animated, total_duration_sec, avg_fps) using Pillow."""
    try:
        with Image.open(path) as img:
            n_frames = getattr(img, "n_frames", 1)
            is_anim = bool(getattr(img, "is_animated", False) and n_frames > 1)
            if not is_anim:
                return False, 0.0, 0.0
            total_ms = 0
            for idx in range(n_frames):
                img.seek(idx)
                dur = int(img.info.get("duration", 100) or 100)
                total_ms += max(dur, 10)
            dur_sec = total_ms / 1000.0
            avg_fps = n_frames / dur_sec if dur_sec > 0 else 15.0
            return True, dur_sec, avg_fps
    except Exception:
        return False, 0.0, 0.0


async def _run_subprocess(
    cmd: list[str],
    *,
    timeout_sec: int = 60,
) -> tuple[int, bytes, bytes]:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
    except asyncio.TimeoutError as exc:
        proc.kill()
        await proc.wait()
        raise ConversionError(f"FFmpeg timed out after {timeout_sec}s") from exc
    return proc.returncode or 0, stdout_b, stderr_b


async def probe_media(
    input_path: Path | str,
    *,
    ffprobe_bin: str | None = None,
    timeout_sec: int = 30,
) -> ProbeInfo:
    """Inspect media file using ffprobe (with Pillow duration fallback for GIF/WebP)."""
    path = Path(input_path)
    if not path.is_file():
        raise ConversionError(f"Input file not found: {path}")

    resolved_probe = ffprobe_bin or resolve_binary("", "ffprobe")
    if not resolved_probe:
        raise ConversionError("ffprobe executable not found")

    rc, stdout_b, stderr_b = await _run_subprocess(
        [
            resolved_probe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        timeout_sec=timeout_sec,
    )
    if rc != 0:
        err_msg = stderr_b.decode("utf-8", errors="replace").strip()
        raise ConversionError(f"ffprobe failed for {path.name}: {err_msg or 'invalid media'}")

    try:
        data = json.loads(stdout_b.decode("utf-8", errors="replace"))
    except json.JSONDecodeError as exc:
        raise ConversionError(f"Invalid ffprobe output for {path.name}") from exc

    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video_stream is None:
        raise ConversionError(f"No video or image stream found in {path.name}")

    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    codec_name = str(video_stream.get("codec_name") or "").lower()
    pix_fmt = str(video_stream.get("pix_fmt") or "").lower()
    tags = {str(k).lower(): str(v) for k, v in (video_stream.get("tags") or {}).items()}
    format_name = str(fmt.get("format_name") or "").lower()

    has_alpha = (
        "yuva" in pix_fmt
        or "rgba" in pix_fmt
        or "argb" in pix_fmt
        or "bgra" in pix_fmt
        or "abgr" in pix_fmt
        or "ya" in pix_fmt
        or "pal8" in pix_fmt
        or tags.get("alpha_mode") == "1"
    )

    duration = 0.0
    for raw_dur in (video_stream.get("duration"), fmt.get("duration")):
        if raw_dur and str(raw_dur) != "N/A":
            try:
                duration = float(raw_dur)
                break
            except ValueError:
                pass

    fps = _parse_rate(video_stream.get("avg_frame_rate"))
    if fps <= 0:
        fps = _parse_rate(video_stream.get("r_frame_rate"))

    ext = path.suffix.lower()
    is_animated = ext in VIDEO_EXTENSIONS or codec_name == "webp_anim"
    if ext in ANIM_IMAGE_EXTENSIONS or codec_name in ("gif", "webp", "webp_anim"):
        pil_anim, pil_dur, pil_fps = _inspect_pillow_animation(path)
        if pil_anim:
            is_animated = True
            if duration <= 0 and pil_dur > 0:
                duration = pil_dur
            if fps <= 0 and pil_fps > 0:
                fps = pil_fps
        elif ext == ".gif":
            # Even 1-frame GIFs can be converted to WEBM if passed to to_emoji_webm
            is_animated = True

    if fps > 240:
        # Guard against malformed 1000fps / 90k timebase headers on single images
        fps = 25.0

    size_bytes = path.stat().st_size

    return ProbeInfo(
        width=width,
        height=height,
        duration=duration,
        fps=fps,
        size_bytes=size_bytes,
        codec_name=codec_name,
        has_alpha=has_alpha,
        has_audio=has_audio,
        is_animated=is_animated,
        format_name=format_name,
    )


def _build_vf(
    *,
    fps_val: float,
    pts_factor: float | None = None,
    trim_sec: float | None = None,
    crop_expr: str | None = None,
) -> str:
    parts: list[str] = []
    if crop_expr:
        parts.append(crop_expr)
    if trim_sec is not None:
        parts.append(f"trim=duration={trim_sec:.3f},setpts=PTS-STARTPTS")
    elif pts_factor is not None:
        parts.append(f"setpts={pts_factor:.6f}*PTS")

    parts.extend(
        [
            "format=rgba",
            f"scale={EMOJI_SIZE}:{EMOJI_SIZE}:force_original_aspect_ratio=decrease:flags=lanczos",
            f"pad={EMOJI_SIZE}:{EMOJI_SIZE}:(ow-iw)/2:(oh-ih)/2:color=0x00000000",
            "setsar=1",
            f"fps={fps_val:.3f}",
            "format=yuva420p",
        ]
    )
    return ",".join(parts)


async def _extract_webp_frames_to_gif(input_path: Path, tmp_dir: Path) -> Path:
    """Fallback decoder for animated WebP when system ffmpeg cannot decode webp_anim."""
    out_gif = tmp_dir / "webp_fallback.gif"

    def _convert() -> None:
        with Image.open(input_path) as img:
            frames: list[Image.Image] = []
            durations: list[int] = []
            for idx in range(getattr(img, "n_frames", 1)):
                img.seek(idx)
                frames.append(img.convert("RGBA"))
                durations.append(max(int(img.info.get("duration", 80) or 80), 20))
            if not frames:
                raise ConversionError("Animated WebP contains no frames")
            frames[0].save(
                out_gif,
                format="GIF",
                save_all=True,
                append_images=frames[1:],
                duration=durations,
                loop=0,
                disposal=2,
            )

    await asyncio.to_thread(_convert)
    return out_gif


async def _validate_output_webm(
    output_path: Path,
    *,
    ffprobe_bin: str,
    max_bytes: int,
    timeout_sec: int,
) -> ProbeInfo:
    if not output_path.is_file():
        raise ConversionError("Converted WEBM output file was not created")
    size_bytes = output_path.stat().st_size
    if size_bytes == 0:
        raise ConversionError("Converted WEBM file is empty")
    if size_bytes > max_bytes:
        raise ConversionError(
            f"Converted WEBM size ({size_bytes} bytes) exceeds limit ({max_bytes} bytes)"
        )

    out_probe = await probe_media(output_path, ffprobe_bin=ffprobe_bin, timeout_sec=timeout_sec)
    if out_probe.codec_name != "vp9":
        raise ConversionError(f"Invalid output codec '{out_probe.codec_name}' (expected vp9)")
    if out_probe.width != EMOJI_SIZE or out_probe.height != EMOJI_SIZE:
        raise ConversionError(
            f"Invalid output dimensions {out_probe.width}x{out_probe.height} (expected 100x100)"
        )
    if out_probe.duration > SAFE_MAX_OUTPUT_DURATION_SEC:
        raise ConversionError(
            f"Output duration {out_probe.duration:.3f}s exceeds safe 2.95s Telegram limit"
        )
    if out_probe.fps > MAX_FPS + 1e-3:
        raise ConversionError(
            f"Output framerate {out_probe.fps:.2f}fps exceeds 30fps Telegram limit"
        )
    if out_probe.has_audio:
        raise ConversionError("Output WEBM unexpectedly contains an audio stream")
    return out_probe


async def to_emoji_webm(
    input_path: Path | str,
    output_path: Path | str,
    *,
    mode: Literal["speedup", "trim"] = "speedup",
    bg_mode: BgMode = "auto",
    crop_expr: str | None = None,
    ffmpeg_bin: str | None = None,
    ffprobe_bin: str | None = None,
    timeout_sec: int = 60,
    max_bytes: int = MAX_WEBM_BYTES,
    semaphore: asyncio.Semaphore | None = None,
) -> ConvertResult:
    """Convert a GIF/video/animated image to Telegram Custom Emoji WEBM (VP9, 100x100, <=3s, <=30fps, <=256KB)."""
    src = Path(input_path)
    dst = Path(output_path)
    dst.parent.mkdir(parents=True, exist_ok=True)

    resolved_ffmpeg = ffmpeg_bin or resolve_binary("", "ffmpeg")
    resolved_ffprobe = ffprobe_bin or resolve_binary("", "ffprobe", sibling_of=resolved_ffmpeg)
    if not resolved_ffmpeg or not resolved_ffprobe:
        raise ConversionError("ffmpeg or ffprobe executable not found")

    sem = semaphore or _get_default_semaphore()
    probe = await probe_media(src, ffprobe_bin=resolved_ffprobe, timeout_sec=timeout_sec)

    src_fps = probe.fps if probe.fps > 0 else 25.0
    base_fps = min(MAX_FPS, src_fps)
    is_still = not probe.is_animated and probe.duration <= 0.05

    pts_factor: float | None = None
    trim_sec: float | None = None
    if probe.duration > SAFE_MAX_OUTPUT_DURATION_SEC:
        if mode == "trim":
            trim_sec = 2.85
        else:
            pts_factor = TARGET_SPEEDUP_DURATION_SEC / probe.duration

    bg_removed = False
    prep_dir: Path | None = None
    seq_pattern: Path | None = None
    seq_fps: float = base_fps

    if crop_expr is None and not is_still and (bg_mode != "off" or probe.has_alpha):
        prep_dir = Path(tempfile.mkdtemp(prefix="bg_prep_"))
        seq_pattern, seq_fps, bg_removed = await prepare_transparent_sequence(
            src,
            prep_dir,
            ffmpeg_bin=resolved_ffmpeg,
            src_fps=src_fps,
            src_duration=probe.duration,
            has_alpha=probe.has_alpha,
            time_mode=mode,
            bg_mode=bg_mode,
        )
        if seq_pattern is not None:
            base_fps = min(MAX_FPS, seq_fps)
            # Sequence frames are already sped up / trimmed to <=3.0s
            pts_factor = None
            trim_sec = None

    # Build adaptive encoding schedule targeting <= max_bytes (64 KB for custom_emoji):
    # Stage 1: CRF quality ladder at base_fps, then reduced FPS (20 -> 15 -> 12).
    # Stage 2: If even CRF 54-56 exceeds max_bytes, use 2-pass bitrate-constrained VP9.
    crf_attempts: list[tuple[float, int]] = [(base_fps, crf) for crf in CRF_LADDER]
    for fallback_fps in FPS_FALLBACK_LADDER:
        if fallback_fps < base_fps - 0.5:
            for crf in (46, 54):
                crf_attempts.append((fallback_fps, crf))
    if base_fps > 12.0:
        crf_attempts.append((12.0, 54))

    last_err = ""
    chosen_crf: int | None = None
    fallback_dir: Path | None = None
    passlog_dir: Path | None = None
    encode_src = seq_pattern if seq_pattern is not None else src
    base_out_limit = trim_sec if trim_sec is not None else 2.92

    def _build_input_args(source: Path, *, use_seq: bool) -> list[str]:
        args = [resolved_ffmpeg, "-y"]
        if use_seq:
            args.extend(["-framerate", f"{seq_fps:.3f}"])
        elif is_still:
            args.extend(["-loop", "1", "-t", "0.2"])
        elif source.suffix.lower() == ".webm":
            args.extend(["-c:v", "libvpx-vp9"])
        args.extend(["-i", str(source)])
        return args

    try:
        async with sem:
            for idx, (fps_val, crf) in enumerate(crf_attempts):
                vf = _build_vf(
                    fps_val=1.0 if is_still else fps_val,
                    pts_factor=pts_factor,
                    trim_sec=trim_sec,
                    crop_expr=crop_expr,
                )
                common_tail = [
                    "-t",
                    f"{base_out_limit:.3f}",
                    "-vf",
                    vf,
                    "-c:v",
                    "libvpx-vp9",
                    "-pix_fmt",
                    "yuva420p",
                    "-an",
                    "-b:v",
                    "0",
                    "-crf",
                    str(crf),
                    "-auto-alt-ref",
                    "0",
                    "-loop",
                    "0",
                    str(dst),
                ]
                cmd = _build_input_args(encode_src, use_seq=(seq_pattern is not None and encode_src == seq_pattern)) + common_tail
                rc, _, stderr_b = await _run_subprocess(cmd, timeout_sec=timeout_sec)

                if rc != 0:
                    err_text = stderr_b.decode("utf-8", errors="replace")
                    # Fallback if older ffmpeg build fails decoding animated webp directly
                    if (
                        idx == 0
                        and seq_pattern is None
                        and src.suffix.lower() == ".webp"
                        and encode_src == src
                        and fallback_dir is None
                    ):
                        fallback_dir = Path(tempfile.mkdtemp(prefix="webp_fallback_"))
                        encode_src = await _extract_webp_frames_to_gif(src, fallback_dir)
                        cmd = _build_input_args(encode_src, use_seq=False) + common_tail
                        rc, _, stderr_b = await _run_subprocess(cmd, timeout_sec=timeout_sec)
                        if rc == 0 and dst.is_file() and 0 < dst.stat().st_size <= max_bytes:
                            chosen_crf = crf
                            break
                        err_text = stderr_b.decode("utf-8", errors="replace")
                    last_err = err_text.strip().splitlines()[-1] if err_text.strip() else "ffmpeg error"
                    continue

                if dst.is_file() and 0 < dst.stat().st_size <= max_bytes:
                    chosen_crf = crf
                    break

            # Stage 2: 2-pass target-bitrate VP9 fallback for complex/noisy clips that exceed max_bytes
            if chosen_crf is None:
                eff_dur = (
                    trim_sec
                    if trim_sec is not None
                    else (
                        TARGET_SPEEDUP_DURATION_SEC
                        if pts_factor is not None
                        else min(probe.duration if probe.duration > 0 else 2.85, base_out_limit)
                    )
                )
                eff_dur = max(0.4, eff_dur)
                base_kbps = max(20, int((max_bytes * 0.80 * 8) / eff_dur / 1000))
                bitrate_schedule: list[tuple[float, int, float]] = [
                    (1.0 if is_still else min(base_fps, 18.0), base_kbps, base_out_limit),
                    (1.0 if is_still else min(base_fps, 15.0), max(16, int(base_kbps * 0.78)), base_out_limit),
                    (1.0 if is_still else min(base_fps, 12.0), max(14, int(base_kbps * 0.60)), base_out_limit),
                    (1.0 if is_still else 10.0, max(12, int(base_kbps * 0.50)), min(base_out_limit, 2.20)),
                    (1.0 if is_still else 8.0, 20, min(base_out_limit, 1.50)),
                ]
                passlog_dir = Path(tempfile.mkdtemp(prefix="vp9_pass_"))
                pass_prefix = str(passlog_dir / "ffmpeg2pass")
                use_seq = seq_pattern is not None and encode_src == seq_pattern

                for fps_val, kbps, dur_cap in bitrate_schedule:
                    vf = _build_vf(
                        fps_val=fps_val,
                        pts_factor=pts_factor,
                        trim_sec=trim_sec,
                        crop_expr=crop_expr,
                    )
                    in_args = _build_input_args(encode_src, use_seq=use_seq)
                    rate_args = [
                        "-t",
                        f"{dur_cap:.3f}",
                        "-vf",
                        vf,
                        "-c:v",
                        "libvpx-vp9",
                        "-pix_fmt",
                        "yuva420p",
                        "-an",
                        "-b:v",
                        f"{kbps}k",
                        "-maxrate",
                        f"{max(kbps + 4, int(kbps * 1.15))}k",
                        "-bufsize",
                        f"{kbps}k",
                        "-auto-alt-ref",
                        "0",
                        "-passlogfile",
                        pass_prefix,
                    ]
                    rc1, _, err1 = await _run_subprocess(
                        in_args + rate_args + ["-pass", "1", "-f", "null", os.devnull],
                        timeout_sec=timeout_sec,
                    )
                    if rc1 != 0:
                        txt1 = err1.decode("utf-8", errors="replace").strip()
                        last_err = txt1.splitlines()[-1] if txt1 else "ffmpeg pass 1 error"
                        continue

                    rc2, _, err2 = await _run_subprocess(
                        in_args + rate_args + ["-pass", "2", "-loop", "0", str(dst)],
                        timeout_sec=timeout_sec,
                    )
                    if rc2 != 0:
                        txt2 = err2.decode("utf-8", errors="replace").strip()
                        last_err = txt2.splitlines()[-1] if txt2 else "ffmpeg pass 2 error"
                        continue

                    if dst.is_file() and 0 < dst.stat().st_size <= max_bytes:
                        chosen_crf = 58
                        break

            if chosen_crf is None:
                if dst.is_file() and dst.stat().st_size > max_bytes:
                    raise ConversionError(
                        f"Could not compress {src.name} under {max_bytes} bytes "
                        f"(smallest was {dst.stat().st_size} bytes)"
                    )
                raise ConversionError(f"FFmpeg encoding failed for {src.name}: {last_err}")

        out_probe = await _validate_output_webm(
            dst,
            ffprobe_bin=resolved_ffprobe,
            max_bytes=max_bytes,
            timeout_sec=timeout_sec,
        )
        final_size = dst.stat().st_size
        logger.debug(
            "Converted %s -> %s (%dx%d, %.2fs, %.1ffps, %d bytes, crf=%s, bg_removed=%s)",
            src.name,
            dst.name,
            out_probe.width,
            out_probe.height,
            out_probe.duration,
            out_probe.fps,
            final_size,
            chosen_crf,
            bg_removed,
        )
        return ConvertResult(
            output_path=dst,
            sticker_format="video",
            width=out_probe.width,
            height=out_probe.height,
            duration=out_probe.duration,
            fps=out_probe.fps,
            size_bytes=final_size,
            codec_name=out_probe.codec_name,
            has_audio=out_probe.has_audio,
            crf_used=chosen_crf,
            mode_used=mode,
            bg_removed=bg_removed,
        )
    finally:
        if passlog_dir is not None:
            shutil.rmtree(passlog_dir, ignore_errors=True)
        if fallback_dir is not None:
            shutil.rmtree(fallback_dir, ignore_errors=True)
        if prep_dir is not None:
            shutil.rmtree(prep_dir, ignore_errors=True)


async def to_static_webp(
    input_path: Path | str,
    output_path: Path | str,
    *,
    crop_box: tuple[int, int, int, int] | None = None,
    bg_mode: BgMode = "auto",
    max_bytes: int = MAX_STATIC_BYTES,
) -> ConvertResult:
    """Convert a static image (PNG/JPG/BMP/WebP) to a 100x100 transparent-padded WEBP."""
    src = Path(input_path)
    dst = Path(output_path)
    dst.parent.mkdir(parents=True, exist_ok=True)

    def _process() -> tuple[int, bool]:
        bg_removed = False
        with Image.open(src) as img:
            img = ImageOps.exif_transpose(img).convert("RGBA")
            if crop_box is not None:
                img = img.crop(crop_box)
            elif bg_mode != "off":
                img, bg_removed = clean_static_image_rgba(img, bg_mode=bg_mode)
            img.thumbnail((EMOJI_SIZE, EMOJI_SIZE), Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (EMOJI_SIZE, EMOJI_SIZE), (0, 0, 0, 0))
            offset_x = (EMOJI_SIZE - img.width) // 2
            offset_y = (EMOJI_SIZE - img.height) // 2
            canvas.paste(img, (offset_x, offset_y), img)

            for quality in (92, 82, 70, 55, 40, 25):
                canvas.save(dst, format="WEBP", quality=quality, method=6)
                size = dst.stat().st_size
                if size <= max_bytes:
                    return size, bg_removed
            raise ConversionError(
                f"Static WEBP exceeds {max_bytes} bytes limit ({dst.stat().st_size} bytes)"
            )

    size_bytes, bg_removed = await asyncio.to_thread(_process)
    return ConvertResult(
        output_path=dst,
        sticker_format="static",
        width=EMOJI_SIZE,
        height=EMOJI_SIZE,
        duration=0.0,
        fps=0.0,
        size_bytes=size_bytes,
        codec_name="webp",
        has_audio=False,
        crf_used=None,
        mode_used="static",
        bg_removed=bg_removed,
    )


async def validate_tgs_passthrough(
    input_path: Path | str,
    output_path: Path | str,
) -> ConvertResult:
    """Validate a .tgs (gzipped Lottie JSON) file and copy it for direct pass-through."""
    src = Path(input_path)
    dst = Path(output_path)
    dst.parent.mkdir(parents=True, exist_ok=True)

    def _validate() -> int:
        size = src.stat().st_size
        if size <= 0 or size > MAX_TGS_BYTES:
            raise ConversionError(
                f"TGS file size ({size} bytes) must be between 1 and {MAX_TGS_BYTES} bytes"
            )
        try:
            with gzip.open(src, "rb") as gz:
                payload = json.loads(gz.read().decode("utf-8"))
        except Exception as exc:
            raise ConversionError("Invalid .tgs file (expected gzip-compressed Lottie JSON)") from exc
        if not isinstance(payload, dict) or "layers" not in payload:
            raise ConversionError("Invalid .tgs Lottie structure")
        shutil.copy2(src, dst)
        return dst.stat().st_size

    size_bytes = await asyncio.to_thread(_validate)
    return ConvertResult(
        output_path=dst,
        sticker_format="animated",
        width=512,
        height=512,
        duration=0.0,
        fps=60.0,
        size_bytes=size_bytes,
        codec_name="tgs",
        has_audio=False,
        crf_used=None,
        mode_used="passthrough",
    )


class MediaConverter:
    """Stateful media converter managing ffmpeg binary paths and concurrency."""

    def __init__(
        self,
        *,
        ffmpeg_bin: str | None = None,
        ffprobe_bin: str | None = None,
        concurrency: int = 2,
        timeout_sec: int = 60,
    ) -> None:
        self.ffmpeg_bin = ffmpeg_bin or resolve_binary("", "ffmpeg")
        self.ffprobe_bin = ffprobe_bin or resolve_binary("", "ffprobe", sibling_of=self.ffmpeg_bin)
        self.timeout_sec = timeout_sec
        self.semaphore = asyncio.Semaphore(max(1, concurrency))

    async def probe(self, input_path: Path | str) -> ProbeInfo:
        return await probe_media(
            input_path,
            ffprobe_bin=self.ffprobe_bin,
            timeout_sec=self.timeout_sec,
        )

    async def convert(
        self,
        input_path: Path | str,
        output_dir: Path,
        stem: str,
        *,
        mode: Literal["speedup", "trim"] = "speedup",
        bg_mode: BgMode = "auto",
    ) -> ConvertResult:
        """Route input file to static WEBP, TGS pass-through, or VP9 WEBM."""
        src = Path(input_path)
        ext = src.suffix.lower()

        if ext == ".tgs":
            return await validate_tgs_passthrough(src, output_dir / f"{stem}.tgs")

        if ext in STATIC_EXTENSIONS:
            return await to_static_webp(src, output_dir / f"{stem}.webp", bg_mode=bg_mode)

        probe = await self.probe(src)
        if ext == ".webp" and not probe.is_animated:
            return await to_static_webp(src, output_dir / f"{stem}.webp", bg_mode=bg_mode)

        return await to_emoji_webm(
            src,
            output_dir / f"{stem}.webm",
            mode=mode,
            bg_mode=bg_mode,
            ffmpeg_bin=self.ffmpeg_bin,
            ffprobe_bin=self.ffprobe_bin,
            timeout_sec=self.timeout_sec,
            semaphore=self.semaphore,
        )

    async def split(
        self,
        input_path: Path | str,
        output_dir: Path,
        base_stem: str,
        *,
        cols: int,
        rows: int,
        mode: Literal["speedup", "trim"] = "speedup",
        progress_cb: Callable[[int, int], Awaitable[None]] | None = None,
    ) -> list[ConvertResult]:
        """Split a static image or video/GIF into a cols x rows grid of Custom Emojis."""
        if not (1 <= cols <= 5 and 1 <= rows <= 5 and cols * rows >= 2):
            raise ConversionError("Grid size must be between 1x2 and 5x5")

        src = Path(input_path)
        ext = src.suffix.lower()
        if ext == ".tgs":
            raise ConversionError("Split mode does not support .tgs vector stickers")

        output_dir.mkdir(parents=True, exist_ok=True)
        probe = await self.probe(src)
        if probe.width < cols or probe.height < rows:
            raise ConversionError(
                f"Media resolution ({probe.width}x{probe.height}) is too small to split into {cols}x{rows}"
            )

        is_static = ext in STATIC_EXTENSIONS or (ext == ".webp" and not probe.is_animated)
        tile_w = probe.width // cols
        tile_h = probe.height // rows
        if tile_w < 1 or tile_h < 1:
            raise ConversionError("Tile dimensions are too small after split")

        total = cols * rows
        done = 0
        results: list[ConvertResult] = []

        for r in range(rows):
            for c in range(cols):
                x = c * tile_w
                y = r * tile_h
                tile_stem = f"{base_stem}_r{r + 1}c{c + 1}"
                if is_static:
                    res = await to_static_webp(
                        src,
                        output_dir / f"{tile_stem}.webp",
                        crop_box=(x, y, x + tile_w, y + tile_h),
                    )
                else:
                    res = await to_emoji_webm(
                        src,
                        output_dir / f"{tile_stem}.webm",
                        mode=mode,
                        crop_expr=f"crop={tile_w}:{tile_h}:{x}:{y}",
                        ffmpeg_bin=self.ffmpeg_bin,
                        ffprobe_bin=self.ffprobe_bin,
                        timeout_sec=self.timeout_sec,
                        semaphore=self.semaphore,
                    )
                results.append(res)
                done += 1
                if progress_cb is not None:
                    await progress_cb(done, total)

        return results


def parse_split_grid(text: str) -> tuple[int, int] | None:
    """Parse '3x3' or '2x4' into (cols, rows), returning None if invalid."""
    cleaned = text.strip().lower().replace("×", "x")
    if "x" not in cleaned:
        return None
    parts = cleaned.split("x", 1)
    if not (parts[0].isdigit() and parts[1].isdigit()):
        return None
    cols, rows = int(parts[0]), int(parts[1])
    if 1 <= cols <= 5 and 1 <= rows <= 5 and cols * rows >= 2:
        return cols, rows
    return None
