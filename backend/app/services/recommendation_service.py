"""Recommendation orchestration: rules + hybrid retrieval + need-fit ranking + persistence."""

from __future__ import annotations

import time
import uuid
from dataclasses import asdict
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.models import (
    EntrepreneurProfile,
    Recommendation,
    Scheme,
    SchemeStatus,
    User,
    UserRole,
)
from app.schemas.recommendation import (
    RecommendationBatchResponse,
    RecommendationFilter,
    RecommendationItemResponse,
    RecommendationRequest,
    WhatIfDeltaItem,
    WhatIfRequest,
    WhatIfResponse,
)
from app.schemas.scheme import OFFICIAL_DISCLAIMER
from app.services import profile_service, retrieval_service, rule_service
from ml.embeddings import EmbeddingProvider
from ml.llm_provider import LLMProvider, build_llm_provider
from ml.prompt_guard import sanitize_untrusted_text
from ml.rag import RetrievedPassage, generate_grounded_explanation
from ml.ranker import RankCandidate, RankWeights, compute_need_fit, rank_candidates

ALLOWED_WHAT_IF_FIELDS = {
    "gender",
    "age",
    "social_category",
    "is_minority",
    "disability_status",
    "state",
    "district",
    "area_type",
    "business_sector",
    "business_stage",
    "annual_turnover",
    "funding_need",
    "registration_status",
    "documents_held",
}


def _load_filtered_active_schemes(
    db: Session,
    filters: RecommendationFilter,
) -> list[Scheme]:
    """Load active schemes matching all specified AND filters (FR16)."""
    stmt = (
        select(Scheme)
        .where(Scheme.status == SchemeStatus.ACTIVE.value)
        .options(
            selectinload(Scheme.criteria),
            selectinload(Scheme.documents_required),
        )
    )
    if filters.state:
        stmt = stmt.where((Scheme.state == filters.state) | (Scheme.state.is_(None)))
    if filters.level:
        stmt = stmt.where(Scheme.level == filters.level)
    if filters.benefit_type:
        stmt = stmt.where(Scheme.benefit_type == filters.benefit_type)

    schemes = list(db.execute(stmt).scalars().all())
    if filters.sector:
        sector_lower = filters.sector.strip().lower()
        schemes = [
            s
            for s in schemes
            if any(
                tag.strip().lower() in {sector_lower, "all"}
                for tag in (s.sector_tags or [])
            )
        ]
    return schemes


def _build_query_text(profile_dict: dict[str, Any], need_text: str | None) -> str:
    parts = [
        str(profile_dict.get("business_sector") or ""),
        str(profile_dict.get("business_stage") or ""),
        str(profile_dict.get("state") or ""),
        str(profile_dict.get("social_category") or ""),
        str(profile_dict.get("area_type") or ""),
        str(need_text or ""),
    ]
    return " ".join(p.strip() for p in parts if p and p.strip())


def _build_rag_or_template_explanation(
    scheme: Scheme,
    eligibility_label: str,
    criteria_results: list[dict[str, Any]],
    missing_info: list[dict[str, Any]],
    documents_checklist: list[dict[str, Any]],
    matched_chunks: list[dict[str, Any]],
    *,
    llm: LLMProvider | None,
    language: str,
) -> dict[str, Any]:
    """Generate grounded RAG explanation with automatic template fallback."""
    passages = [
        RetrievedPassage(
            chunk_id=ch["chunk_id"],
            doc_title=ch.get("doc_title") or scheme.name,
            page=ch.get("page"),
            url=ch.get("url") or scheme.official_url,
            content=ch.get("full_content") or ch.get("excerpt") or "",
        )
        for ch in matched_chunks
    ]
    return generate_grounded_explanation(
        llm=llm,
        scheme_name=scheme.name,
        eligibility_label=eligibility_label,
        benefit_type=scheme.benefit_type,
        benefit_amount=scheme.benefit_amount,
        application_mode=scheme.application_mode,
        official_url=scheme.official_url,
        application_steps=scheme.application_steps or [],
        criteria_results=criteria_results,
        missing_info=missing_info,
        documents_checklist=documents_checklist,
        passages=passages,
        language=language,
    )


