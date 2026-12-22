"""SQLAlchemy ORM models for persistent research state, sources, iterations, and reports."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ResearchSession(Base):
    """Top-level persisted research session."""

    __tablename__ = "research_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    query: Mapped[str] = mapped_column(Text, nullable=False)
    scope: Mapped[str | None] = mapped_column(Text, nullable=True)
    depth: Mapped[str] = mapped_column(String(16), default="standard", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="queued", index=True, nullable=False)
    current_agent: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_step_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    progress_percent: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Plan & structured progressive memory
    research_plan: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    completed_questions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    pending_questions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    findings_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    verified_claims_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    contradictions_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )

    # Execution metrics & cost tracking
    iteration_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_iterations: Mapped[int] = mapped_column(Integer, default=2, nullable=False)
    search_request_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    llm_call_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    prompt_tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens_used: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    model_used: Mapped[str | None] = mapped_column(String(128), nullable=True)

    # Error / cancellation info
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    sources: Mapped[list[SourceRecord]] = relationship(
        back_populates="session", cascade="all, delete-orphan", lazy="selectin"
    )
    iterations: Mapped[list[ResearchIteration]] = relationship(
        back_populates="session", cascade="all, delete-orphan", lazy="selectin"
    )
    events: Mapped[list[AgentEvent]] = relationship(
        back_populates="session", cascade="all, delete-orphan", lazy="selectin"
    )
    report: Mapped[FinalReport | None] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        uselist=False,
        lazy="selectin",
    )


class SourceRecord(Base):
    """Deduplicated web source collected during a research session."""

    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("session_id", "normalized_url", name="uq_session_normalized_url"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    source_code: Mapped[str] = mapped_column(String(16), nullable=False)  # e.g. S1, S2
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    domain: Mapped[str] = mapped_column(String(255), nullable=False)
    source_tier: Mapped[str] = mapped_column(String(32), default="secondary", nullable=False)
    published_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    extracted_content: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    relevant_findings: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    relevance_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    verification_status: Mapped[str] = mapped_column(
        String(32), default="pending", nullable=False
    )
    verification_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_outdated_or_undated: Mapped[bool] = mapped_column(default=False, nullable=False)
    search_query: Mapped[str | None] = mapped_column(Text, nullable=True)

    session: Mapped[ResearchSession] = relationship(back_populates="sources")


class ResearchIteration(Base):
    """Summary of each supervisor-driven research iteration."""

    __tablename__ = "research_iterations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    iteration_number: Mapped[int] = mapped_column(Integer, nullable=False)
    questions_targeted: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    queries_executed: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    sources_collected: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    findings_added: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    supervisor_decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    decision_rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    missing_dimensions: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    session: Mapped[ResearchSession] = relationship(back_populates="iterations")


class AgentEvent(Base):
    """Operational progress event exposed to the frontend via SSE and REST polling."""

    __tablename__ = "agent_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("research_sessions.id", ondelete="CASCADE"), index=True, nullable=False
    )
    agent: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True, nullable=False
    )

    session: Mapped[ResearchSession] = relationship(back_populates="events")


class FinalReport(Base):
    """Generated final research report saved section-by-section and combined."""

    __tablename__ = "final_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    session_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("research_sessions.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    executive_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sections_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    markdown_content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    references_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, default=list, nullable=False
    )
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    session: Mapped[ResearchSession] = relationship(back_populates="report")


class DocumentSummaryCache(Base):
    """Persistent cache of URL summaries to avoid redundant LLM calls."""

    __tablename__ = "document_summary_cache"

    url_hash: Mapped[str] = mapped_column(String(32), primary_key=True)
    normalized_url: Mapped[str] = mapped_column(String(1024), nullable=False)
    title: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    key_facts: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    statistics: Mapped[list[str]] = mapped_column(JSON, default=list, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
