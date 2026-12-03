"""Helper bulk CSV profile import and batch recommendation service."""

from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.models import User
from app.schemas.profile import ProfileCreate
from app.schemas.recommendation import RecommendationRequest
from app.services import profile_service, recommendation_service

MAX_CSV_ROWS = 200


def _parse_bool(raw: str | None) -> bool | None:
    if raw is None or not raw.strip():
        return None
    val = raw.strip().lower()
    if val in {"true", "1", "yes", "y"}:
        return True
    if val in {"false", "0", "no", "n"}:
        return False
    return None


def _parse_float(raw: str | None) -> float | None:
    if raw is None or not raw.strip():
        return None
    try:
        return float(raw.strip())
    except ValueError:
        return None


def _parse_int(raw: str | None) -> int | None:
    if raw is None or not raw.strip():
        return None
    try:
        return int(float(raw.strip()))
    except ValueError:
        return None


async def import_profiles_csv(
    db: Session,
    current_user: User,
    file: UploadFile,
    *,
    run_recommendations: bool = True,
) -> dict[str, Any]:
    """Import entrepreneur profiles from CSV for helpers and optionally run batch matching."""
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CSV file is empty")

    text = raw_bytes.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CSV missing header row")

    created_profiles: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    for row_idx, row in enumerate(reader, start=1):
        if row_idx > MAX_CSV_ROWS:
            break
        try:
            docs_raw = row.get("documents_held") or ""
            docs = [d.strip() for d in docs_raw.replace(";", ",").split(",") if d.strip()]
            payload = ProfileCreate(
                profile_name=row.get("profile_name") or f"Client #{row_idx}",
                gender=(row.get("gender") or "").strip() or None,  # type: ignore[arg-type]
                age=_parse_int(row.get("age")),
                social_category=(row.get("social_category") or "").strip() or None,  # type: ignore[arg-type]
                is_minority=_parse_bool(row.get("is_minority")),
                disability_status=_parse_bool(row.get("disability_status")),
                state=(row.get("state") or "").strip() or None,
                district=(row.get("district") or "").strip() or None,
                area_type=(row.get("area_type") or "").strip() or None,  # type: ignore[arg-type]
                business_sector=(row.get("business_sector") or "").strip() or None,
                business_stage=(row.get("business_stage") or "").strip() or None,  # type: ignore[arg-type]
                annual_turnover=_parse_float(row.get("annual_turnover")),
                funding_need=_parse_float(row.get("funding_need")),
                registration_status=(row.get("registration_status") or "").strip() or None,
                documents_held=docs,
                need_text=(row.get("need_text") or "").strip()[:1000] or None,
                preferred_language=(row.get("preferred_language") or "en").strip() or "en",  # type: ignore[arg-type]
                consent_accepted=True,
                is_helper_managed=True,
            )
            profile = profile_service.create_profile(db, current_user, payload)
            entry: dict[str, Any] = {
                "row": row_idx,
                "profile_id": str(profile.id),
                "profile_name": profile.profile_name,
            }
            if run_recommendations:
                batch = recommendation_service.generate_recommendations(
                    db,
                    current_user,
                    RecommendationRequest(profile_id=profile.id, top_k=5),
                )
                entry["top_recommendations"] = [
                    {
                        "scheme_code": r.scheme_code,
                        "scheme_name": r.scheme_name,
                        "eligibility_label": r.eligibility_label,
                        "final_score": r.final_score,
                    }
                    for r in batch.results
                ]
            created_profiles.append(entry)
        except Exception as exc:
            errors.append({"row": row_idx, "error": str(exc)})

    return {
        "imported_count": len(created_profiles),
        "error_count": len(errors),
        "profiles": created_profiles,
        "errors": errors,
    }
