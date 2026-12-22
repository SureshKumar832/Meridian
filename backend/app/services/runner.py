"""In-process research execution coordinator, SSE event broker, and DB persistence."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, select

from app.config import ResearchDepth, Settings, get_settings
from app.database.models import (
    AgentEvent,
    DocumentSummaryCache,
    FinalReport,
    ResearchIteration,
    ResearchSession,
    SourceRecord,
)
from app.database.session import get_session_factory
from app.graph.state import ResearchGraphState
from app.graph.workflow import WorkflowDependencies, build_research_graph
from app.schemas.research import DocumentSummary, ReportSection
from app.services.document_service import DocumentService
from app.services.llm_service import BaseLLMClient, GroqLLMClient
from app.services.search_service import SearchProvider, get_search_provider
from app.services.summarization import HierarchicalSummarizer
from app.utils.exceptions import ConfigurationError, ResearchCancelledError

logger = logging.getLogger(__name__)


class EventBroker:
    """Broadcasts operational SSE events to connected clients for each session."""

    def __init__(self) -> None:
        self._subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = {}

    def subscribe(self, session_id: str) -> asyncio.Queue[dict[str, Any]]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
        self._subscribers.setdefault(session_id, []).append(queue)
        return queue

    def unsubscribe(self, session_id: str, queue: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(session_id)
        if not subs:
            return
        if queue in subs:
            subs.remove(queue)
        if not subs:
            self._subscribers.pop(session_id, None)

    async def publish(self, session_id: str, payload: dict[str, Any]) -> None:
        for queue in list(self._subscribers.get(session_id, [])):
            try:
                queue.put_nowait(payload)
            except asyncio.QueueFull:
                try:
                    queue.get_nowait()
                    queue.put_nowait(payload)
                except Exception:
                    pass


class DBSummaryCache:
    """SQLAlchemy-backed cache for document summaries across sessions."""

    async def get(self, url_hash_key: str) -> DocumentSummary | None:
        factory = get_session_factory()
        async with factory() as db:
            row = await db.get(DocumentSummaryCache, url_hash_key)
            if not row:
                return None
            return DocumentSummary(
                source_code="CACHED",
                title=row.title,
                url=row.normalized_url,
                summary=row.summary,
                key_facts=list(row.key_facts or []),
                statistics=list(row.statistics or []),
            )

    async def set(self, url_hash_key: str, summary: DocumentSummary) -> None:
        factory = get_session_factory()
        async with factory() as db:
            existing = await db.get(DocumentSummaryCache, url_hash_key)
            if existing:
                return
            db.add(
                DocumentSummaryCache(
                    url_hash=url_hash_key,
                    normalized_url=summary.url[:1024],
                    title=summary.title[:512],
                    summary=summary.summary,
                    key_facts=summary.key_facts[:10],
                    statistics=summary.statistics[:8],
                )
            )
            await db.commit()


class ResearchRunner:
    """Manages active async research tasks cleanly on a single web service."""

    def __init__(self) -> None:
        self.broker = EventBroker()
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._cancel_flags: set[str] = set()

    def is_running(self, session_id: str) -> bool:
        task = self._tasks.get(session_id)
        return task is not None and not task.done()

    def request_cancel(self, session_id: str) -> None:
        self._cancel_flags.add(session_id)

    def start_session(
        self,
        session_id: str,
        *,
        settings: Settings | None = None,
        llm_override: BaseLLMClient | None = None,
        search_override: SearchProvider | None = None,
    ) -> asyncio.Task[None]:
        task = asyncio.create_task(
            self._execute(
                session_id,
                settings=settings or get_settings(),
                llm_override=llm_override,
                search_override=search_override,
            ),
            name=f"research-{session_id}",
        )
        self._tasks[session_id] = task
        task.add_done_callback(lambda _: self._cleanup(session_id))
        return task

    def _cleanup(self, session_id: str) -> None:
        self._tasks.pop(session_id, None)
        self._cancel_flags.discard(session_id)

    async def _execute(
        self,
        session_id: str,
        *,
        settings: Settings,
        llm_override: BaseLLMClient | None = None,
        search_override: SearchProvider | None = None,
    ) -> None:
        factory = get_session_factory()
        async with factory() as db:
            session_row = await db.get(ResearchSession, session_id)
            if session_row is None:
                return
            query = session_row.query
            scope = session_row.scope
            depth: ResearchDepth = session_row.depth  # type: ignore[assignment]
            session_row.status = "running"
            session_row.current_agent = "system"
            session_row.current_step_message = "Initializing multi-agent research engine..."
            session_row.progress_percent = 3
            await db.commit()

        profile = settings.get_depth_profile(depth)

        async def emit_event(
            agent: str,
            event_type: str,
            message: str,
            progress_percent: int | None,
            metadata: dict[str, Any] | None,
        ) -> None:
            now = datetime.now(timezone.utc)
            event_id = 0
            async with factory() as db:
                ev = AgentEvent(
                    session_id=session_id,
                    agent=agent,
                    event_type=event_type,
                    message=message,
                    metadata_json=metadata,
                    created_at=now,
                )
                db.add(ev)
                row = await db.get(ResearchSession, session_id)
                if row:
                    row.current_agent = agent
                    row.current_step_message = message
                    if progress_percent is not None:
                        row.progress_percent = max(row.progress_percent, min(100, progress_percent))
                    row.updated_at = now
                await db.commit()
                await db.refresh(ev)
                event_id = ev.id
                current_pct = row.progress_percent if row else (progress_percent or 0)

            await self.broker.publish(
                session_id,
                {
                    "id": event_id,
                    "session_id": session_id,
                    "agent": agent,
                    "event_type": event_type,
                    "message": message,
                    "progress_percent": current_pct,
                    "metadata": metadata,
                    "created_at": now.isoformat(),
                },
            )

        async def is_cancelled() -> bool:
            if session_id in self._cancel_flags:
                return True
            async with factory() as db:
                row = await db.get(ResearchSession, session_id)
                return bool(row and row.cancel_requested)

        llm_client: BaseLLMClient | None = None
        try:
            llm_client = llm_override or GroqLLMClient(settings)
            search_provider = search_override or get_search_provider(settings)
            document_service = DocumentService(
                timeout_seconds=settings.document_fetch_timeout_seconds,
                max_bytes=settings.max_document_bytes,
            )
            summarizer = HierarchicalSummarizer(
                llm=llm_client,
                token_manager=llm_client.token_manager,
                chunk_token_size=settings.chunk_token_size,
                chunk_token_overlap=settings.chunk_token_overlap,
                max_chunks_per_document=settings.max_chunks_per_document,
            )

            async with factory() as db:
                row = await db.get(ResearchSession, session_id)
                if row:
                    row.model_used = llm_client.model_name
                    row.max_iterations = profile.max_iterations
                    await db.commit()

            async def save_checkpoint(state: ResearchGraphState) -> None:
                async with factory() as db:
                    row = await db.get(ResearchSession, session_id)
                    if not row:
                        return
                    row.research_plan = state.get("research_plan")
                    row.completed_questions = list(state.get("completed_questions") or [])
                    row.pending_questions = list(state.get("pending_questions") or [])
                    row.findings_json = list(state.get("findings") or [])
                    row.verified_claims_json = [
                        f for f in (state.get("findings") or [])
                        if f.get("verification_status") in ("verified", "partially_verified")
                    ]
                    row.contradictions_json = list(state.get("contradictions") or [])
                    row.iteration_count = int(state.get("iteration_count") or 0)
                    row.search_request_count = int(state.get("search_request_count") or 0)
                    if llm_client is not None:
                        row.llm_call_count = llm_client.usage.call_count
                        row.prompt_tokens_used = llm_client.usage.prompt_tokens
                        row.completion_tokens_used = llm_client.usage.completion_tokens
                        row.estimated_cost_usd = llm_client.usage.estimated_cost_usd

                    # Upsert sources cleanly
                    sources_map: dict[str, dict[str, Any]] = state.get("sources_by_url") or {}
                    existing_res = await db.execute(
                        select(SourceRecord).where(SourceRecord.session_id == session_id)
                    )
                    existing_by_norm = {s.normalized_url: s for s in existing_res.scalars().all()}
                    for norm_url, sdata in sources_map.items():
                        rec = existing_by_norm.get(norm_url)
                        if rec is None:
                            rec = SourceRecord(
                                session_id=session_id,
                                source_code=sdata["source_code"],
                                title=str(sdata["title"])[:512],
                                url=sdata["url"],
                                normalized_url=norm_url[:1024],
                                domain=str(sdata["domain"])[:255],
                                source_tier=sdata.get("source_tier", "secondary"),
                                published_date=sdata.get("published_date"),
                                snippet=sdata.get("snippet"),
                                extracted_content=sdata.get("extracted_content"),
                                summary=sdata.get("summary"),
                                relevant_findings=list(sdata.get("relevant_findings") or []),
                                relevance_score=float(sdata.get("relevance_score") or 0.0),
                                verification_status=sdata.get("verification_status", "pending"),
                                verification_notes=sdata.get("verification_notes"),
                                is_outdated_or_undated=bool(sdata.get("is_outdated_or_undated")),
                                search_query=sdata.get("search_query"),
                            )
                            db.add(rec)
                        else:
                            rec.summary = sdata.get("summary") or rec.summary
                            rec.relevant_findings = list(sdata.get("relevant_findings") or rec.relevant_findings)
                            rec.relevance_score = float(sdata.get("relevance_score") or rec.relevance_score)
                            rec.verification_status = sdata.get("verification_status", rec.verification_status)
                            rec.verification_notes = sdata.get("verification_notes") or rec.verification_notes
                            rec.is_outdated_or_undated = bool(sdata.get("is_outdated_or_undated"))

                    # Sync iteration records
                    await db.execute(
                        delete(ResearchIteration).where(ResearchIteration.session_id == session_id)
                    )
                    for it in state.get("iterations_log") or []:
                        db.add(
                            ResearchIteration(
                                session_id=session_id,
                                iteration_number=int(it["iteration_number"]),
                                questions_targeted=list(it.get("questions_targeted") or []),
                                queries_executed=list(it.get("queries_executed") or []),
                                sources_collected=int(it.get("sources_collected") or 0),
                                findings_added=int(it.get("findings_added") or 0),
                                supervisor_decision=it.get("supervisor_decision"),
                                decision_rationale=it.get("decision_rationale"),
                                missing_dimensions=list(it.get("missing_dimensions") or []),
                                started_at=datetime.fromisoformat(it["started_at"]),
                                completed_at=(
                                    datetime.fromisoformat(it["completed_at"])
                                    if it.get("completed_at")
                                    else None
                                ),
                            )
                        )
                    await db.commit()

            async def save_section(section: ReportSection, all_sections: list[ReportSection]) -> None:
                async with factory() as db:
                    existing = await db.execute(
                        select(FinalReport).where(FinalReport.session_id == session_id)
                    )
                    rpt = existing.scalar_one_or_none()
                    serialized = [s.model_dump() for s in all_sections]
                    if rpt is None:
                        rpt = FinalReport(
                            session_id=session_id,
                            title=query[:512],
                            executive_summary=section.markdown if section.id == "executive-summary" else "",
                            sections_json=serialized,
                            markdown_content="",
                            references_json=[],
                            word_count=0,
                        )
                        db.add(rpt)
                    else:
                        rpt.sections_json = serialized
                        if section.id == "executive-summary":
                            rpt.executive_summary = section.markdown
                    await db.commit()

            deps = WorkflowDependencies(
                llm=llm_client,
                search_provider=search_provider,
                document_service=document_service,
                summarizer=summarizer,
                profile=profile,
                emit_event=emit_event,
                is_cancelled=is_cancelled,
                save_checkpoint=save_checkpoint,
                save_section=save_section,
                summary_cache=DBSummaryCache() if llm_override is None else None,
            )
            graph = build_research_graph(deps)

            initial_state: ResearchGraphState = {
                "session_id": session_id,
                "query": query,
                "scope": scope,
                "depth": depth,
                "max_iterations": profile.max_iterations,
                "started_monotonic": time.monotonic(),
            }
            recursion_limit = max(25, profile.max_iterations * 6 + 15)
            final_state = await graph.ainvoke(
                initial_state, config={"recursion_limit": recursion_limit}
            )

            report_data = final_state.get("report") or {}
            async with factory() as db:
                existing = await db.execute(
                    select(FinalReport).where(FinalReport.session_id == session_id)
                )
                rpt = existing.scalar_one_or_none()
                if rpt is None:
                    rpt = FinalReport(
                        session_id=session_id,
                        title=str(report_data.get("title") or query)[:512],
                        executive_summary=report_data.get("executive_summary", ""),
                        sections_json=list(report_data.get("sections") or []),
                        markdown_content=report_data.get("markdown_content", ""),
                        references_json=list(report_data.get("references") or []),
                        word_count=int(report_data.get("word_count") or 0),
                    )
                    db.add(rpt)
                else:
                    rpt.title = str(report_data.get("title") or rpt.title)[:512]
                    rpt.executive_summary = report_data.get("executive_summary", "")
                    rpt.sections_json = list(report_data.get("sections") or [])
                    rpt.markdown_content = report_data.get("markdown_content", "")
                    rpt.references_json = list(report_data.get("references") or [])
                    rpt.word_count = int(report_data.get("word_count") or 0)

                row = await db.get(ResearchSession, session_id)
                if row:
                    row.status = "completed"
                    row.progress_percent = 100
                    row.current_agent = "report_writer"
                    row.current_step_message = "Report completed."
                    row.completed_at = datetime.now(timezone.utc)
                    row.llm_call_count = llm_client.usage.call_count
                    row.prompt_tokens_used = llm_client.usage.prompt_tokens
                    row.completion_tokens_used = llm_client.usage.completion_tokens
                    row.estimated_cost_usd = llm_client.usage.estimated_cost_usd
                await db.commit()

            await self.broker.publish(
                session_id,
                {
                    "id": -1,
                    "session_id": session_id,
                    "agent": "system",
                    "event_type": "done",
                    "message": "Research workflow finished.",
                    "progress_percent": 100,
                    "metadata": {"status": "completed"},
                    "created_at": datetime.now(timezone.utc).isoformat(),
                },
            )

        except ResearchCancelledError:
            logger.info("Research session %s cancelled.", session_id)
            async with factory() as db:
                row = await db.get(ResearchSession, session_id)
                if row:
                    row.status = "cancelled"
                    row.current_step_message = "Research cancelled by user."
                    row.completed_at = datetime.now(timezone.utc)
                    await db.commit()
            await emit_event("system", "cancelled", "Research session cancelled by user.", None, None)
            await self.broker.publish(
                session_id,
                {
                    "id": -1,
                    "session_id": session_id,
                    "agent": "system",
                    "event_type": "done",
                    "message": "Research cancelled.",
                    "metadata": {"status": "cancelled"},
                    "created_at": datetime.now(timezone.utc).isoformat(),
                },
            )
        except ConfigurationError as exc:
            logger.error("Configuration error for session %s: %s", session_id, exc)
            await self._mark_failed(session_id, str(exc), emit_event, llm_client)
        except Exception as exc:
            logger.exception("Unhandled error in research session %s", session_id)
            await self._mark_failed(
                session_id, f"Research failed: {exc}", emit_event, llm_client
            )

    async def _mark_failed(
        self,
        session_id: str,
        message: str,
        emit_event,
        llm_client: BaseLLMClient | None,
    ) -> None:
        factory = get_session_factory()
        async with factory() as db:
            row = await db.get(ResearchSession, session_id)
            if row:
                row.status = "failed"
                row.error_message = message
                row.current_step_message = message
                row.completed_at = datetime.now(timezone.utc)
                if llm_client is not None:
                    row.llm_call_count = llm_client.usage.call_count
                    row.prompt_tokens_used = llm_client.usage.prompt_tokens
                    row.completion_tokens_used = llm_client.usage.completion_tokens
                    row.estimated_cost_usd = llm_client.usage.estimated_cost_usd
                await db.commit()
        await emit_event("system", "error", message, None, None)
        await self.broker.publish(
            session_id,
            {
                "id": -1,
                "session_id": session_id,
                "agent": "system",
                "event_type": "done",
                "message": message,
                "metadata": {"status": "failed"},
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )


research_runner = ResearchRunner()
