"""Service powering grounded RAG chat with session memory and repository retrieval."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import User
from app.services import retrieval_service
from ml.chat import SessionMemoryStore, build_retrieval_query_with_memory, generate_chat_reply
from ml.llm_provider import LLMProvider, build_llm_provider
from ml.rag import RetrievedPassage

_chat_memory = SessionMemoryStore()


def get_chat_memory_store() -> SessionMemoryStore:
    """Return process-wide session-scoped chat memory store."""
    return _chat_memory


def handle_chat_turn(
    db: Session,
    *,
    current_user: User,
    message: str,
    session_id: str | None = None,
    state: str | None = None,
    language: str | None = None,
    llm: LLMProvider | None = None,
    memory: SessionMemoryStore | None = None,
) -> dict[str, Any]:
    """Retrieve grounded scheme chunks and produce a session-scoped chat response."""
    settings = get_settings()
    active_memory = memory or _chat_memory
    sid = session_id or str(uuid.uuid4())
    uid = str(current_user.id)
    lang = language or current_user.preferred_language or "en"

    history = active_memory.get_history(uid, sid)
    retrieval_query = build_retrieval_query_with_memory(message, history)

    hits, _degraded = retrieval_service.retrieve_schemes_semantic(
        db,
        retrieval_query,
        state=state,
        top_k_chunks=12,
        enable_bm25=settings.enable_bm25,
    )

    passages: list[RetrievedPassage] = []
    for hit in sorted(hits.values(), key=lambda h: h.semantic_score, reverse=True)[:4]:
        for chunk in hit.top_chunks[:2]:
            passages.append(
                RetrievedPassage(
                    chunk_id=chunk.chunk_id,
                    doc_title=str(chunk.metadata.get("doc_title") or chunk.metadata.get("scheme_name") or "Official Source"),
                    page=chunk.metadata.get("page"),
                    url=chunk.metadata.get("url"),
                    content=chunk.content,
                )
            )

    active_llm = llm or build_llm_provider(
        settings.llm_provider,
        ollama_base_url=settings.ollama_base_url,
        ollama_model=settings.ollama_model,
        openai_base_url=settings.openai_compat_base_url,
        openai_api_key=settings.openai_compat_api_key,
        openai_model=settings.openai_compat_model,
    )

    reply = generate_chat_reply(
        session_id=sid,
        user_id=uid,
        raw_message=message,
        passages=passages,
        history=history,
        memory=active_memory,
        llm=active_llm,
        language=lang,
    )
    return {
        "session_id": reply.session_id,
        "answer": reply.answer,
        "citations": reply.citations,
        "out_of_scope": reply.out_of_scope,
        "prompt_injection_detected": reply.prompt_injection_detected,
        "grounded": reply.grounded,
        "mode": reply.mode,
    }
