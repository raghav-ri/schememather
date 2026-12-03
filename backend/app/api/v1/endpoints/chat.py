"""Grounded RAG chat endpoint (/api/v1/chat)."""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import User
from app.services import chat_service

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatRequest(BaseModel):
    """Chat question with optional session ID and filters."""

    message: str = Field(min_length=2, max_length=1000)
    session_id: str | None = Field(default=None, max_length=64)
    state: str | None = None
    language: Literal["en", "hi", "pa"] | None = None


class ChatResponse(BaseModel):
    """Grounded chat reply with source citations and safety flags."""

    session_id: str
    answer: str
    citations: list[dict]
    out_of_scope: bool
    prompt_injection_detected: bool
    grounded: bool
    mode: str


@router.post(
    "",
    response_model=ChatResponse,
    summary="Ask follow-up questions grounded in the scheme repository",
)
def chat_with_repository(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatResponse:
    """Answer scheme questions citing indexed sources and refusing out-of-scope queries."""
    result = chat_service.handle_chat_turn(
        db,
        current_user=current_user,
        message=payload.message,
        session_id=payload.session_id,
        state=payload.state,
        language=payload.language,
    )
    return ChatResponse(**result)
