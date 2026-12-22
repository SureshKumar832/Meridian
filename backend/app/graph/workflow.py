"""LangGraph StateGraph orchestrating the five specialized research agents.

Workflow:
    planner -> supervisor_init -> researcher -> verifier -> supervisor_evaluate
        |-- YES (within limits) --> researcher
        |-- NO  ------------------> report_writer -> END
"""

from __future__ import annotations

import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from langgraph.graph import END, StateGraph

from app.agents.planner import run_planner
from app.agents.report_writer import run_report_writer
from app.agents.researcher import run_researcher
from app.agents.supervisor import evaluate_research_progress, select_questions_batch
from app.agents.verifier import run_verifier
from app.config import DepthProfile
from app.graph.state import ResearchGraphState
from app.schemas.research import ReportSection
from app.services.document_service import DocumentService
from app.services.llm_service import BaseLLMClient
from app.services.search_service import SearchProvider
from app.services.summarization import HierarchicalSummarizer, SummaryCache
from app.utils.exceptions import ResearchCancelledError

logger = logging.getLogger(__name__)


EventEmitter = Callable[[str, str, str, int | None, dict[str, Any] | None], Awaitable[None]]
CancelChecker = Callable[[], Awaitable[bool]]
StateCheckpoint = Callable[[ResearchGraphState], Awaitable[None]]
SectionCheckpoint = Callable[[ReportSection, list[ReportSection]], Awaitable[None]]


@dataclass
class WorkflowDependencies:
    """Injected runtime services so the graph is cleanly testable with mocks."""

    llm: BaseLLMClient
    search_provider: SearchProvider
    document_service: DocumentService
    summarizer: HierarchicalSummarizer
    profile: DepthProfile
    emit_event: EventEmitter
    is_cancelled: CancelChecker
    save_checkpoint: StateCheckpoint
    save_section: SectionCheckpoint | None = None
    summary_cache: SummaryCache | None = None


