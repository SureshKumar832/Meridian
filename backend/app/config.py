"""Centralized environment-driven configuration for Autonomous Research Analyst.

No LLM model names or API keys are hardcoded anywhere in application logic.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ResearchDepth = Literal["quick", "standard", "deep"]


@dataclass(frozen=True)
class DepthProfile:
    """Execution bounds for a given research depth preset."""

    name: ResearchDepth
    max_subtopics: int
    max_questions: int
    max_iterations: int
    max_search_requests: int
    max_sources_per_query: int
    max_llm_calls: int
    max_execution_seconds: int
    max_fetches_per_iteration: int
    target_report_sections: int


class Settings(BaseSettings):
    """Application settings loaded from environment variables / `.env`."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "Autonomous Research Analyst"
    app_env: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    cors_origins: str = (
        "http://localhost:5173,http://localhost:8000,"
        "http://127.0.0.1:5173,http://127.0.0.1:8000"
    )

    # Groq LLM Configuration (never hardcode a model name!)
    groq_api_key: str = ""
    groq_model: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    groq_temperature: float = Field(default=0.2, ge=0.0, le=2.0)

    # Context & output token budgets — configure to match selected model limits
    max_context_tokens: int = Field(default=8192, ge=1024, le=1_000_000)
    max_output_tokens: int = Field(default=1536, ge=256, le=65_536)
    token_safety_margin: int = Field(default=512, ge=128, le=16_384)
    max_llm_concurrency: int = Field(default=2, ge=1, le=16)
    llm_timeout_seconds: float = Field(default=60.0, ge=5.0, le=300.0)
    llm_max_retries: int = Field(default=4, ge=0, le=10)

    # Web Search Provider Abstraction
    search_provider: str = "tavily"
    tavily_api_key: str = ""
    search_timeout_seconds: float = Field(default=25.0, ge=5.0, le=120.0)
    search_max_results_per_query: int = Field(default=6, ge=1, le=20)

    # Document Fetching, Chunking & Context Selection
    document_fetch_timeout_seconds: float = Field(default=15.0, ge=3.0, le=60.0)
    max_document_bytes: int = Field(default=1_500_000, ge=50_000, le=10_000_000)
    chunk_token_size: int = Field(default=700, ge=150, le=4000)
    chunk_token_overlap: int = Field(default=100, ge=0, le=1000)
    max_chunks_per_document: int = Field(default=8, ge=1, le=50)
    max_retrieved_findings: int = Field(default=25, ge=5, le=100)

    # Global hard limits (depth profiles are clamped to these)
    max_research_iterations: int = Field(default=5, ge=1, le=15)
    max_total_llm_calls: int = Field(default=60, ge=5, le=500)
    max_total_search_requests: int = Field(default=30, ge=1, le=200)
    max_execution_time_seconds: int = Field(default=420, ge=30, le=1800)

    # Database
    database_url: str = ""
    sqlite_fallback_url: str = "sqlite+aiosqlite:///./research_analyst.db"
    db_echo: bool = False

    # Frontend static bundle path (optional single-service deployment)
    static_dir: str = ""

    @field_validator("chunk_token_overlap")
    @classmethod
    def _validate_overlap(cls, v: int, info) -> int:
        chunk_size = info.data.get("chunk_token_size", 700)
        if v >= chunk_size:
            raise ValueError("chunk_token_overlap must be smaller than chunk_token_size")
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        origins = [o.strip() for o in self.cors_origins.split(",") if o.strip()]
        return origins or ["http://localhost:5173"]

    @property
    def effective_database_url(self) -> str:
        """Return normalized async SQLAlchemy URL, falling back to SQLite locally."""
        raw = self.database_url.strip()
        if not raw:
            return self.sqlite_fallback_url
        if raw.startswith("postgres://"):
            raw = "postgresql+asyncpg://" + raw[len("postgres://") :]
        elif raw.startswith("postgresql://"):
            raw = "postgresql+asyncpg://" + raw[len("postgresql://") :]
        # asyncpg uses `ssl=require` instead of libpq's `sslmode=require`
        if raw.startswith("postgresql+asyncpg://") and "?" in raw:
            from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

            parsed = urlparse(raw)
            params = []
            for k, v in parse_qsl(parsed.query, keep_blank_values=True):
                if k == "sslmode":
                    params.append(("ssl", v))
                elif k == "channel_binding":
                    continue
                else:
                    params.append((k, v))
            raw = urlunparse(parsed._replace(query=urlencode(params)))
        return raw

    @property
    def sync_database_url(self) -> str:
        """Return sync URL for Alembic migrations."""
        url = self.effective_database_url
        if url.startswith("postgresql+asyncpg://"):
            return "postgresql+psycopg://" + url[len("postgresql+asyncpg://") :]
        if url.startswith("sqlite+aiosqlite:///"):
            return "sqlite:///" + url[len("sqlite+aiosqlite:///") :]
        return url

    @property
    def is_sqlite(self) -> bool:
        return self.effective_database_url.startswith("sqlite")

    @property
    def usable_input_tokens(self) -> int:
        """Maximum input tokens available per LLM request after reserving output + margin."""
        usable = self.max_context_tokens - self.max_output_tokens - self.token_safety_margin
        return max(512, usable)

    @property
    def llm_configured(self) -> bool:
        return bool(self.groq_api_key.strip() and self.groq_model.strip())

    @property
    def search_configured(self) -> bool:
        provider = self.search_provider.strip().lower()
        if provider == "tavily":
            return bool(self.tavily_api_key.strip())
        return False

    def get_depth_profile(self, depth: ResearchDepth) -> DepthProfile:
        """Return execution limits for Quick, Standard, or Deep research."""
        profiles: dict[ResearchDepth, DepthProfile] = {
            "quick": DepthProfile(
                name="quick",
                max_subtopics=3,
                max_questions=4,
                max_iterations=1,
                max_search_requests=5,
                max_sources_per_query=min(4, self.search_max_results_per_query),
                max_llm_calls=18,
                max_execution_seconds=180,
                max_fetches_per_iteration=3,
                target_report_sections=5,
            ),
            "standard": DepthProfile(
                name="standard",
                max_subtopics=5,
                max_questions=8,
                max_iterations=2,
                max_search_requests=12,
                max_sources_per_query=min(6, self.search_max_results_per_query),
                max_llm_calls=36,
                max_execution_seconds=300,
                max_fetches_per_iteration=5,
                target_report_sections=7,
            ),
            "deep": DepthProfile(
                name="deep",
                max_subtopics=6,
                max_questions=12,
                max_iterations=4,
                max_search_requests=22,
                max_sources_per_query=min(8, self.search_max_results_per_query),
                max_llm_calls=55,
                max_execution_seconds=420,
                max_fetches_per_iteration=7,
                target_report_sections=8,
            ),
        }
        base = profiles[depth]
        return DepthProfile(
            name=base.name,
            max_subtopics=base.max_subtopics,
            max_questions=base.max_questions,
            max_iterations=min(base.max_iterations, self.max_research_iterations),
            max_search_requests=min(base.max_search_requests, self.max_total_search_requests),
            max_sources_per_query=base.max_sources_per_query,
            max_llm_calls=min(base.max_llm_calls, self.max_total_llm_calls),
            max_execution_seconds=min(base.max_execution_seconds, self.max_execution_time_seconds),
            max_fetches_per_iteration=base.max_fetches_per_iteration,
            target_report_sections=base.target_report_sections,
        )


@lru_cache
def get_settings() -> Settings:
    """Return cached settings singleton."""
    return Settings()
