"""FastAPI request and response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.config import ResearchDepth


class StartResearchRequest(BaseModel):
    query: str = Field(
        ...,
        min_length=10,
        max_length=2000,
        description="The research question or topic to investigate.",
    )
    depth: ResearchDepth = Field(default="standard")
    scope: str | None = Field(
        default=None,
        max_length=1000,
        description="Optional scope constraints (geography, timeframe, audience, exclusions).",
    )


class StartResearchResponse(BaseModel):
    research_id: str
    status: str
    depth: ResearchDepth
    max_iterations: int
    message: str


class AgentEventResponse(BaseModel):
    id: int
    agent: str
    event_type: str
    message: str
    metadata: dict[str, Any] | None = None
    created_at: datetime


class SourceResponse(BaseModel):
    id: int
    source_code: str
    title: str
    url: str
    domain: str
    source_tier: str
    published_date: str | None = None
    retrieved_at: datetime
    snippet: str | None = None
    summary: str | None = None
    relevant_findings: list[str] = Field(default_factory=list)
    relevance_score: float = 0.0
    verification_status: str = "pending"
    verification_notes: str | None = None
    is_outdated_or_undated: bool = False


class IterationResponse(BaseModel):
    iteration_number: int
    questions_targeted: list[str] = Field(default_factory=list)
    queries_executed: list[str] = Field(default_factory=list)
    sources_collected: int = 0
    findings_added: int = 0
    supervisor_decision: str | None = None
    decision_rationale: str | None = None
    missing_dimensions: list[str] = Field(default_factory=list)
    started_at: datetime
    completed_at: datetime | None = None


class ReportSectionResponse(BaseModel):
    id: str
    heading: str
    markdown: str
    source_ids: list[str] = Field(default_factory=list)


class ReportResponse(BaseModel):
    research_id: str
    title: str
    executive_summary: str
    sections: list[ReportSectionResponse]
    markdown_content: str
    references: list[dict[str, Any]]
    word_count: int
    created_at: datetime


class ResearchStatusResponse(BaseModel):
    research_id: str
    status: str
    current_agent: str | None = None
    current_step_message: str | None = None
    progress_percent: int
    iteration_count: int
    max_iterations: int
    sources_count: int
    verified_claims_count: int
    contradictions_count: int
    search_request_count: int
    llm_call_count: int
    prompt_tokens_used: int
    completion_tokens_used: int
    estimated_cost_usd: float
    error_message: str | None = None
    updated_at: datetime
    completed_at: datetime | None = None


class ResearchSessionSummary(BaseModel):
    research_id: str
    query: str
    scope: str | None = None
    depth: str
    status: str
    progress_percent: int
    sources_count: int
    iteration_count: int
    max_iterations: int
    word_count: int = 0
    model_used: str | None = None
    created_at: datetime
    completed_at: datetime | None = None


class ResearchSessionDetail(BaseModel):
    research_id: str
    query: str
    scope: str | None = None
    depth: str
    status: str
    current_agent: str | None = None
    current_step_message: str | None = None
    progress_percent: int
    research_plan: dict[str, Any] | None = None
    completed_questions: list[str] = Field(default_factory=list)
    pending_questions: list[str] = Field(default_factory=list)
    findings: list[dict[str, Any]] = Field(default_factory=list)
    verified_claims: list[dict[str, Any]] = Field(default_factory=list)
    contradictions: list[dict[str, Any]] = Field(default_factory=list)
    iteration_count: int
    max_iterations: int
    search_request_count: int
    llm_call_count: int
    prompt_tokens_used: int
    completion_tokens_used: int
    estimated_cost_usd: float
    model_used: str | None = None
    error_message: str | None = None
    sources_count: int
    iterations: list[IterationResponse] = Field(default_factory=list)
    has_report: bool = False
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None


class ResearchProgressResponse(BaseModel):
    research_id: str
    status: str
    progress_percent: int
    current_agent: str | None = None
    events: list[AgentEventResponse]
    iterations: list[IterationResponse]


class DashboardStatsResponse(BaseModel):
    total_sessions: int
    completed_sessions: int
    running_sessions: int
    total_sources_collected: int
    total_tokens_used: int
    avg_sources_per_report: float
    llm_configured: bool
    search_configured: bool
    configured_model: str
    search_provider: str
    database_backend: Literal["sqlite", "postgresql"]
    max_context_tokens: int
    max_output_tokens: int


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
    database: str
    llm_configured: bool
    search_configured: bool
    version: str = "1.0.0"
