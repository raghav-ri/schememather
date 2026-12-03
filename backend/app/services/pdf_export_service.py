"""Pure-Python valid PDF 1.4 generator for shortlisted/compared scheme exports (FR13)."""

from __future__ import annotations

import textwrap
from datetime import UTC, datetime
from typing import Any

from app.schemas.scheme import OFFICIAL_DISCLAIMER


def _escape_pdf_text(text: str) -> str:
    """Escape ASCII/Latin-1 text for PDF string literals."""
    ascii_safe = text.encode("latin-1", errors="replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _build_pdf_from_lines(lines: list[str]) -> bytes:
    """Assemble a valid multi-page PDF 1.4 document with Type1 Helvetica font."""
    lines_per_page = 46
    pages_lines = [
        lines[i : i + lines_per_page] for i in range(0, max(1, len(lines)), lines_per_page)
    ]

    objects: list[bytes] = []

    # Object 1: Catalog, Object 2: Pages, Object 3: Font Helvetica
    # We'll assign page objects starting at ID 4, content streams paired after
    num_pages = len(pages_lines)
    page_obj_ids = [4 + idx * 2 for idx in range(num_pages)]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [ {kids_str} ] /Count {num_pages} >>".encode("ascii"))
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    for idx, page_lines in enumerate(pages_lines):
        page_id = 4 + idx * 2
        content_id = page_id + 1
        stream_cmds = ["BT", "/F1 10 Tf", "50 760 Td", "14 TL"]
        for line in page_lines:
            escaped = _escape_pdf_text(line)
            stream_cmds.append(f"({escaped}) Tj")
            stream_cmds.append("T*")
        stream_cmds.append("ET")
        stream_bytes = "\n".join(stream_cmds).encode("latin-1", errors="replace")

        page_obj = (
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>"
        ).encode("ascii")
        content_obj = (
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
            + stream_bytes
            + b"\nendstream"
        )
        objects.append(page_obj)
        objects.append(content_obj)

    buffer = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj_num, obj_body in enumerate(objects, start=1):
        offsets.append(len(buffer))
        buffer.extend(f"{obj_num} 0 obj\n".encode("ascii"))
        buffer.extend(obj_body)
        buffer.extend(b"\nendobj\n")

    xref_pos = len(buffer)
    buffer.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buffer.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buffer.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    buffer.extend(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return bytes(buffer)


def render_schemes_pdf(items: list[dict[str, Any]]) -> bytes:
    """Render shortlisted/compared schemes into a structured, human-readable PDF report."""
    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines: list[str] = [
        "AI-Driven SchemeMatch - Shortlisted Schemes Report",
        f"Generated: {generated}",
        f"Disclaimer: {OFFICIAL_DISCLAIMER}",
        "-" * 88,
        "",
    ]

    if not items:
        lines.append("No shortlisted schemes found.")
        return _build_pdf_from_lines(lines)

    for idx, item in enumerate(items, start=1):
        lines.append(f"{idx}. {item['name']} ({item['code']})")
        lines.append(f"   Ministry: {item['ministry']} | Level: {item['level']} | State: {item.get('state') or 'Central'}")
        lines.append(f"   Benefit: {item['benefit_type']} - {item['benefit_amount']}")
        lines.append(f"   Last Verified: {item.get('last_verified') or 'Not yet verified'}")
        if item.get("eligibility_label"):
            lines.append(f"   Eligibility Label: {item['eligibility_label']}")
        if item.get("reasons"):
            for reason in item["reasons"][:4]:
                for wrapped in textwrap.wrap(f"Reason: {reason}", width=82):
                    lines.append(f"     {wrapped}")
        docs = item.get("documents") or []
        doc_str = ", ".join(docs) if docs else "Not stated in source"
        for wrapped in textwrap.wrap(f"Required Documents: {doc_str}", width=84):
            lines.append(f"   {wrapped}")
        lines.append(f"   Official Source URL: {item['official_url']}")
        lines.append("")

    return _build_pdf_from_lines(lines)