def _compute_recommendations(
    db: Session,
    *,
    profile: EntrepreneurProfile,
    profile_dict: dict[str, Any],
    need_text: str | None,
    filters: RecommendationFilter,
    top_k: int,
    mode: str,
    persist: bool,
    user_id: uuid.UUID,
    embedder: EmbeddingProvider | None = None,
    llm: LLMProvider | None = None,
) -> RecommendationBatchResponse:
    started = time.perf_counter()
    settings = get_settings()
    active_llm = llm or build_llm_provider(
        settings.llm_provider,
        ollama_base_url=settings.ollama_base_url,
        ollama_model=settings.ollama_model,
        openai_base_url=settings.openai_compat_base_url,
        openai_api_key=settings.openai_compat_api_key,
        openai_model=settings.openai_compat_model,
    )

    active_schemes = _load_filtered_active_schemes(db, filters)
    query_text = _build_query_text(profile_dict, need_text)

    semantic_hits = {}
    degraded_notice: str | None = None
    rules_only = mode == "rules_only"

    if not rules_only and query_text and active_schemes:
        semantic_hits, degraded = retrieval_service.retrieve_schemes_semantic(
            db,
            query_text,
            state=filters.state or profile_dict.get("state"),
            level=filters.level,
            enable_bm25=settings.enable_bm25,
            embedder=embedder,
        )
        if degraded:
            if not semantic_hits:
                rules_only = True
                degraded_notice = (
                    "Semantic embeddings unavailable; showing deterministic rules-only ranking."
                )
            else:
                degraded_notice = (
                    "Semantic embeddings unavailable; using lexical BM25 fallback with rules."
                )

    weights = RankWeights(
        eligibility=settings.rank_weight_eligibility,
        semantic=settings.rank_weight_semantic,
        need_fit=settings.rank_weight_need_fit,
    ).normalized()

    candidates: list[RankCandidate] = []
    for scheme in active_schemes:
        rule_eval = rule_service.evaluate_profile_for_scheme(profile_dict, scheme)
        hit = semantic_hits.get(str(scheme.id))
        sem_score = hit.semantic_score if hit else 0.0
        need_fit = compute_need_fit(
            profile_dict,
            benefit_amount_min=scheme.benefit_amount_min,
            benefit_amount_max=scheme.benefit_amount_max,
            sector_tags=scheme.sector_tags,
            stage_tags=scheme.stage_tags,
        )
        matched_chunks = (
            [
                {
                    "chunk_id": c.chunk_id,
                    "score": c.score,
                    "page": c.metadata.get("page"),
                    "doc_title": c.metadata.get("doc_title"),
                    "url": c.metadata.get("url") or scheme.official_url,
                    "excerpt": c.content[:280],
                    "full_content": c.content,
                }
                for c in hit.top_chunks
            ]
            if hit
            else []
        )

        criteria_dicts = [asdict(c) for c in rule_eval.criteria_results]
        missing_dicts = [asdict(m) for m in rule_eval.missing_info]
        doc_dicts = [asdict(d) for d in rule_eval.documents_checklist]
        explanation = _build_rag_or_template_explanation(
            scheme,
            rule_eval.eligibility_label,
            criteria_dicts,
            missing_dicts,
            doc_dicts,
            matched_chunks,
            llm=active_llm if not rules_only else None,
            language=profile.preferred_language or "en",
        )
        public_chunks = [
            {k: v for k, v in ch.items() if k != "full_content"}
            for ch in matched_chunks
        ]

        candidates.append(
            RankCandidate(
                scheme_id=str(scheme.id),
                scheme_code=scheme.code,
                scheme_name=scheme.name,
                eligibility_label=rule_eval.eligibility_label,
                rule_score=rule_eval.rule_score,
                semantic_score=sem_score,
                need_fit_score=need_fit,
                payload={
                    "scheme": scheme,
                    "readiness": rule_eval.application_readiness_score,
                    "criteria_results": criteria_dicts,
                    "missing_info": missing_dicts,
                    "documents_checklist": doc_dicts,
                    "matched_chunks": public_chunks,
                    "explanation": explanation,
                },
            )
        )

    ranked = rank_candidates(candidates, weights=weights, rules_only=rules_only)[:top_k]
    elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
    request_id = uuid.uuid4()

    items: list[RecommendationItemResponse] = []
    for item in ranked:
        scheme_obj: Scheme = item.payload["scheme"]
        rec_id: uuid.UUID | None = None
        if persist:
            rec_row = Recommendation(
                request_id=request_id,
                profile_id=profile.id,
                user_id=user_id,
                scheme_id=scheme_obj.id,
                eligibility_label=item.eligibility_label,
                rule_score=item.rule_score,
                semantic_score=item.semantic_score,
                need_fit_score=item.need_fit_score,
                final_score=item.final_score,
                criteria_results=item.payload["criteria_results"],
                explanation=item.payload["explanation"],
                missing_info=item.payload["missing_info"],
                documents_checklist=item.payload["documents_checklist"],
                latency_ms=elapsed_ms,
            )
            db.add(rec_row)
            db.flush()
            rec_id = rec_row.id

        items.append(
            RecommendationItemResponse(
                recommendation_id=rec_id,
                rank=item.rank,
                scheme_id=scheme_obj.id,
                scheme_code=scheme_obj.code,
                scheme_name=scheme_obj.name,
                ministry=scheme_obj.ministry,
                level=scheme_obj.level,
                state=scheme_obj.state,
                benefit_type=scheme_obj.benefit_type,
                benefit_amount=scheme_obj.benefit_amount,
                application_mode=scheme_obj.application_mode,
                official_url=scheme_obj.official_url,
                last_verified=scheme_obj.last_verified,
                eligibility_label=item.eligibility_label,
                rule_score=item.rule_score,
                semantic_score=item.semantic_score,
                need_fit_score=item.need_fit_score,
                final_score=item.final_score,
                application_readiness_score=item.payload["readiness"],
                criteria_results=item.payload["criteria_results"],
                missing_info=item.payload["missing_info"],
                documents_checklist=item.payload["documents_checklist"],
                matched_chunks=item.payload["matched_chunks"],
                explanation=item.payload["explanation"],
                disclaimer=OFFICIAL_DISCLAIMER,
            )
        )

    if persist:
        db.commit()

    used_weights = (
        {"eligibility": 0.75, "semantic": 0.0, "need_fit": 0.25}
        if rules_only
        else {
            "eligibility": round(weights.eligibility, 4),
            "semantic": round(weights.semantic, 4),
            "need_fit": round(weights.need_fit, 4),
        }
    )

    return RecommendationBatchResponse(
        request_id=request_id,
        profile_id=profile.id,
        mode_used="rules_only" if rules_only else "hybrid",
        degraded_notice=degraded_notice,
        latency_ms=elapsed_ms,
        weights=used_weights,
        results=items,
    )


