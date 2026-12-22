"""Explicit LangGraph state schema for the multi-agent research workflow."""

from __future__ import annotations

from typing import Any, TypedDict


class ResearchGraphState(TypedDict, total=False):
    # Session identity & inputs
    session_id: str
    query: str
    scope: str | None
    depth: str

    # Structured progressive memory (persisted to DB, never raw chat history)
    research_plan: dict[str, Any]
    completed_questions: list[str]
    pending_questions: list[str]
    current_target_questions: list[str]
    executed_queries: list[str]
    sources_by_url: dict[str, dict[str, Any]]
    findings: list[dict[str, Any]]
    contradictions: list[dict[str, Any]]
    iterations_log: list[dict[str, Any]]

    # Routing & execution guardrails
    iteration_count: int
    max_iterations: int
    search_request_count: int
    needs_more_research: bool
    supervisor_rationale: str
    missing_dimensions: list[str]
    coverage_score: float
    started_monotonic: float

    # Output
    report: dict[str, Any]
    error_message: str | None
    cancelled: bool
