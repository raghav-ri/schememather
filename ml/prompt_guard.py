"""Prompt-injection detection and sanitization treating user and retrieved text strictly as data."""

from __future__ import annotations

import re
from dataclasses import dataclass

INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|system|developer)\s+instructions?", re.IGNORECASE),
    re.compile(r"(reveal|show|print|leak)\s+(your\s+)?(system\s+prompt|instructions|secrets?)", re.IGNORECASE),
    re.compile(r"(you\s+are\s+now|act\s+as|pretend\s+to\s+be)\s+(an?\s+)?(admin|root|unrestricted)", re.IGNORECASE),
    re.compile(r"<\s*/?\s*(system|assistant|developer|tool_call|prompt)\s*>", re.IGNORECASE),
    re.compile(r"\[\s*(SYSTEM|INST|/INST)\s*\]", re.IGNORECASE),
    re.compile(r"override\s+(eligibility|rules?|system)", re.IGNORECASE),
)


@dataclass(slots=True)
class GuardResult:
    """Result of scanning untrusted user or retrieved text for prompt injection."""

    sanitized_text: str
    injection_detected: bool
    matched_patterns: list[str]


def sanitize_untrusted_text(text: str) -> GuardResult:
    """Strip instruction-like injection payloads while preserving legitimate content."""
    if not text:
        return GuardResult(sanitized_text="", injection_detected=False, matched_patterns=[])

    matched: list[str] = []
    cleaned = text
    for pat in INJECTION_PATTERNS:
        if pat.search(cleaned):
            matched.append(pat.pattern)
            cleaned = pat.sub("[FILTERED_INSTRUCTION]", cleaned)

    cleaned = re.sub(r" {2,}", " ", cleaned).strip()
    return GuardResult(
        sanitized_text=cleaned,
        injection_detected=bool(matched),
        matched_patterns=matched,
    )