def generate_recommendations(
    db: Session,
    current_user: User,
    payload: RecommendationRequest,
    *,
    embedder: EmbeddingProvider | None = None,
    llm: LLMProvider | None = None,
) -> RecommendationBatchResponse:
    """Compute, rank, and persist scheme recommendations for an entrepreneur profile."""
    profile = profile_service.get_profile_or_404(db, current_user, payload.profile_id)
    profile_dict = rule_service.profile_orm_to_dict(profile)

    raw_need = payload.need_text if payload.need_text is not None else profile.need_text
    sanitized_need = sanitize_untrusted_text(raw_need).sanitized_text if raw_need else None

    return _compute_recommendations(
        db,
        profile=profile,
        profile_dict=profile_dict,
        need_text=sanitized_need,
        filters=payload.filters,
        top_k=payload.top_k,
        mode=payload.mode,
        persist=True,
        user_id=current_user.id,
        embedder=embedder,
        llm=llm,
    )


def get_recommendation_or_404(
    db: Session,
    current_user: User,
    recommendation_id: uuid.UUID,
) -> RecommendationItemResponse:
    """Fetch a persisted recommendation by ID enforcing owner/helper/admin access."""
    rec = db.execute(
        select(Recommendation).where(Recommendation.id == recommendation_id)
    ).scalar_one_or_none()
    if rec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Recommendation not found"
        )
    if current_user.role != UserRole.ADMIN.value and rec.user_id != current_user.id:
        profile = db.get(EntrepreneurProfile, rec.profile_id)
        if not (
            profile
            and current_user.role == UserRole.HELPER.value
            and profile.created_by_helper_id == current_user.id
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions to view this recommendation",
            )

    scheme = db.get(Scheme, rec.scheme_id)
    if scheme is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheme not found")

    docs = rec.documents_checklist or []
    have_docs = sum(1 for d in docs if d.get("status") == "have")
    readiness = round((have_docs / len(docs)) * 100.0, 2) if docs else 100.0

    return RecommendationItemResponse(
        recommendation_id=rec.id,
        rank=1,
        scheme_id=scheme.id,
        scheme_code=scheme.code,
        scheme_name=scheme.name,
        ministry=scheme.ministry,
        level=scheme.level,
        state=scheme.state,
        benefit_type=scheme.benefit_type,
        benefit_amount=scheme.benefit_amount,
        application_mode=scheme.application_mode,
        official_url=scheme.official_url,
        last_verified=scheme.last_verified,
        eligibility_label=rec.eligibility_label,
        rule_score=rec.rule_score,
        semantic_score=rec.semantic_score,
        need_fit_score=rec.need_fit_score,
        final_score=rec.final_score,
        application_readiness_score=readiness,
        criteria_results=rec.criteria_results,
        missing_info=rec.missing_info,
        documents_checklist=rec.documents_checklist,
        matched_chunks=[],
        explanation=rec.explanation,
        disclaimer=OFFICIAL_DISCLAIMER,
    )


