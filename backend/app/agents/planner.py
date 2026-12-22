"""Agent 1: Research Planner Agent.

Decomposes the user query into a structured, validated ResearchPlan
bounded by the selected research depth profile.
"""

from __future__ import annotations

from app.config import DepthProfile
from app.schemas.research import ResearchPlan
from app.services.llm_service import BaseLLMClient, ProgressCallback


async def run_planner(
    *,
    llm: BaseLLMClient,
    query: str,
    scope: str | None,
    profile: DepthProfile,
    on_status: ProgressCallback | None = None,
) -> ResearchPlan:
    """Create a structured research plan for the user's question."""
    system_prompt = (
        "You are a senior Research Planner Agent. Analyze the user's research question "
        "and produce a concise, rigorous, non-overlapping research plan. "
        "Break the objective into distinct dimensions (subtopics) and answerable research "
        "questions suitable for web research. Include concrete completion criteria."
    )
    scope_line = f"User scope constraints: {scope}\n" if scope else ""
    user_prompt = (
        f"Research question: {query}\n"
        f"{scope_line}"
        f"Depth profile: {profile.name}\n"
        f"Target limits: up to {profile.max_subtopics} subtopics, "
        f"up to {profile.max_questions} specific research questions, "
        f"3-5 completion criteria.\n"
        "Make each research question concise, factual, and verifiable via web sources."
    )

    plan = await llm.generate_structured(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        schema=ResearchPlan,
        max_output_tokens=900,
        on_status=on_status,
    )

    # Enforce depth bounds deterministically
    return ResearchPlan(
        research_goal=plan.research_goal.strip(),
        scope_summary=(plan.scope_summary or scope or "General scope").strip(),
        subtopics=[s.strip() for s in plan.subtopics if s.strip()][: profile.max_subtopics],
        research_questions=[q.strip() for q in plan.research_questions if q.strip()][
            : profile.max_questions
        ],
        completion_criteria=[c.strip() for c in plan.completion_criteria if c.strip()][:6],
    )
