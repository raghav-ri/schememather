"""API v1 router registration."""

from fastapi import APIRouter

from app.api.v1.endpoints import (
    admin_ingestion,
    admin_schemes,
    auth,
    chat,
    engagement,
    health,
    me,
    profiles,
    recommendations,
    rules,
    schemes,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(profiles.router)
api_router.include_router(schemes.router)
api_router.include_router(rules.router)
api_router.include_router(recommendations.router)
api_router.include_router(chat.router)
api_router.include_router(engagement.router)
api_router.include_router(admin_schemes.router)
api_router.include_router(admin_ingestion.router)