def simulate_what_if(
    db: Session,
    current_user: User,
    payload: WhatIfRequest,
) -> WhatIfResponse:
    """Simulate changing profile attributes in-memory and report eligibility/rank deltas."""
    profile = profile_service.get_profile_or_404(db, current_user, payload.profile_id)
    base_dict = rule_service.profile_orm_to_dict(profile)
    clean_overrides = {
        k: v for k, v in payload.overrides.items() if k in ALLOWED_WHAT_IF_FIELDS
    }
    after_dict = {**base_dict, **clean_overrides}

    before_batch = _compute_recommendations(
        db,
        profile=profile,
        profile_dict=base_dict,
        need_text=profile.need_text,
        filters=payload.filters,
        top_k=payload.top_k,
        mode="rules_only",
        persist=False,
        user_id=current_user.id,
    )
    after_batch = _compute_recommendations(
        db,
        profile=profile,
        profile_dict=after_dict,
        need_text=profile.need_text,
        filters=payload.filters,
        top_k=payload.top_k,
        mode="hybrid",
        persist=False,
        user_id=current_user.id,
    )

    before_map = {r.scheme_id: r for r in before_batch.results}
    deltas = []
    for item in after_batch.results:
        prev = before_map.get(item.scheme_id)
        prev_label = prev.eligibility_label if prev else None
        prev_rank = prev.rank if prev else None
        deltas.append(
            WhatIfDeltaItem(
                scheme_id=item.scheme_id,
                scheme_code=item.scheme_code,
                scheme_name=item.scheme_name,
                before_label=prev_label,
                after_label=item.eligibility_label,
                before_rank=prev_rank,
                after_rank=item.rank,
                changed=(prev_label != item.eligibility_label or prev_rank != item.rank),
            )
        )

    return WhatIfResponse(
        profile_id=profile.id,
        applied_overrides=clean_overrides,
        deltas=deltas,
        recommendations=after_batch,
    )
