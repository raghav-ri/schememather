"""ORM model exports so Alembic metadata discovers all tables."""

from app.models.profile import EntrepreneurProfile
from app.models.recommendation import (
    AuditLog,
    EvaluationRun,
    Feedback,
    Notification,
    Recommendation,
    SavedScheme,
)
from app.models.scheme import (
    DocumentRequired,
    EligibilityCriterion,
    Scheme,
    SchemeChunk,
    SchemeLevel,
    SchemeStatus,
    SchemeVersion,
    SourceDocument,
)
from app.models.user import RefreshToken, User, UserRole

__all__ = [
    "AuditLog",
    "DocumentRequired",
    "EligibilityCriterion",
    "EntrepreneurProfile",
    "EvaluationRun",
    "Feedback",
    "Notification",
    "Recommendation",
    "RefreshToken",
    "SavedScheme",
    "Scheme",
    "SchemeChunk",
    "SchemeLevel",
    "SchemeStatus",
    "SchemeVersion",
    "SourceDocument",
    "User",
    "UserRole",
]