def build_research_graph(deps: WorkflowDependencies):
    """Compile and return the LangGraph StateGraph for one research session."""

    async def check_cancel() -> None:
        if await deps.is_cancelled():
            raise ResearchCancelledError("Research session was cancelled by user.")

    async def planner_node(state: ResearchGraphState) -> dict[str, Any]:
        await check_cancel()
        await deps.emit_event(
            "planner", "status", "Analyzing research objective and constructing research plan...", 8, None
        )

        async def on_status(msg: str) -> None:
            await deps.emit_event("planner", "info", msg, None, None)

        plan = await run_planner(
            llm=deps.llm,
            query=state["query"],
            scope=state.get("scope"),
            profile=deps.profile,
            on_status=on_status,
        )
        plan_dict = plan.model_dump()
        await deps.emit_event(
            "planner",
            "plan_created",
            f"Research plan created with {len(plan.subtopics)} dimensions and {len(plan.research_questions)} research questions.",
            15,
            {"subtopics": plan.subtopics, "questions_count": len(plan.research_questions)},
        )
        updated: dict[str, Any] = {
            "research_plan": plan_dict,
            "pending_questions": list(plan.research_questions),
            "completed_questions": [],
            "executed_queries": [],
            "sources_by_url": {},
            "findings": [],
            "contradictions": [],
            "iterations_log": [],
            "iteration_count": 0,
            "max_iterations": deps.profile.max_iterations,
            "search_request_count": 0,
            "started_monotonic": state.get("started_monotonic") or time.monotonic(),
        }
        await deps.save_checkpoint({**state, **updated})
        return updated

    async def supervisor_init_node(state: ResearchGraphState) -> dict[str, Any]:
        await check_cancel()
        pending = list(state.get("pending_questions") or [])
        targets = select_questions_batch(pending, batch_size=3)
        await deps.emit_event(
            "supervisor",
            "delegated",
            f"Delegating {len(targets)} priority research questions to Researcher Agent.",
            20,
            {"target_questions": targets},
        )
        return {
            "current_target_questions": targets,
            "needs_more_research": bool(targets),
            "supervisor_rationale": "Initial delegation from research plan.",
        }

    async def researcher_node(state: ResearchGraphState) -> dict[str, Any]:
        await check_cancel()
        iteration_num = int(state.get("iteration_count") or 0) + 1
        targets = list(state.get("current_target_questions") or [])
        if not targets:
            targets = select_questions_batch(list(state.get("pending_questions") or []), batch_size=3)

        iter_started = datetime.now(timezone.utc).isoformat()
        progress_base = 22 + int(40 * ((iteration_num - 1) / max(1, deps.profile.max_iterations)))
        await deps.emit_event(
            "researcher",
            "searching",
            f"Iteration {iteration_num}/{deps.profile.max_iterations}: Searching web sources for {len(targets)} questions...",
            min(progress_base, 65),
            {"iteration": iteration_num, "questions": targets},
        )

        async def on_status(msg: str) -> None:
            await deps.emit_event("researcher", "info", msg, None, None)

        search_remaining = max(
            0, deps.profile.max_search_requests - int(state.get("search_request_count") or 0)
        )
        existing_sources = dict(state.get("sources_by_url") or {})
        existing_findings = list(state.get("findings") or [])

        res = await run_researcher(
            llm=deps.llm,
            search_provider=deps.search_provider,
            document_service=deps.document_service,
            summarizer=deps.summarizer,
            research_goal=state["research_plan"]["research_goal"],
            target_questions=targets,
            existing_sources=existing_sources,
            existing_queries=list(state.get("executed_queries") or []),
            existing_findings_count=len(existing_findings),
            search_budget_remaining=search_remaining,
            profile=deps.profile,
            summary_cache=deps.summary_cache,
            on_status=on_status,
        )

        for src in res["new_sources"]:
            existing_sources[src["normalized_url"]] = src

        combined_findings = existing_findings + res["new_findings"]
        completed = list(state.get("completed_questions") or [])
        for q in targets:
            if q not in completed:
                completed.append(q)
        pending = [q for q in (state.get("pending_questions") or []) if q not in targets]
        executed_queries = list(state.get("executed_queries") or []) + res["queries_executed"]
        total_searches = int(state.get("search_request_count") or 0) + res["searches_used"]

        iterations_log = list(state.get("iterations_log") or [])
        iterations_log.append(
            {
                "iteration_number": iteration_num,
                "questions_targeted": targets,
                "queries_executed": res["queries_executed"],
                "sources_collected": len(res["new_sources"]),
                "findings_added": len(res["new_findings"]),
                "supervisor_decision": None,
                "decision_rationale": None,
                "missing_dimensions": [],
                "started_at": iter_started,
                "completed_at": datetime.now(timezone.utc).isoformat(),
            }
        )

        await deps.emit_event(
            "researcher",
            "sources_collected",
            f"{len(existing_sources)} total sources collected (+{len(res['new_sources'])} new, +{len(res['new_findings'])} findings).",
            min(progress_base + 14, 70),
            {
                "iteration": iteration_num,
                "new_sources": len(res["new_sources"]),
                "total_sources": len(existing_sources),
                "new_findings": len(res["new_findings"]),
            },
        )

        updated: dict[str, Any] = {
            "sources_by_url": existing_sources,
            "findings": combined_findings,
            "completed_questions": completed,
            "pending_questions": pending,
            "executed_queries": executed_queries,
            "iteration_count": iteration_num,
            "search_request_count": total_searches,
            "iterations_log": iterations_log,
        }
        await deps.save_checkpoint({**state, **updated})
        return updated

    async def verifier_node(state: ResearchGraphState) -> dict[str, Any]:
        await check_cancel()
        await deps.emit_event(
            "verifier",
            "verifying",
            "Verifying research findings, checking source authority, and flagging contradictions...",
            None,
            None,
        )

        async def on_status(msg: str) -> None:
            await deps.emit_event("verifier", "info", msg, None, None)

        sources_by_url = dict(state.get("sources_by_url") or {})
        sources_by_code = {s["source_code"]: s for s in sources_by_url.values()}

        res = await run_verifier(
            llm=deps.llm,
            research_goal=state["research_plan"]["research_goal"],
            sources_by_code=sources_by_code,
            findings=list(state.get("findings") or []),
            on_status=on_status,
        )

        # Apply source verification updates back into sources_by_url
        for src in sources_by_url.values():
            upd = res["source_updates"].get(src["source_code"])
            if upd:
                src.update(upd)

        contradictions = list(state.get("contradictions") or []) + res["new_contradictions"]
        verified_count = sum(
            1 for f in res["updated_findings"] if f.get("verification_status") == "verified"
        )
        await deps.emit_event(
            "verifier",
            "verified",
            f"Verification complete: {verified_count} verified claims, {len(contradictions)} contradictions noted.",
            None,
            {
                "verified_count": verified_count,
                "contradictions_count": len(contradictions),
            },
        )
        updated: dict[str, Any] = {
            "sources_by_url": sources_by_url,
            "findings": res["updated_findings"],
            "contradictions": contradictions,
        }
        await deps.save_checkpoint({**state, **updated})
        return updated

    async def supervisor_evaluate_node(state: ResearchGraphState) -> dict[str, Any]:
        await check_cancel()

        async def on_status(msg: str) -> None:
            await deps.emit_event("supervisor", "info", msg, None, None)

        plan = state.get("research_plan") or {}
        decision = await evaluate_research_progress(
            llm=deps.llm,
            research_goal=plan.get("research_goal", state["query"]),
            subtopics=plan.get("subtopics") or [],
            completion_criteria=plan.get("completion_criteria") or [],
            completed_questions=list(state.get("completed_questions") or []),
            pending_questions=list(state.get("pending_questions") or []),
            findings=list(state.get("findings") or []),
            contradictions=list(state.get("contradictions") or []),
            sources_count=len(state.get("sources_by_url") or {}),
            iteration_count=int(state.get("iteration_count") or 0),
            search_request_count=int(state.get("search_request_count") or 0),
            started_monotonic=float(state.get("started_monotonic") or time.monotonic()),
            profile=deps.profile,
            on_status=on_status,
        )

        # Record decision in latest iteration log entry
        iterations_log = list(state.get("iterations_log") or [])
        if iterations_log:
            latest = dict(iterations_log[-1])
            latest["supervisor_decision"] = "continue" if decision.needs_more_research else "finalize"
            latest["decision_rationale"] = decision.rationale
            latest["missing_dimensions"] = decision.missing_dimensions
            iterations_log[-1] = latest

        pending = list(state.get("pending_questions") or [])
        if decision.needs_more_research:
            for nq in decision.next_questions:
                if nq not in pending and nq not in (state.get("completed_questions") or []):
                    pending.append(nq)
            await deps.emit_event(
                "supervisor",
                "continue_research",
                f"Additional research required: {decision.rationale}",
                None,
                {
                    "next_questions": decision.next_questions,
                    "missing_dimensions": decision.missing_dimensions,
                    "coverage_score": decision.coverage_score,
                },
            )
        else:
            await deps.emit_event(
                "supervisor",
                "finalize",
                f"Sufficient evidence collected — moving to report generation. ({decision.rationale})",
                74,
                {"coverage_score": decision.coverage_score},
            )

        updated: dict[str, Any] = {
            "needs_more_research": decision.needs_more_research,
            "supervisor_rationale": decision.rationale,
            "missing_dimensions": decision.missing_dimensions,
            "current_target_questions": decision.next_questions if decision.needs_more_research else [],
            "pending_questions": pending,
            "coverage_score": decision.coverage_score,
            "iterations_log": iterations_log,
        }
        await deps.save_checkpoint({**state, **updated})
        return updated

    def route_after_supervisor(state: ResearchGraphState) -> str:
        # Double-check hard cap directly in the routing edge
        if (
            state.get("needs_more_research")
            and int(state.get("iteration_count") or 0) < deps.profile.max_iterations
            and int(state.get("search_request_count") or 0) < deps.profile.max_search_requests
        ):
            return "researcher"
        return "report_writer"

    async def report_writer_node(state: ResearchGraphState) -> dict[str, Any]:
        await check_cancel()
        await deps.emit_event(
            "report_writer",
            "generating",
            "Synthesizing verified findings and generating structured report section by section...",
            78,
            None,
        )

        async def on_status(msg: str) -> None:
            await deps.emit_event("report_writer", "info", msg, None, None)

        sources_list = sorted(
            (state.get("sources_by_url") or {}).values(),
            key=lambda s: int(s["source_code"][1:]) if s.get("source_code", "S0")[1:].isdigit() else 9999,
        )
        sections_done = 0

        async def on_section_saved(section: ReportSection, all_sections: list[ReportSection]) -> None:
            nonlocal sections_done
            sections_done += 1
            if deps.save_section:
                await deps.save_section(section, all_sections)
            pct = min(96, 78 + sections_done * 2)
            await deps.emit_event(
                "report_writer",
                "section_completed",
                f"Completed report section: {section.heading}",
                pct,
                {"section_id": section.id, "sections_completed": sections_done},
            )

        report = await run_report_writer(
            llm=deps.llm,
            query=state["query"],
            scope=state.get("scope"),
            research_plan=state.get("research_plan") or {},
            findings=list(state.get("findings") or []),
            contradictions=list(state.get("contradictions") or []),
            sources=sources_list,
            iteration_count=int(state.get("iteration_count") or 0),
            profile=deps.profile,
            on_section_saved=on_section_saved,
            on_status=on_status,
        )

        await deps.emit_event(
            "report_writer",
            "completed",
            f"Report completed ({report['word_count']} words, {len(sources_list)} cited/catalogued sources).",
            100,
            {"word_count": report["word_count"], "sources_count": len(sources_list)},
        )
        return {"report": report}

    graph = StateGraph(ResearchGraphState)
    graph.add_node("planner", planner_node)
    graph.add_node("supervisor_init", supervisor_init_node)
    graph.add_node("researcher", researcher_node)
    graph.add_node("verifier", verifier_node)
    graph.add_node("supervisor_evaluate", supervisor_evaluate_node)
    graph.add_node("report_writer", report_writer_node)

    graph.set_entry_point("planner")
    graph.add_edge("planner", "supervisor_init")
    graph.add_edge("supervisor_init", "researcher")
    graph.add_edge("researcher", "verifier")
    graph.add_edge("verifier", "supervisor_evaluate")
    graph.add_conditional_edges(
        "supervisor_evaluate",
        route_after_supervisor,
        {
            "researcher": "researcher",
            "report_writer": "report_writer",
        },
    )
    graph.add_edge("report_writer", END)

    return graph.compile()
