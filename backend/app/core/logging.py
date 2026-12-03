"""Structured, PII-safe logging configuration."""

import logging
import re

EMAIL_PATTERN = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_PATTERN = re.compile(r"(?<!\w)(?:\+91[- ]?)?[6-9]\d{9}(?!\w)")


class PiiRedactingFilter(logging.Filter):
    """Filter that masks emails and Indian phone numbers in log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            redacted = EMAIL_PATTERN.sub("[REDACTED_EMAIL]", record.msg)
            redacted = PHONE_PATTERN.sub("[REDACTED_PHONE]", redacted)
            record.msg = redacted
        return True


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure root logger with PII redaction filter."""
    logger = logging.getLogger("schemematch")
    if not logger.handlers:
        handler = logging.StreamHandler()
        formatter = logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
        )
        handler.setFormatter(formatter)
        handler.addFilter(PiiRedactingFilter())
        logger.addHandler(handler)
    logger.setLevel(level)
    return logger
