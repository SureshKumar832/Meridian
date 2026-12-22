"""Domain Pydantic schemas validated at every agent boundary."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ClaimType = Literal["fact", "estimate", "opinion", "prediction"]
VerificationStatus = Literal[
    "verified", "partially_verified", "unverified", "contradicted", "pending"
]
SourceTier = Literal["primary", "secondary", "unknown"]


class ResearchPlan(BaseModel):
    """Structured output produced by the Research Planner Agent."""

    research_goal: str = Field(..., min_length=5, description="Core objective of the research.")
    scope_summary: str = Field(
        default="", description="Timeframe, geography, sector, and exclusions."
    )
    subtopics: list[str] = Field(..., min_length=1, max_length=10)
    research_questions: list[str] = Field(..., min_length=1, max_length=16)
    completion_criteria: list[str] = Field(default_factory=list, max_length=10)


class SearchQueryPlan(BaseModel):
    """Concise search queries generated for a batch of research questions."""

    queries: list[str] = Field(..., min_length=1, max_length=6)


class ChunkExtraction(BaseModel):
    """Map-stage output from summarizing a single document chunk."""

    summary: str = Field(..., description="Concise summary of relevant information.")
    key_facts: list[str] = Field(default_factory=list, max_length=8)
    statistics: list[str] = Field(default_factory=list, max_length=6)


class DocumentSummary(BaseModel):
    """Reduce-stage document-level summary preserving source attribution."""

    source_code: str
    title: str
    url: str
    summary: str
    key_facts: list[str] = Field(default_factory=list)
    statistics: list[str] = Field(default_factory=list)
    contradictions_noted: list[str] = Field(default_factory=list)


class ResearchFinding(BaseModel):
    """A concise, source-attributed finding extracted by the Researcher Agent."""

    finding_id: str
    question: str
    claim: str
    claim_type: ClaimType = "fact"
    source_ids: list[str] = Field(..., min_length=1)
    confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    evidence_note: str = ""
    published_date: str | None = None
    verification_status: VerificationStatus = "pending"


class VerificationItem(BaseModel):
    """Verification judgment for a single finding."""

    finding_id: str
    verification_status: VerificationStatus
    claim_type: ClaimType = "fact"
    notes: str = ""
    is_outdated_or_undated: bool = False
    supporting_source_ids: list[str] = Field(default_factory=list)


class ContradictionItem(BaseModel):
    """Detected contradiction across independent sources."""

    topic: str
    description: str
    source_ids: list[str] = Field(default_factory=list)
    severity: Literal["low", "medium", "high"] = "medium"


class VerificationResult(BaseModel):
    """Structured output produced by the Information Verification Agent."""

    assessments: list[VerificationItem] = Field(default_factory=list)
    contradictions: list[ContradictionItem] = Field(default_factory=list)
    source_relevance: dict[str, float] = Field(default_factory=dict)
    summary_note: str = ""


class SupervisorDecision(BaseModel):
    """Structured routing decision made by the Research Supervisor Agent."""

    needs_more_research: bool
    rationale: str
    missing_dimensions: list[str] = Field(default_factory=list)
    next_questions: list[str] = Field(default_factory=list)
    coverage_score: float = Field(default=0.5, ge=0.0, le=1.0)


class ReportSection(BaseModel):
    """One generated section of the final research report."""

    id: str
    heading: str
    markdown: str
    source_ids: list[str] = Field(default_factory=list)


class RawSearchResult(BaseModel):
    """Provider-agnostic search result item."""

    title: str
    url: str
    snippet: str = ""
    published_date: str | None = None
    score: float = 0.0
    raw_content: str | None = None
