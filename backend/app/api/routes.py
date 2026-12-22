"""REST and SSE API routes for Autonomous Research Analyst."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import AsyncGenerator
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings, get_settings
from app.database.models import (
    AgentEvent,
    FinalReport,
    ResearchIteration,
    ResearchSession,
    SourceRecord,
)
from app.database.session import get_db, get_session_factory
from app.schemas.api import (
    AgentEventResponse,
    DashboardStatsResponse,
    IterationResponse,
    ReportResponse,
    ReportSectionResponse,
    ResearchProgressResponse,
    ResearchSessionDetail,
    ResearchSessionSummary,
    ResearchStatusResponse,
    SourceResponse,
    StartResearchRequest,
    StartResearchResponse,
)
from app.services.report_service import generate_pdf_bytes
from app.services.runner import research_runner

router = APIRouter(prefix="/api", tags=["research"])


def _safe_filename(title: str, ext: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", title or "research-report").strip("-").lower()
    return f"{slug[:64] or 'research-report'}.{ext}"


def _serialize_iteration(it: ResearchIteration) -> IterationResponse:
    return IterationResponse(
        iteration_number=it.iteration_number,
        questions_targeted=list(it.questions_targeted or []),
        queries_executed=list(it.queries_executed or []),
        sources_collected=it.sources_collected,
        findings_added=it.findings_added,
        supervisor_decision=it.supervisor_decision,
        decision_rationale=it.decision_rationale,
        missing_dimensions=list(it.missing_dimensions or []),
        started_at=it.started_at,
        completed_at=it.completed_at,
    )


def _serialize_event(ev: AgentEvent) -> AgentEventResponse:
    return AgentEventResponse(
        id=ev.id,
        agent=ev.agent,
        event_type=ev.event_type,
        message=ev.message,
        metadata=ev.metadata_json,
        created_at=ev.created_at,
    )


def _validate_live_configuration(settings: Settings) -> None:
    missing: list[str] = []
    if not settings.groq_api_key.strip():
        missing.append("GROQ_API_KEY")
    if not settings.groq_model.strip():
        missing.append("GROQ_MODEL")
    if settings.search_provider.strip().lower() == "tavily" and not settings.tavily_api_key.strip():
        missing.append("TAVILY_API_KEY")
    if missing:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Live research requires missing environment variable(s): "
                + ", ".join(missing)
                + ". Copy .env.example to .env, configure these values, and restart the backend."
            ),
        )


@router.get("/stats", response_model=DashboardStatsResponse)
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DashboardStatsResponse:
    total_sessions = (await db.execute(select(func.count(ResearchSession.id)))).scalar() or 0
    completed_sessions = (
        await db.execute(
            select(func.count(ResearchSession.id)).where(ResearchSession.status == "completed")
        )
    ).scalar() or 0
    running_sessions = (
        await db.execute(
            select(func.count(ResearchSession.id)).where(
                ResearchSession.status.in_(["queued", "running"])
            )
        )
    ).scalar() or 0
    total_sources = (await db.execute(select(func.count(SourceRecord.id)))).scalar() or 0
    prompt_sum = (await db.execute(select(func.coalesce(func.sum(ResearchSession.prompt_tokens_used), 0)))).scalar() or 0
    comp_sum = (await db.execute(select(func.coalesce(func.sum(ResearchSession.completion_tokens_used), 0)))).scalar() or 0

    avg_sources = round(total_sources / completed_sessions, 1) if completed_sessions else 0.0
    return DashboardStatsResponse(
        total_sessions=int(total_sessions),
        completed_sessions=int(completed_sessions),
        running_sessions=int(running_sessions),
        total_sources_collected=int(total_sources),
        total_tokens_used=int(prompt_sum + comp_sum),
        avg_sources_per_report=avg_sources,
        llm_configured=settings.llm_configured,
        search_configured=settings.search_configured,
        configured_model=settings.groq_model.strip(),
        search_provider=settings.search_provider.strip().lower(),
        database_backend="sqlite" if settings.is_sqlite else "postgresql",
        max_context_tokens=settings.max_context_tokens,
        max_output_tokens=settings.max_output_tokens,
    )


@router.get("/research", response_model=list[ResearchSessionSummary])
async def list_research_sessions(
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=30, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[ResearchSessionSummary]:
    stmt = select(ResearchSession).order_by(desc(ResearchSession.created_at)).limit(limit)
    if q and q.strip():
        like = f"%{q.strip()}%"
        stmt = (
            select(ResearchSession)
            .where(or_(ResearchSession.query.ilike(like), ResearchSession.scope.ilike(like)))
            .order_by(desc(ResearchSession.created_at))
            .limit(limit)
        )
    rows = (await db.execute(stmt)).scalars().all()
    return [
        ResearchSessionSummary(
            research_id=r.id,
            query=r.query,
            scope=r.scope,
            depth=r.depth,
            status=r.status,
            progress_percent=r.progress_percent,
            sources_count=len(r.sources),
            iteration_count=r.iteration_count,
            max_iterations=r.max_iterations,
            word_count=r.report.word_count if r.report else 0,
            model_used=r.model_used,
            created_at=r.created_at,
            completed_at=r.completed_at,
        )
        for r in rows
    ]


@router.post("/research/start", response_model=StartResearchResponse, status_code=status.HTTP_202_ACCEPTED)
async def start_research(
    payload: StartResearchRequest,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StartResearchResponse:
    _validate_live_configuration(settings)
    profile = settings.get_depth_profile(payload.depth)
    research_id = str(uuid.uuid4())
    session_row = ResearchSession(
        id=research_id,
        query=payload.query.strip(),
        scope=payload.scope.strip() if payload.scope and payload.scope.strip() else None,
        depth=payload.depth,
        status="queued",
        current_agent="system",
        current_step_message="Queued for autonomous multi-agent execution.",
        progress_percent=0,
        max_iterations=profile.max_iterations,
        model_used=settings.groq_model.strip(),
    )
    db.add(session_row)
    db.add(
        AgentEvent(
            session_id=research_id,
            agent="system",
            event_type="queued",
            message=f"Research session created ({payload.depth} depth, up to {profile.max_iterations} iterations).",
            metadata_json={"depth": payload.depth, "max_iterations": profile.max_iterations},
        )
    )
    await db.commit()

    research_runner.start_session(research_id, settings=settings)

    return StartResearchResponse(
        research_id=research_id,
        status="queued",
        depth=payload.depth,
        max_iterations=profile.max_iterations,
        message="Research session started successfully.",
    )


@router.get("/research/{research_id}", response_model=ResearchSessionDetail)
async def get_research_session(
    research_id: str,
    db: AsyncSession = Depends(get_db),
) -> ResearchSessionDetail:
    row = await db.get(ResearchSession, research_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research session not found.")

    iterations = sorted(row.iterations, key=lambda i: i.iteration_number)
    return ResearchSessionDetail(
        research_id=row.id,
        query=row.query,
        scope=row.scope,
        depth=row.depth,
        status=row.status,
        current_agent=row.current_agent,
        current_step_message=row.current_step_message,
        progress_percent=row.progress_percent,
        research_plan=row.research_plan,
        completed_questions=list(row.completed_questions or []),
        pending_questions=list(row.pending_questions or []),
        findings=list(row.findings_json or []),
        verified_claims=list(row.verified_claims_json or []),
        contradictions=list(row.contradictions_json or []),
        iteration_count=row.iteration_count,
        max_iterations=row.max_iterations,
        search_request_count=row.search_request_count,
        llm_call_count=row.llm_call_count,
        prompt_tokens_used=row.prompt_tokens_used,
        completion_tokens_used=row.completion_tokens_used,
        estimated_cost_usd=row.estimated_cost_usd,
        model_used=row.model_used,
        error_message=row.error_message,
        sources_count=len(row.sources),
        iterations=[_serialize_iteration(it) for it in iterations],
        has_report=row.report is not None and bool(row.report.markdown_content),
        created_at=row.created_at,
        updated_at=row.updated_at,
        completed_at=row.completed_at,
    )


@router.get("/research/{research_id}/status", response_model=ResearchStatusResponse)
async def get_research_status(
    research_id: str,
    db: AsyncSession = Depends(get_db),
) -> ResearchStatusResponse:
    row = await db.get(ResearchSession, research_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research session not found.")
    return ResearchStatusResponse(
        research_id=row.id,
        status=row.status,
        current_agent=row.current_agent,
        current_step_message=row.current_step_message,
        progress_percent=row.progress_percent,
        iteration_count=row.iteration_count,
        max_iterations=row.max_iterations,
        sources_count=len(row.sources),
        verified_claims_count=len(row.verified_claims_json or []),
        contradictions_count=len(row.contradictions_json or []),
        search_request_count=row.search_request_count,
        llm_call_count=row.llm_call_count,
        prompt_tokens_used=row.prompt_tokens_used,
        completion_tokens_used=row.completion_tokens_used,
        estimated_cost_usd=row.estimated_cost_usd,
        error_message=row.error_message,
        updated_at=row.updated_at,
        completed_at=row.completed_at,
    )


@router.get("/research/{research_id}/progress", response_model=ResearchProgressResponse)
async def get_research_progress(
    research_id: str,
    db: AsyncSession = Depends(get_db),
) -> ResearchProgressResponse:
    row = await db.get(ResearchSession, research_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research session not found.")
    events = sorted(row.events, key=lambda e: e.id)
    iterations = sorted(row.iterations, key=lambda i: i.iteration_number)
    return ResearchProgressResponse(
        research_id=row.id,
        status=row.status,
        progress_percent=row.progress_percent,
        current_agent=row.current_agent,
        events=[_serialize_event(ev) for ev in events],
        iterations=[_serialize_iteration(it) for it in iterations],
    )


@router.get("/research/{research_id}/stream")
async def stream_research_events(research_id: str) -> StreamingResponse:
    """Server-Sent Events stream for real-time operational research progress."""
    factory = get_session_factory()
    async with factory() as db:
        row = await db.get(ResearchSession, research_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Research session not found.")
        initial_events = [
            {
                "id": ev.id,
                "session_id": research_id,
                "agent": ev.agent,
                "event_type": ev.event_type,
                "message": ev.message,
                "progress_percent": row.progress_percent,
                "metadata": ev.metadata_json,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in sorted(row.events, key=lambda e: e.id)
        ]
        current_status = row.status

    async def event_generator() -> AsyncGenerator[str, None]:
        queue = research_runner.broker.subscribe(research_id)
        seen_ids: set[int] = set()
        try:
            # Replay stored events first so reconnects never miss history
            for ev in initial_events:
                seen_ids.add(ev["id"])
                yield f"data: {json.dumps(ev)}\n\n"

            if current_status in ("completed", "failed", "cancelled"):
                done_payload = {
                    "id": -1,
                    "session_id": research_id,
                    "agent": "system",
                    "event_type": "done",
                    "message": f"Session {current_status}.",
                    "metadata": {"status": current_status},
                    "created_at": datetime.now(timezone.utc).isoformat(),
                }
                yield f"data: {json.dumps(done_payload)}\n\n"
                return

            while True:
                try:
                    ev = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue

                ev_id = int(ev.get("id", -1))
                if ev_id != -1 and ev_id in seen_ids:
                    continue
                if ev_id != -1:
                    seen_ids.add(ev_id)
                yield f"data: {json.dumps(ev)}\n\n"
                if ev.get("event_type") == "done":
                    return
        finally:
            research_runner.broker.unsubscribe(research_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/research/{research_id}/sources", response_model=list[SourceResponse])
async def get_research_sources(
    research_id: str,
    db: AsyncSession = Depends(get_db),
) -> list[SourceResponse]:
    row = await db.get(ResearchSession, research_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research session not found.")

    def _code_key(s: SourceRecord) -> int:
        digits = s.source_code[1:]
        return int(digits) if digits.isdigit() else 9999

    sources = sorted(row.sources, key=_code_key)
    return [
        SourceResponse(
            id=s.id,
            source_code=s.source_code,
            title=s.title,
            url=s.url,
            domain=s.domain,
            source_tier=s.source_tier,
            published_date=s.published_date,
            retrieved_at=s.retrieved_at,
            snippet=s.snippet,
            summary=s.summary,
            relevant_findings=list(s.relevant_findings or []),
            relevance_score=s.relevance_score,
            verification_status=s.verification_status,
            verification_notes=s.verification_notes,
            is_outdated_or_undated=s.is_outdated_or_undated,
        )
        for s in sources
    ]


@router.get("/research/{research_id}/report", response_model=ReportResponse)
async def get_research_report(
    research_id: str,
    db: AsyncSession = Depends(get_db),
) -> ReportResponse:
    row = await db.get(ResearchSession, research_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research session not found.")
    res = await db.execute(select(FinalReport).where(FinalReport.session_id == research_id))
    report = res.scalar_one_or_none()
    if report is None or not report.markdown_content:
        raise HTTPException(
            status_code=404, detail="Report is not ready yet for this research session."
        )
    return ReportResponse(
        research_id=research_id,
        title=report.title,
        executive_summary=report.executive_summary,
        sections=[ReportSectionResponse(**s) for s in (report.sections_json or [])],
        markdown_content=report.markdown_content,
        references=list(report.references_json or []),
        word_count=report.word_count,
        created_at=report.created_at,
    )


@router.get("/research/{research_id}/download/markdown")
async def download_report_markdown(
    research_id: str,
    db: AsyncSession = Depends(get_db),
) -> Response:
    res = await db.execute(select(FinalReport).where(FinalReport.session_id == research_id))
    report = res.scalar_one_or_none()
    if report is None or not report.markdown_content:
        raise HTTPException(status_code=404, detail="Completed report not found.")
    filename = _safe_filename(report.title, "md")
    return Response(
        content=report.markdown_content.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/research/{research_id}/download/pdf")
async def download_report_pdf(
    research_id: str,
    db: AsyncSession = Depends(get_db),
) -> Response:
    row = await db.get(ResearchSession, research_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research session not found.")
    res = await db.execute(select(FinalReport).where(FinalReport.session_id == research_id))
    report = res.scalar_one_or_none()
    if report is None or not report.markdown_content:
        raise HTTPException(status_code=404, detail="Completed report not found.")
    pdf_bytes = generate_pdf_bytes(
        title=report.title,
        query=row.query,
        markdown_content=report.markdown_content,
        references=list(report.references_json or []),
    )
    filename = _safe_filename(report.title, "pdf")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/research/{research_id}/cancel")
async def cancel_research(
    research_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    row = await db.get(ResearchSession, research_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research session not found.")
    if row.status in ("completed", "failed", "cancelled"):
        return {"research_id": research_id, "status": row.status, "message": "Session is already finalized."}

    row.cancel_requested = True
    row.current_step_message = "Cancellation requested — stopping after current step..."
    await db.commit()
    research_runner.request_cancel(research_id)
    return {
        "research_id": research_id,
        "status": "cancelling",
        "message": "Cancellation requested.",
    }


@router.delete("/research/{research_id}", status_code=status.HTTP_200_OK)
async def delete_research_session(
    research_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    row = await db.get(ResearchSession, research_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Research session not found.")
    if research_runner.is_running(research_id):
        research_runner.request_cancel(research_id)
    await db.delete(row)
    await db.commit()
    return {"research_id": research_id, "status": "deleted"}
