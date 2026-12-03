"""Health and RBAC status endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import require_roles
from app.db.session import get_db
from app.models import User, UserRole

router = APIRouter(tags=["health"])


@router.get("/health", summary="Service and database health check")
def health_check(db: Session = Depends(get_db)) -> dict[str, str]:
    """Verify API responsiveness and database connectivity."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


@router.get(
    "/admin/status",
    summary="Admin RBAC verification endpoint",
)
def admin_status(current_user: User = Depends(require_roles(UserRole.ADMIN))) -> dict[str, str]:
    """Verify admin RBAC access."""
    return {"status": "ok", "role": current_user.role}
