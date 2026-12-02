"""Configuration management for the Telegram Custom Emoji Pack Bot."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from typing import Iterable

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

TOKEN_PATTERN = re.compile(r"^\d{5,16}:[A-Za-z0-9_-]{20,}$")


def _discover_windows_binary(name: str) -> str | None:
    """Locate ffmpeg or ffprobe in common Windows installation paths if not in PATH."""
    if os.name != "nt":
        return None

    exe_name = f"{name}.exe"
    local_app_data = Path(os.environ.get("LOCALAPPDATA", ""))
    program_files = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))

    candidates: list[Path] = [
        Path(r"C:\ffmpeg\bin") / exe_name,
        program_files / "ffmpeg" / "bin" / exe_name,
        local_app_data / "Microsoft" / "WinGet" / "Links" / exe_name,
        local_app_data / "Professor Ai Studio" / exe_name,
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)

    # Search immediate subdirectories of WinGet Packages for ffmpeg builds
    winget_pkgs = local_app_data / "Microsoft" / "WinGet" / "Packages"
    if winget_pkgs.is_dir():
        for found in winget_pkgs.glob(f"*ffmpeg*/**/bin/{exe_name}"):
            if found.is_file():
                return str(found)
    return None


def resolve_binary(configured: str, default_name: str, sibling_of: str | None = None) -> str | None:
    """Resolve executable path from explicit config, PATH, sibling directory, or Windows fallback."""
    if configured:
        explicit = Path(configured)
        if explicit.is_file():
            return str(explicit)
        resolved = shutil.which(configured)
        return resolved

    in_path = shutil.which(default_name)
    if in_path:
        return in_path

    if sibling_of:
        sibling = Path(sibling_of).parent / (
            f"{default_name}.exe" if os.name == "nt" else default_name
        )
        if sibling.is_file():
            return str(sibling)

    return _discover_windows_binary(default_name)


def parse_admin_ids(raw: str | Iterable[int] | None) -> set[int]:
    """Parse comma/space separated admin IDs into a set of integers."""
    if raw is None:
        return set()
    if isinstance(raw, set):
        return {int(x) for x in raw}
    if isinstance(raw, Iterable) and not isinstance(raw, str):
        return {int(x) for x in raw}
    result: set[int] = set()
    for part in re.split(r"[\s,;]+", str(raw).strip()):
        if not part:
            continue
        if part.lstrip("-").isdigit():
            result.add(int(part))
    return result


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    bot_token: str = Field(default="", alias="BOT_TOKEN")
    max_file_mb: int = Field(default=20, alias="MAX_FILE_MB", ge=1, le=50)
    max_packs_per_user: int = Field(default=5, alias="MAX_PACKS_PER_USER", ge=1, le=100)
    rate_limit_per_min: int = Field(default=20, alias="RATE_LIMIT_PER_MIN", ge=1, le=300)
    data_dir: Path = Field(default=Path("./data"), alias="DATA_DIR")
    admin_ids_raw: str = Field(default="", alias="ADMIN_IDS")
    ffmpeg_concurrency: int = Field(default=2, alias="FFMPEG_CONCURRENCY", ge=1, le=16)
    ffmpeg_timeout_sec: int = Field(default=60, alias="FFMPEG_TIMEOUT_SEC", ge=10, le=300)
    ffmpeg_path: str = Field(default="", alias="FFMPEG_PATH")
    ffprobe_path: str = Field(default="", alias="FFPROBE_PATH")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")

    @field_validator("bot_token", mode="before")
    @classmethod
    def _strip_token(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value).strip()

    @property
    def admin_ids(self) -> set[int]:
        return parse_admin_ids(self.admin_ids_raw)

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_mb * 1024 * 1024

    @property
    def db_path(self) -> Path:
        return self.data_dir / "bot.db"

    @property
    def temp_dir(self) -> Path:
        return self.data_dir / "tmp"

    @property
    def log_dir(self) -> Path:
        return self.data_dir / "logs"

    def resolve_ffmpeg(self) -> str | None:
        return resolve_binary(self.ffmpeg_path, "ffmpeg")

    def resolve_ffprobe(self, ffmpeg_resolved: str | None = None) -> str | None:
        return resolve_binary(self.ffprobe_path, "ffprobe", sibling_of=ffmpeg_resolved)

    def validate_token_format(self) -> bool:
        return bool(self.bot_token and TOKEN_PATTERN.match(self.bot_token))


def load_settings(env_file: str | Path | None = ".env") -> Settings:
    """Load settings from optional .env file and current environment."""
    resolved_env = env_file if env_file and Path(env_file).is_file() else None
    return Settings(_env_file=resolved_env)
