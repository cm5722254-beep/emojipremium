"""Logging configuration with rotating file handler and secret redaction."""

from __future__ import annotations

import logging
import re
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path

_TOKEN_RE = re.compile(r"\b\d{5,16}:[A-Za-z0-9_-]{15,}\b")
_BOT_URL_RE = re.compile(r"(https?://api\.telegram\.org/bot)([^\s/]+)")


def redact_secrets(text: str, secret: str = "") -> str:
    """Mask Telegram bot tokens in arbitrary log text."""
    if secret and secret in text:
        text = text.replace(secret, "<REDACTED_TOKEN>")
    text = _BOT_URL_RE.sub(r"\1<REDACTED_TOKEN>", text)
    text = _TOKEN_RE.sub("<REDACTED_TOKEN>", text)
    return text


class SecretRedactionFilter(logging.Filter):
    """Mask Telegram bot tokens in log messages, arguments, and exception tracebacks."""

    def __init__(self, secret: str = "") -> None:
        super().__init__()
        self._secret = secret

    def _redact(self, text: str) -> str:
        return redact_secrets(text, self._secret)

    def _redact_arg(self, arg: object) -> object:
        if isinstance(arg, str):
            return self._redact(arg)
        if isinstance(arg, BaseException):
            return self._redact(str(arg))
        return arg

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(self._redact_arg(a) for a in record.args)
            elif isinstance(record.args, dict):
                record.args = {k: self._redact_arg(v) for k, v in record.args.items()}
        if record.exc_info:
            formatted_tb = "".join(traceback.format_exception(*record.exc_info)).rstrip("\n")
            record.exc_text = self._redact(formatted_tb)
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = self._redact(record.exc_text)
        return True


class RedactingFormatter(logging.Formatter):
    """Formatter guaranteeing the entire emitted log line is free of secrets."""

    def __init__(self, fmt: str, datefmt: str | None = None, secret: str = "") -> None:
        super().__init__(fmt=fmt, datefmt=datefmt)
        self._secret = secret

    def format(self, record: logging.LogRecord) -> str:
        return redact_secrets(super().format(record), self._secret)


def setup_logging(log_dir: Path, level: str = "INFO", bot_token: str = "") -> logging.Logger:
    """Configure root logger with console and rotating file output."""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "bot.log"

    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(numeric_level)

    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    formatter = RedactingFormatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        secret=bot_token,
    )
    redactor = SecretRedactionFilter(secret=bot_token)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(redactor)

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(numeric_level)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redactor)

    root.addHandler(console_handler)
    root.addHandler(file_handler)

    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    logging.getLogger("aiosqlite").setLevel(logging.WARNING)

    return logging.getLogger("bot")
