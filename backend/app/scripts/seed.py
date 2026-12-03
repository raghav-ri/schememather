"""Idempotent seed loader for TO_VERIFY pilot schemes and synthetic test profiles."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import EntrepreneurProfile, Scheme, User, UserRole
from app.schemas.scheme import SchemeCreate
from app.services.scheme_service import create_scheme

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
DEFAULT_TEMPLATE_PATH = DATA_DIR / "pilot_schemes_template.json"
DEFAULT_SYNTHETIC_PATH = DATA_DIR / "synthetic_profiles.json"


def load_pilot_schemes(
    db: Session,
    template_path: Path = DEFAULT_TEMPLATE_PATH,
    actor_id: Any = None,
) -> dict[str, int]:
    """Idempotently load pilot scheme templates into the database by scheme code."""
    raw = json.loads(template_path.read_text(encoding="utf-8"))
    items = raw.get("schemes", [])
    created = 0
    skipped = 0

    for item in items:
        existing = db.execute(
            select(Scheme).where(Scheme.code == item["code"])
        ).scalar_one_or_none()
        if existing is not None:
            skipped += 1
            continue

        payload = SchemeCreate.model_validate(item)
        create_scheme(db, payload, actor_id=actor_id)
        created += 1

    return {"created": created, "skipped": skipped, "total": len(items)}


def ensure_bootstrap_admin(db: Session) -> User | None:
    """Create a bootstrap admin account if configured via environment variables."""
    settings = get_settings()
    if not settings.bootstrap_admin_email or not settings.bootstrap_admin_password:
        return None
    existing = db.execute(
        select(User).where(User.email == settings.bootstrap_admin_email.lower())
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    admin = User(
        email=settings.bootstrap_admin_email.lower(),
        full_name="Bootstrap Admin",
        password_hash=hash_password(settings.bootstrap_admin_password),
        role=UserRole.ADMIN.value,
        consent_at=datetime.now(UTC),
    )
    db.add(admin)
    db.commit()
    db.refresh(admin)
    return admin


def load_synthetic_profiles(
    db: Session,
    owner_user: User,
    synthetic_path: Path = DEFAULT_SYNTHETIC_PATH,
) -> dict[str, int]:
    """Idempotently load synthetic entrepreneur test profiles marked is_synthetic=True."""
    raw = json.loads(synthetic_path.read_text(encoding="utf-8"))
    profiles = raw.get("profiles", [])
    existing_names = set(
        db.execute(
            select(EntrepreneurProfile.profile_name).where(
                EntrepreneurProfile.is_synthetic.is_(True)
            )
        )
        .scalars()
        .all()
    )

    created = 0
    skipped = 0
    now = datetime.now(UTC)
    for item in profiles:
        name = item["synthetic_id"]
        if name in existing_names:
            skipped += 1
            continue
        db.add(
            EntrepreneurProfile(
                user_id=owner_user.id,
                profile_name=name,
                gender=item.get("gender"),
                age=item.get("age"),
                social_category=item.get("social_category"),
                is_minority=item.get("is_minority"),
                disability_status=item.get("disability_status"),
                state=item.get("state"),
                district=item.get("district"),
                area_type=item.get("area_type"),
                business_sector=item.get("business_sector"),
                business_stage=item.get("business_stage"),
                annual_turnover=item.get("annual_turnover"),
                funding_need=item.get("funding_need"),
                registration_status=item.get("registration_status"),
                documents_held=item.get("documents_held", []),
                need_text=item.get("need_text"),
                preferred_language=item.get("preferred_language", "en"),
                consent_at=now,
                is_synthetic=True,
            )
        )
        created += 1

    db.commit()
    return {"created": created, "skipped": skipped, "total": len(profiles)}


def main() -> None:
    """CLI entrypoint to seed pilot scheme templates."""
    with SessionLocal() as db:
        admin = ensure_bootstrap_admin(db)
        result = load_pilot_schemes(db, actor_id=admin.id if admin else None)
        print(f"Pilot scheme seed complete: {result}")


if __name__ == "__main__":
    main()
