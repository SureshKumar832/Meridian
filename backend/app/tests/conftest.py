"""Shared test fixtures and deterministic mock LLM/search services."""

from __future__ import annotations

from typing import Any, TypeVar

import pytest
from pydantic import BaseModel

from app.schemas.research import (
    ChunkExtraction,
    DocumentSummary,
    RawSearchResult,
    ResearchPlan,
    SearchQueryPlan,
    SupervisorDecision,
    VerificationItem,
    VerificationResult,
)
from app.services.llm_service import BaseLLMClient, LLMUsageTracker
from app.services.search_service import SearchProvider
from app.services.token_manager import TokenBudgetManager

T = TypeVar("T", bound=BaseModel)


class MockLLMClient(BaseLLMClient):
    """Deterministic mock LLM client covering all agent schemas."""

    def __init__(
        self,
        *,
        max_context_tokens: int = 8192,
        max_output_tokens: int = 1536,
        request_extra_iteration: bool = False,
    ) -> None:
        self.model_name = "mock-model"
        self.token_manager = TokenBudgetManager(
            max_context_tokens=max_context_tokens,
            max_output_tokens=max_output_tokens,
            safety_margin=256,
        )
        self.usage = LLMUsageTracker()
        self.request_extra_iteration = request_extra_iteration
        self._supervisor_calls = 0
        self.structured_calls: list[str] = []
        self.text_calls: list[str] = []

    async def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_status=None,
    ) -> str:
        await self.usage.record(120, 180)
        self.text_calls.append(user_prompt[:80])
        return (
            "India's healthcare AI market expanded rapidly between 2020 and 2026 [S1], "
            "supported by the Ayushman Bharat Digital Mission (ABDM) [S2]. "
            "Industry estimates vary on exact market sizing and remain projections [S1, S2]."
        )

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        *,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_status=None,
    ) -> T:
        await self.usage.record(100, 120)
        self.structured_calls.append(schema.__name__)

        if schema is ResearchPlan:
            return ResearchPlan(
                research_goal="Analyze AI impact on India's healthcare (2020-2026)",
                scope_summary="India, 2020-2026, clinical & digital health",
                subtopics=["Market growth", "Major applications", "Government initiatives"],
                research_questions=[
                    "How fast did India's healthcare AI market grow from 2020 to 2026?",
                    "What are the major AI applications in Indian hospitals?",
                    "What government initiatives support healthcare AI in India?",
                ],
                completion_criteria=[
                    "Market sizing covered with source attribution",
                    "Government programs identified",
                ],
            )  # type: ignore[return-value]

        if schema is SearchQueryPlan:
            return SearchQueryPlan(
                queries=[
                    "India healthcare AI market growth 2020 2026 report",
                    "Ayushman Bharat Digital Mission AI healthcare India gov.in",
                ]
            )  # type: ignore[return-value]

        if schema is ChunkExtraction:
            return ChunkExtraction(
                summary="Chunk reports rapid AI adoption in Indian diagnostics and ABDM rollout.",
                key_facts=["ABDM enables interoperable health records across states."],
                statistics=["AI diagnostics reduced screening turnaround time by 35% (reported)."],
            )  # type: ignore[return-value]

        if schema is DocumentSummary:
            return DocumentSummary(
                source_code="S1",
                title="Mock Doc",
                url="https://example.org/doc",
                summary="Synthesized document summary on Indian healthcare AI adoption.",
                key_facts=["Diagnostics and triage lead adoption."],
                statistics=["Strong CAGR reported between 2020 and 2025."],
                contradictions_noted=[],
            )  # type: ignore[return-value]

        if schema.__name__ == "_ExtractedFindingsBatch":
            return schema.model_validate(
                {
                    "findings": [
                        {
                            "question": "What government initiatives support healthcare AI in India?",
                            "claim": "ABDM creates digital health IDs and interoperable infrastructure enabling AI services.",
                            "claim_type": "fact",
                            "source_ids": ["S1", "S2"],
                            "confidence": 0.85,
                            "evidence_note": "Supported by gov.in portal and health policy report.",
                        },
                        {
                            "question": "How fast did India's healthcare AI market grow?",
                            "claim": "Analysts project double-digit annual growth for India's healthcare AI market through 2026.",
                            "claim_type": "estimate",
                            "source_ids": ["S1"],
                            "confidence": 0.65,
                            "evidence_note": "Single secondary source estimate.",
                        },
                        {
                            "question": "Hallucinated citation test",
                            "claim": "This claim cites a non-existent source and must be dropped.",
                            "claim_type": "fact",
                            "source_ids": ["S999"],
                            "confidence": 0.9,
                        },
                    ]
                }
            )

        if schema is VerificationResult:
            # Verify F1 only if present; label F2 partially_verified
            items = [
                VerificationItem(
                    finding_id="F1",
                    verification_status="verified",
                    claim_type="fact",
                    notes="Backed by primary gov.in source and corroborated.",
                    supporting_source_ids=["S1", "S2"],
                ),
                VerificationItem(
                    finding_id="F2",
                    verification_status="verified",  # Intentionally overclaimed to test verifier safeguard
                    claim_type="estimate",
                    notes="Only one secondary source available.",
                    supporting_source_ids=["S1"],
                ),
            ]
            return VerificationResult(
                assessments=items,
                contradictions=[],
                source_relevance={"S1": 0.88, "S2": 0.94},
                summary_note="Verification completed.",
            )  # type: ignore[return-value]

        if schema is SupervisorDecision:
            self._supervisor_calls += 1
            if self.request_extra_iteration and self._supervisor_calls == 1:
                return SupervisorDecision(
                    needs_more_research=True,
                    rationale="Need deeper coverage of regulatory challenges.",
                    missing_dimensions=["Industry challenges"],
                    next_questions=["What are key AI regulation challenges in India's healthcare?"],
                    coverage_score=0.5,
                )  # type: ignore[return-value]
            return SupervisorDecision(
                needs_more_research=False,
                rationale="Sufficient multi-source evidence gathered.",
                missing_dimensions=[],
                next_questions=[],
                coverage_score=0.9,
            )  # type: ignore[return-value]

        raise AssertionError(f"Unexpected schema requested in MockLLMClient: {schema}")


class MockSearchProvider(SearchProvider):
    """Deterministic search provider returning realistic sources including duplicates."""

    name = "mock"

    def __init__(self) -> None:
        self.queries: list[str] = []

    async def search(self, query: str, max_results: int = 6) -> list[RawSearchResult]:
        self.queries.append(query)
        return [
            RawSearchResult(
                title="AI in Indian Healthcare Market Overview",
                url="https://healthanalytics.example.com/india-ai-2025?utm_source=test",
                snippet="Analysts estimate rapid growth in diagnostics, imaging, and telemedicine across India.",
                published_date="2025-03-10",
                score=0.91,
            ),
            # Duplicate after normalization (should be deduped!)
            RawSearchResult(
                title="Duplicate AI Healthcare Report",
                url="https://www.healthanalytics.example.com/india-ai-2025/",
                snippet="Duplicate tracking URL.",
                published_date="2025-03-10",
                score=0.80,
            ),
            RawSearchResult(
                title="Ayushman Bharat Digital Mission Overview",
                url="https://abdm.gov.in/mission-overview",
                snippet="Official government digital health infrastructure enabling interoperable records.",
                published_date="2024-11-18",
                score=0.95,
            ),
        ][:max_results]


@pytest.fixture
def mock_llm() -> MockLLMClient:
    return MockLLMClient()


@pytest.fixture
def mock_search() -> MockSearchProvider:
    return MockSearchProvider()
