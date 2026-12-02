"""Automatic outer-background removal and optional AI matting for Custom Emojis."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

BgMode = Literal["auto", "edge", "ai", "off"]

_REMBG_SESSION: Any = None


def _get_rembg_session() -> Any:
    global _REMBG_SESSION
    if _REMBG_SESSION is None:
        from rembg import new_session  # optional heavy AI dependency

        _REMBG_SESSION = new_session("u2netp")
    return _REMBG_SESSION


def _sample_border_pixels(bgr: np.ndarray) -> np.ndarray:
    """Collect pixels along outer corners and edges to estimate background color."""
    h, w = bgr.shape[:2]
    pad = max(2, min(6, h // 20, w // 20))
    samples = [
        bgr[0:pad, 0:pad].reshape(-1, 3),
        bgr[0:pad, w - pad : w].reshape(-1, 3),
        bgr[h - pad : h, 0:pad].reshape(-1, 3),
        bgr[h - pad : h, w - pad : w].reshape(-1, 3),
        bgr[0:2, :].reshape(-1, 3),
        bgr[h - 2 : h, :].reshape(-1, 3),
        bgr[:, 0:2].reshape(-1, 3),
        bgr[:, w - 2 : w].reshape(-1, 3),
    ]
    return np.concatenate(samples, axis=0)


def detect_uniform_border(
    bgr: np.ndarray,
    *,
    max_dev: float = 24.0,
) -> tuple[bool, np.ndarray]:
    """Return (is_uniform_border, estimated_bgr_color) when image has a solid outer frame."""
    border = _sample_border_pixels(bgr).astype(np.float32)
    bg_color = np.median(border, axis=0)
    dists = np.linalg.norm(border - bg_color, axis=1)
    # Require >= 85% of outer border pixels to closely match the background color
    p85 = float(np.percentile(dists, 85))
    return p85 <= max_dev, bg_color


def remove_outer_border_rgba(
    bgr: np.ndarray,
    *,
    bg_color: np.ndarray | None = None,
    tol: float = 26.0,
) -> np.ndarray | None:
    """Remove only border-connected background pixels, preserving matching inner dark/light details.

    Returns RGBA uint8 array or None if removal would wipe out nearly the entire frame.
    """
    h, w = bgr.shape[:2]
    if bg_color is None:
        bg_color = np.median(_sample_border_pixels(bgr).astype(np.float32), axis=0)

    dist = np.linalg.norm(bgr.astype(np.float32) - bg_color.astype(np.float32), axis=2)
    candidate_bg = (dist <= tol).astype(np.uint8)

    _, labels = cv2.connectedComponents(candidate_bg, connectivity=4)
    border_labels = set()
    border_labels.update(labels[0, :].tolist())
    border_labels.update(labels[h - 1, :].tolist())
    border_labels.update(labels[:, 0].tolist())
    border_labels.update(labels[:, w - 1].tolist())
    border_labels.discard(0)

    if not border_labels:
        return None

    is_bg = np.isin(labels, list(border_labels))
    fg_ratio = float(np.count_nonzero(~is_bg)) / float(h * w)
    # Guard against erasing a solid-color image completely
    if fg_ratio < 0.02 or fg_ratio > 0.995:
        return None

    alpha = np.where(is_bg, 0, 255).astype(np.uint8)

    # Anti-alias 2px outer edge and decontaminate edge RGB colors
    fg_mask = (alpha > 0).astype(np.uint8) * 255
    eroded = cv2.erode(fg_mask, np.ones((3, 3), np.uint8), iterations=1)
    edge_band = (fg_mask > 0) & (eroded == 0)

    soft = np.clip((dist - tol * 0.65) / max(tol * 0.75, 1.0), 0.0, 1.0) * 255.0
    alpha = np.where(edge_band, np.minimum(alpha, soft.astype(np.uint8)), alpha)

    # Gentle Gaussian smoothing on alpha boundary to eliminate jagged pixels
    alpha_blur = cv2.GaussianBlur(alpha, (3, 3), 0.6)
    alpha = np.where(edge_band, alpha_blur, alpha)

    # Pull interior RGB outward slightly into semi-transparent edge pixels to avoid dark/white halo
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    interior_mask = eroded > 0
    if np.any(interior_mask):
        dilated_rgb = cv2.dilate(rgb, np.ones((3, 3), np.uint8), iterations=1)
        halo_zone = (alpha > 0) & (alpha < 210)
        rgb = np.where(halo_zone[:, :, None], dilated_rgb, rgb)

    return np.dstack([rgb, alpha])


def compute_alpha_bbox(rgba_frames: list[np.ndarray], alpha_thresh: int = 12) -> tuple[int, int, int, int] | None:
    """Compute tight union bounding box (x1, y1, x2, y2) across all RGBA frames."""
    if not rgba_frames:
        return None
    h, w = rgba_frames[0].shape[:2]
    union_mask = np.zeros((h, w), dtype=bool)
    for frame in rgba_frames:
        union_mask |= frame[:, :, 3] > alpha_thresh

    ys, xs = np.where(union_mask)
    if len(xs) == 0 or len(ys) == 0:
        return None

    pad = 2
    x1 = max(0, int(xs.min()) - pad)
    y1 = max(0, int(ys.min()) - pad)
    x2 = min(w, int(xs.max()) + 1 + pad)
    y2 = min(h, int(ys.max()) + 1 + pad)
    return x1, y1, x2, y2


def clean_static_image_rgba(
    pil_img: Image.Image,
    *,
    bg_mode: BgMode = "auto",
) -> tuple[Image.Image, bool]:
    """Return (rgba_image, bg_was_removed) for a static image."""
    rgba_img = pil_img.convert("RGBA")
    arr = np.array(rgba_img)
    alpha = arr[:, :, 3]

    # Check if image already has genuine outer transparency
    border_alpha = np.concatenate([alpha[0, :], alpha[-1, :], alpha[:, 0], alpha[:, -1]])
    already_transparent = float(np.mean(border_alpha < 200)) > 0.25

    if bg_mode == "off":
        if already_transparent:
            bbox = rgba_img.getbbox()
            if bbox:
                rgba_img = rgba_img.crop(bbox)
        return rgba_img, False

    if bg_mode == "ai":
        from rembg import remove

        out = remove(rgba_img, session=_get_rembg_session())
        bbox = out.getbbox()
        if bbox:
            out = out.crop(bbox)
        return out, True

    if already_transparent:
        bbox = rgba_img.getbbox()
        if bbox:
            rgba_img = rgba_img.crop(bbox)
        return rgba_img, False

    bgr = cv2.cvtColor(arr[:, :, :3], cv2.COLOR_RGB2BGR)
    is_uniform, bg_color = detect_uniform_border(bgr, max_dev=24.0 if bg_mode == "auto" else 42.0)
    if not is_uniform and bg_mode == "auto":
        return rgba_img, False

    cleaned = remove_outer_border_rgba(
        bgr,
        bg_color=bg_color if is_uniform else None,
        tol=26.0 if bg_mode == "auto" else 38.0,
    )
    if cleaned is None:
        return rgba_img, False

    out = Image.fromarray(cleaned, "RGBA")
    bbox = out.getbbox()
    if bbox:
        out = out.crop(bbox)
    return out, True


def _extract_rgba_frames_pil(input_path: Path, max_dim: int = 320) -> tuple[list[np.ndarray], float]:
    """Decode animated GIF/WebP preserving native alpha and timing."""
    frames: list[np.ndarray] = []
    durations_ms: list[int] = []
    with Image.open(input_path) as img:
        n_frames = getattr(img, "n_frames", 1)
        for idx in range(n_frames):
            img.seek(idx)
            fr = img.convert("RGBA")
            if max(fr.width, fr.height) > max_dim:
                fr.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            frames.append(np.array(fr))
            durations_ms.append(max(int(img.info.get("duration", 60) or 60), 20))
    total_sec = sum(durations_ms) / 1000.0
    fps = len(frames) / total_sec if total_sec > 0 else 15.0
    return frames, min(30.0, max(1.0, fps))


def _process_frames_sync(
    input_path: Path,
    work_dir: Path,
    *,
    ffmpeg_bin: str,
    src_fps: float,
    src_duration: float,
    has_alpha: bool,
    time_mode: Literal["speedup", "trim"],
    bg_mode: BgMode,
) -> tuple[Path | None, float, bool]:
    """Preprocess frames if background removal or transparent tight-cropping is needed.

    Returns (png_pattern_or_none, effective_fps, bg_was_removed).
    """
    if bg_mode == "off" and not has_alpha:
        return None, min(30.0, src_fps or 25.0), False

    ext = input_path.suffix.lower()
    frames_rgba: list[np.ndarray] = []
    eff_fps = min(30.0, src_fps if src_fps > 0 else 25.0)

    if ext in (".gif", ".webp"):
        try:
            frames_rgba, eff_fps = _extract_rgba_frames_pil(input_path, max_dim=320)
        except Exception:
            frames_rgba = []

    if not frames_rgba:
        # Decode video via ffmpeg at <=320px and <=3s into PNGs for fast clean processing
        decode_dir = work_dir / "decoded"
        decode_dir.mkdir(parents=True, exist_ok=True)
        vf_parts: list[str] = []
        if src_duration > 2.95:
            if time_mode == "trim":
                vf_parts.append("trim=duration=2.85,setpts=PTS-STARTPTS")
            else:
                pts_factor = 2.85 / src_duration
                vf_parts.append(f"setpts={pts_factor:.6f}*PTS")

        # Cap AI frame rate slightly for snappy turnaround while keeping motion smooth
        if bg_mode == "ai":
            eff_fps = min(eff_fps, 18.0)

        vf_parts.extend(
            [
                f"fps={eff_fps:.3f}",
                "scale='min(320,iw)':'min(320,ih)':force_original_aspect_ratio=decrease:flags=lanczos",
                "format=rgba",
            ]
        )
        cmd = [ffmpeg_bin, "-y"]
        if ext == ".webm":
            cmd.extend(["-c:v", "libvpx-vp9"])
        cmd.extend(["-i", str(input_path)])
        if src_duration > 3.0 and time_mode == "trim":
            cmd.extend(["-t", "2.95"])
        cmd.extend(["-vf", ",".join(vf_parts), str(decode_dir / "f_%04d.png")])
        proc = subprocess.run(cmd, capture_output=True)
        if proc.returncode != 0:
            return None, eff_fps, False

        for png_file in sorted(decode_dir.glob("f_*.png")):
            with Image.open(png_file) as im:
                frames_rgba.append(np.array(im.convert("RGBA")))
    else:
        # Normalize GIF/WebP duration > 2.95s if needed
        if src_duration > 2.95:
            if time_mode == "trim":
                max_keep = max(1, int(round(2.85 * eff_fps)))
                frames_rgba = frames_rgba[:max_keep]
            else:
                eff_fps = min(30.0, len(frames_rgba) / 2.85)

    if not frames_rgba:
        return None, eff_fps, False

    first = frames_rgba[0]
    h, w = first.shape[:2]
    alpha0 = first[:, :, 3]
    border_a = np.concatenate([alpha0[0, :], alpha0[-1, :], alpha0[:, 0], alpha0[:, -1]])
    already_transparent = float(np.mean(border_a < 200)) > 0.25

    bg_removed = False
    processed: list[np.ndarray] = []

    if bg_mode == "ai":
        from rembg import remove

        session = _get_rembg_session()
        for fr in frames_rgba:
            out_img = remove(Image.fromarray(fr, "RGBA"), session=session)
            processed.append(np.array(out_img.convert("RGBA")))
        bg_removed = True
    elif already_transparent:
        processed = frames_rgba
    elif bg_mode in ("auto", "edge"):
        first_bgr = cv2.cvtColor(first[:, :, :3], cv2.COLOR_RGB2BGR)
        is_uniform, bg_color = detect_uniform_border(
            first_bgr, max_dev=24.0 if bg_mode == "auto" else 42.0
        )
        if not is_uniform and bg_mode == "auto":
            return None, eff_fps, False

        tol = 26.0 if bg_mode == "auto" else 38.0
        for fr in frames_rgba:
            bgr = cv2.cvtColor(fr[:, :, :3], cv2.COLOR_RGB2BGR)
            cleaned = remove_outer_border_rgba(
                bgr,
                bg_color=bg_color if is_uniform else None,
                tol=tol,
            )
            if cleaned is None:
                processed.append(fr)
            else:
                processed.append(cleaned)
                bg_removed = True
        if not bg_removed:
            return None, eff_fps, False
    else:
        return None, eff_fps, False

    # Tight-crop to union non-transparent bounding box across all frames
    bbox = compute_alpha_bbox(processed)
    out_dir = work_dir / "cleaned"
    out_dir.mkdir(parents=True, exist_ok=True)
    for idx, fr in enumerate(processed, start=1):
        if bbox is not None:
            x1, y1, x2, y2 = bbox
            fr = fr[y1:y2, x1:x2]
        Image.fromarray(fr, "RGBA").save(out_dir / f"c_{idx:04d}.png", format="PNG")

    return out_dir / "c_%04d.png", eff_fps, bg_removed


async def prepare_transparent_sequence(
    input_path: Path,
    work_dir: Path,
    *,
    ffmpeg_bin: str,
    src_fps: float,
    src_duration: float,
    has_alpha: bool,
    time_mode: Literal["speedup", "trim"] = "speedup",
    bg_mode: BgMode = "auto",
) -> tuple[Path | None, float, bool]:
    """Run background removal and bounding-box cropping off the event loop."""
    return await asyncio.to_thread(
        _process_frames_sync,
        input_path,
        work_dir,
        ffmpeg_bin=ffmpeg_bin,
        src_fps=src_fps,
        src_duration=src_duration,
        has_alpha=has_alpha,
        time_mode=time_mode,
        bg_mode=bg_mode,
    )
