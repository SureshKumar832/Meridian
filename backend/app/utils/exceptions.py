"""Custom domain exceptions with safe, user-facing messages."""

from __future__ import annotations


class ResearchAnalystError(Exception):
    """Base error for the Autonomous Research Analyst backend."""


class ConfigurationError(ResearchAnalystError):
    """Raised when required environment variables (API keys, model name) are missing."""


class ContextBudgetError(ResearchAnalystError):
    """Raised when an LLM payload exceeds the configured token budget."""


class RateLimitError(ResearchAnalystError):
    """Raised when an upstream API rate limit cannot be recovered within retry bounds."""

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ProviderError(ResearchAnalystError):
    """Raised for transient or permanent upstream LLM/search provider errors."""


class StructuredOutputError(ResearchAnalystError):
    """Raised when an LLM fails to produce valid structured JSON matching a schema."""


class ResearchCancelledError(ResearchAnalystError):
    """Raised cooperatively when a user cancels an active research session."""


class ExecutionLimitError(ResearchAnalystError):
    """Raised when configured iteration/search/LLM/time hard caps are reached."""
