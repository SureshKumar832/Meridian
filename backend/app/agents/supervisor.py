"""Agent 4: Research Supervisor Agent.

Monitors coverage, enforces strict hard execution limits (iterations, searches,
LLM calls, elapsed time), selects pending questions for the next iteration,
and decides when to finalize and route to the Report Writer.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from app.config import DepthProfile
from app.schemas.research import SupervisorDecision
from app.services.llm_service import BaseLLMClient, ProgressCallback

logger = logging.getLogger(__name__)


def select_questions_batch(pending_questions: list[str], batch_size: int = 3) -> list[str]:
    return [q for q in pending_questions[:batch_size] if q.strip()]


async def evaluate_research_progress(
    *,
    llm: BaseLLMClient,
    research_goal: str,
    subtopics: list[str],
    completion_criteria: list[str],
    completed_questions: list[str],
    pending_questions: list[str],
    findings: list[dict[str, Any]],
    contradictions: list[dict[str, Any]],
    sources_count: int,
    iteration_count: int,
    search_request_count: int,
    started_monotonic: float,
    profile: DepthProfile,
    on_status: ProgressCallback | None = None,
) -> SupervisorDecision:
    """Decide deterministically + with LLM judgment whether more research is needed."""
    elapsed = time.monotonic() - started_monotonic

    # Hard guardrails — NEVER allow infinite loops or runaway costs
    if iteration_count >= profile.max_iterations:
        return SupervisorDecision(
            needs_more_research=False,
            rationale=f"Maximum configured research iterations ({profile.max_iterations}) reached. Proceeding to report synthesis.",
            missing_dimensions=[],
            next_questions=[],
            coverage_score=min(1.0, 0.55 + 0.05 * len(findings)),
        )
    if search_request_count >= profile.max_search_requests:
        return SupervisorDecision(
            needs_more_research=False,
            rationale=f"Search request budget ({profile.max_search_requests}) exhausted. Proceeding with collected evidence.",
            missing_dimensions=[],
            next_questions=[],
            coverage_score=min(1.0, 0.55 + 0.04 * len(findings)),
        )
    if llm.usage.call_count >= max(1, profile.max_llm_calls - 8):
        # Reserve remaining LLM calls for section-by-section report writing
        return SupervisorDecision(
            needs_more_research=False,
            rationale="Reserving remaining LLM call budget for reliable report generation.",
            missing_dimensions=[],
            next_questions=[],
            coverage_score=min(1.0, 0.6 + 0.03 * len(findings)),
        )
    if elapsed >= max(30, profile.max_execution_seconds - 60):
        return SupervisorDecision(
            needs_more_research=False,
            rationale="Approaching execution time limit; finalizing with gathered findings.",
            missing_dimensions=[],
            next_questions=[],
            coverage_score=0.65,
        )

    # First iteration must always gather evidence before skipping straight to writing
    if iteration_count == 0 and pending_questions:
        return SupervisorDecision(
            needs_more_research=True,
            rationale="Initial research pass required to gather evidence for the plan.",
            missing_dimensions=list(subtopics),
            next_questions=select_questions_batch(pending_questions, batch_size=3),
            coverage_score=0.0,
        )

    # Compact status digest (progressive memory — never raw documents or chat history)
    verified_cnt = sum(1 for f in findings if f.get("verification_status") == "verified")
    partial_cnt = sum(1 for f in findings if f.get("verification_status") == "partially_verified")
    unverified_cnt = sum(1 for f in findings if f.get("verification_status") == "unverified")

    findings_preview = "\n".join(
        f"- [{f.get('finding_id')}] ({f.get('verification_status')}) {f.get('claim', '')[:120]}"
        for f in findings[-15:]
    ) or "None yet."

    system_prompt = (
        "You are the Research Supervisor Agent. Evaluate whether collected evidence sufficiently "
        "covers the research goal, subtopics, and completion criteria. "
        "Request more research ONLY if critical dimensions lack evidence or important gaps exist. "
        "If more research is needed, specify 1-3 focused, non-redundant next_questions."
    )
    user_prompt = (
        f"Research goal: {research_goal}\n"
        f"Subtopics: {', '.join(subtopics)}\n"
        f"Completion criteria: {', '.join(completion_criteria)}\n"
        f"Iteration: {iteration_count} / {profile.max_iterations}\n"
        f"Searches used: {search_request_count} / {profile.max_search_requests}\n"
        f"Sources collected: {sources_count}\n"
        f"Findings: total={len(findings)}, verified={verified_cnt}, partially_verified={partial_cnt}, "
        f"unverified={unverified_cnt}, contradictions={len(contradictions)}\n"
        f"Completed questions: {completed_questions[-8:]}\n"
        f"Pending questions: {pending_questions[:8]}\n\n"
        f"Recent findings summary:\n{findings_preview}"
    )

    try:
        decision = await llm.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=SupervisorDecision,
            max_output_tokens=500,
            on_status=on_status,
        )
    except Exception as exc:
        logger.warning("Supervisor evaluation LLM error; applying deterministic rule: %s", exc)
        if pending_questions and iteration_count < profile.max_iterations:
            return SupervisorDecision(
                needs_more_research=True,
                rationale="Continuing with remaining pending research questions.",
                missing_dimensions=[],
                next_questions=select_questions_batch(pending_questions, batch_size=3),
                coverage_score=min(0.8, len(completed_questions) / max(1, len(completed_questions) + len(pending_questions))),
            )
        return SupervisorDecision(
            needs_more_research=False,
            rationale="Proceeding to report synthesis based on collected findings.",
            missing_dimensions=[],
            next_questions=[],
            coverage_score=0.7,
        )

    # If supervisor wants more research but gave no questions, supply pending ones
    if decision.needs_more_research and not decision.next_questions:
        fallback_qs = select_questions_batch(pending_questions, batch_size=3)
        if not fallback_qs:
            return SupervisorDecision(
                needs_more_research=False,
                rationale="All planned research questions have been investigated.",
                missing_dimensions=[],
                next_questions=[],
                coverage_score=max(decision.coverage_score, 0.75),
            )
        decision = SupervisorDecision(
            needs_more_research=True,
            rationale=decision.rationale,
            missing_dimensions=decision.missing_dimensions,
            next_questions=fallback_qs,
            coverage_score=decision.coverage_score,
        )

    return decision
