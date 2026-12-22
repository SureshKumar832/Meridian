"""Integration tests for multi-agent LangGraph workflow, supervisor limits, verifier, and reports."""

from __future__ import annotations

import time

import pytest

from app.agents.planner import run_planner
from app.agents.supervisor import evaluate_research_progress
from app.config import Settings
from app.graph.workflow import WorkflowDependencies, build_research_graph
from app.services.document_service import DocumentService
from app.services.report_service import generate_pdf_bytes
from app.services.summarization import HierarchicalSummarizer
from app.tests.conftest import MockLLMClient, MockSearchProvider


@pytest.mark.asyncio
async def test_planner_validates_and_caps_depth_profile(mock_llm):
    settings = Settings()
    profile = settings.get_depth_profile("quick")
    plan = await run_planner(
        llm=mock_llm,
        query="Analyze AI impact on India's healthcare industry",
        scope="2020-2026",
        profile=profile,
    )
    assert plan.research_goal
    assert 1 <= len(plan.subtopics) <= profile.max_subtopics
    assert 1 <= len(plan.research_questions) <= profile.max_questions


@pytest.mark.asyncio
async def test_supervisor_enforces_iteration_hard_cap(mock_llm):
    settings = Settings()
    profile = settings.get_depth_profile("quick")  # max_iterations = 1
    decision = await evaluate_research_progress(
        llm=mock_llm,
        research_goal="Goal",
        subtopics=["A"],
        completion_criteria=["C"],
        completed_questions=["Q1"],
        pending_questions=["Q2"],
        findings=[{"finding_id": "F1", "claim": "c", "verification_status": "verified"}],
        contradictions=[],
        sources_count=3,
        iteration_count=profile.max_iterations,
        search_request_count=2,
        started_monotonic=time.monotonic(),
        profile=profile,
    )
    assert decision.needs_more_research is False
    assert "Maximum configured research iterations" in decision.rationale


@pytest.mark.asyncio
async def test_full_langgraph_workflow_iterative_and_grounded(mock_search):
    llm = MockLLMClient(request_extra_iteration=True)
    settings = Settings()
    profile = settings.get_depth_profile("standard")  # max_iterations = 2

    events: list[tuple[str, str]] = []
    checkpoints: list[dict] = []
    saved_sections: list[str] = []

    class DummyDocService(DocumentService):
        async def fetch_text(self, url: str) -> str | None:
            return None  # Force clean snippet fallback without network

    async def emit_event(agent, ev_type, msg, pct, meta):
        events.append((agent, ev_type))

    async def is_cancelled():
        return False

    async def save_checkpoint(state):
        checkpoints.append(dict(state))

    async def save_section(section, all_sections):
        saved_sections.append(section.id)

    deps = WorkflowDependencies(
        llm=llm,
        search_provider=mock_search,
        document_service=DummyDocService(),
        summarizer=HierarchicalSummarizer(llm=llm, token_manager=llm.token_manager),
        profile=profile,
        emit_event=emit_event,
        is_cancelled=is_cancelled,
        save_checkpoint=save_checkpoint,
        save_section=save_section,
    )
    graph = build_research_graph(deps)
    final = await graph.ainvoke(
        {
            "session_id": "test-session",
            "query": "Analyze the impact of AI on India's healthcare industry 2020-2026",
            "scope": "India",
            "depth": "standard",
            "started_monotonic": time.monotonic(),
        },
        config={"recursion_limit": 30},
    )

    # Executed 2 bounded iterations (supervisor requested extra research once)
    assert final["iteration_count"] == 2
    assert final["iteration_count"] <= profile.max_iterations

    # Duplicate tracking URL was deduplicated (3 raw -> 2 unique)
    assert len(final["sources_by_url"]) == 2

    # Hallucinated source ID S999 finding was dropped deterministically
    f_ids = [f["finding_id"] for f in final["findings"]]
    assert "F1" in f_ids and "F2" in f_ids
    assert all("S999" not in f["source_ids"] for f in final["findings"])

    # Verifier safeguard downgraded single-secondary-source F2 from 'verified' -> 'partially_verified'
    by_id = {f["finding_id"]: f for f in final["findings"]}
    assert by_id["F1"]["verification_status"] == "verified"
    assert by_id["F2"]["verification_status"] == "partially_verified"

    # Report generated section-by-section with references & PDF export works
    report = final["report"]
    assert report["word_count"] > 50
    assert len(saved_sections) >= 5
    assert "https://abdm.gov.in/mission-overview" in report["markdown_content"]
    pdf = generate_pdf_bytes(
        title=report["title"],
        query=final["query"],
        markdown_content=report["markdown_content"],
        references=report["references"],
    )
    assert pdf.startswith(b"%PDF")

    # Events emitted across all 5 agents
    seen_agents = {a for a, _ in events}
    assert {"planner", "supervisor", "researcher", "verifier", "report_writer"} <= seen_agents
