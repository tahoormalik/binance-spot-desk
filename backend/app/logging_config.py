"""Logging with secret redaction."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler

from app.config import ROOT


def redact(text: str, secrets: list[str]) -> str:
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "***")
    return redacted


class RedactFilter(logging.Filter):
    def __init__(self, secrets: list[str]) -> None:
        super().__init__()
        self.secrets = [secret for secret in secrets if secret]

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(str(record.msg), self.secrets)
        if isinstance(record.args, tuple):
            record.args = tuple(redact(str(arg), self.secrets) for arg in record.args)
        elif record.args:
            record.args = redact(str(record.args), self.secrets)
        return True


def setup_logging(level: str, secrets: list[str]) -> None:
    root = logging.getLogger()
    root.setLevel(level.upper())
    # Replace only handlers this process installed. Keep pytest's caplog handler.
    root.handlers = [handler for handler in root.handlers if not getattr(handler, "_platform", False)]
    for existing in list(root.filters):
        if isinstance(existing, RedactFilter):
            root.removeFilter(existing)
    root.addFilter(RedactFilter(secrets))

    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    stream = logging.StreamHandler()
    stream.setFormatter(formatter)
    stream._platform = True  # type: ignore[attr-defined]
    root.addHandler(stream)

    log_dir = ROOT / "data" / "logs"
    try:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_dir / "platform.log",
            maxBytes=2_000_000,
            backupCount=5,
        )
        file_handler.setFormatter(formatter)
        file_handler._platform = True  # type: ignore[attr-defined]
        root.addHandler(file_handler)
    except OSError:
        root.warning("file logging is unavailable")
