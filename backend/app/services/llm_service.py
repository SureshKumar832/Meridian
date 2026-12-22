"""Groq LLM client with token budgeting, concurrency control, and resilient retries.

No model names are hardcoded; the model is always read from configuration.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config import Settings
from app.services.token_manager import TokenBudgetManager
from app.utils.exceptions import (
    ConfigurationError,
    ContextBudgetError,
    ProviderError,
    RateLimitError,
    StructuredOutputError,
)

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)
ProgressCallback = Callable[[str], Awaitable[None]]

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*([\s\S]*?)\s*```", re.IGNORECASE)
_THINK_TAG_RE = re.compile(r"<think>[\s\S]*?</think>", re.IGNORECASE)


def extract_json_payload(raw_text: str) -> str:
    """Extract the most likely JSON object or array from an LLM response."""
    text = _THINK_TAG_RE.sub("", raw_text or "").strip()
    if not text:
        return ""
    fence = _JSON_FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()

    # Locate outermost JSON object or array bounds
    start_obj = text.find("{")
    start_arr = text.find("[")
    if start_obj == -1 and start_arr == -1:
        return text
    if start_obj != -1 and (start_arr == -1 or start_obj < start_arr):
        end = text.rfind("}")
        if end > start_obj:
            text = text[start_obj : end + 1]
    else:
        end = text.rfind("]")
        if end > start_arr:
            text = text[start_arr : end + 1]

    # Strip trailing commas before closing braces/brackets
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return text


@dataclass
class LLMUsageTracker:
    """Tracks token consumption, call counts, and conservative estimated cost."""

    call_count: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    # Conservative placeholder rates per 1M tokens (free-tier Groq is $0, override if needed)
    input_cost_per_million: float = 0.0
    output_cost_per_million: float = 0.0
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)

    async def record(self, prompt_tokens: int, completion_tokens: int) -> None:
        async with self._lock:
            self.call_count += 1
            self.prompt_tokens += max(0, prompt_tokens)
            self.completion_tokens += max(0, completion_tokens)

    @property
    def estimated_cost_usd(self) -> float:
        cost = (self.prompt_tokens / 1_000_000) * self.input_cost_per_million + (
            self.completion_tokens / 1_000_000
        ) * self.output_cost_per_million
        return round(cost, 6)


class BaseLLMClient(ABC):
    """Abstract LLM client interface so agents stay provider-agnostic & mockable."""

    token_manager: TokenBudgetManager
    usage: LLMUsageTracker
    model_name: str

    @abstractmethod
    async def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_status: ProgressCallback | None = None,
    ) -> str:
        """Generate plain text or markdown within the configured token budget."""

    @abstractmethod
    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        *,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_status: ProgressCallback | None = None,
    ) -> T:
        """Generate and validate JSON output conforming to `schema`."""


class GroqLLMClient(BaseLLMClient):
    """Async Groq API client with strict token budgets and bounded retries."""

    def __init__(
        self,
        settings: Settings,
        usage: LLMUsageTracker | None = None,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        if not settings.groq_api_key.strip():
            raise ConfigurationError(
                "GROQ_API_KEY is not configured. Set GROQ_API_KEY in your .env file "
                "or environment variables to run live research."
            )
        if not settings.groq_model.strip():
            raise ConfigurationError(
                "GROQ_MODEL is not configured. Set GROQ_MODEL (for example, a tool/JSON-capable "
                "Groq model from your Groq console) along with MAX_CONTEXT_TOKENS and "
                "MAX_OUTPUT_TOKENS."
            )

        self.api_key = settings.groq_api_key.strip()
        self.model_name = settings.groq_model.strip()
        self.base_url = settings.groq_base_url.rstrip("/")
        self.default_temperature = settings.groq_temperature
        self.default_max_output = settings.max_output_tokens
        self.timeout_seconds = settings.llm_timeout_seconds
        self.max_retries = settings.llm_max_retries
        self.token_manager = TokenBudgetManager(
            max_context_tokens=settings.max_context_tokens,
            max_output_tokens=settings.max_output_tokens,
            safety_margin=settings.token_safety_margin,
            model_name=self.model_name,
        )
        self.usage = usage or LLMUsageTracker()
        self._semaphore = asyncio.Semaphore(settings.max_llm_concurrency)
        self._http_client = http_client

    async def _post_chat(
        self,
        messages: list[dict[str, str]],
        *,
        max_output_tokens: int,
        temperature: float,
        json_mode: bool = False,
        on_status: ProgressCallback | None = None,
    ) -> str:
        # Check token budget before ever touching the network.
        estimated_input = self.token_manager.ensure_fits(
            messages, output_tokens=max_output_tokens
        )

        payload: dict = {
            "model": self.model_name,
            "messages": messages,
            "max_tokens": max_output_tokens,
            "temperature": temperature,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        endpoint = f"{self.base_url}/chat/completions"

        attempt = 0
        json_fallback_used = False
        while True:
            attempt += 1
            try:
                async with self._semaphore:
                    if self._http_client is not None:
                        resp = await self._http_client.post(
                            endpoint,
                            json=payload,
                            headers=headers,
                            timeout=self.timeout_seconds,
                        )
                    else:
                        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                            resp = await client.post(endpoint, json=payload, headers=headers)
            except (httpx.TimeoutException, httpx.ConnectError, httpx.NetworkError) as exc:
                if attempt > self.max_retries:
                    raise ProviderError(f"LLM request failed after {attempt} attempts: {exc}")
                delay = self._backoff_delay(attempt)
                logger.warning("Transient network error (%s); retrying in %.1fs", exc, delay)
                if on_status:
                    await on_status(
                        f"Temporary LLM connection issue; retrying in {delay:.0f}s."
                    )
                await asyncio.sleep(delay)
                continue

            if resp.status_code == 200:
                data = resp.json()
                usage = data.get("usage") or {}
                await self.usage.record(
                    prompt_tokens=int(usage.get("prompt_tokens") or estimated_input),
                    completion_tokens=int(usage.get("completion_tokens") or 0),
                )
                choices = data.get("choices") or []
                if not choices:
                    raise ProviderError("LLM returned an empty choices list.")
                message = choices[0].get("message") or {}
                content = message.get("content") or ""
                if not content.strip():
                    raise ProviderError("LLM returned an empty message content.")
                return content

            body_text = resp.text[:600]
            body_lower = body_text.lower()

            # Context-length exceeded: NEVER blindly retry the same payload
            if resp.status_code in (400, 413) and any(
                marker in body_lower
                for marker in (
                    "context length",
                    "maximum context",
                    "too large",
                    "token limit",
                    "request too large",
                    "reduce the length",
                )
            ):
                raise ContextBudgetError(
                    f"Provider rejected request due to context/token limit: {body_text}"
                )

            # Some models reject response_format=json_object OR fail Groq's strict
            # server-side JSON validator (e.g. reasoning models emitting <think> tags
            # or exhausting a tight max_tokens cap). Fall back once without json_object
            # so our local JSON extractor + Pydantic validator can recover cleanly.
            if (
                resp.status_code == 400
                and json_mode
                and not json_fallback_used
                and any(
                    marker in body_lower
                    for marker in (
                        "response_format",
                        "json_validate_failed",
                        "failed to validate json",
                        "failed to generate json",
                    )
                )
            ):
                logger.warning(
                    "Groq strict JSON validation failed; retrying without response_format=json_object."
                )
                payload.pop("response_format", None)
                json_mode = False
                json_fallback_used = True
                if "max completion tokens reached" in body_lower:
                    room = max(
                        payload["max_tokens"],
                        self.token_manager.max_context_tokens
                        - estimated_input
                        - self.token_manager.safety_margin,
                    )
                    payload["max_tokens"] = min(self.default_max_output, max(payload["max_tokens"], room))
                continue

            if resp.status_code == 429:
                retry_after = self._parse_retry_after(resp.headers.get("retry-after"), body_text)
                if attempt > self.max_retries:
                    raise RateLimitError(
                        "Groq API rate limit reached after maximum retries. Please retry shortly.",
                        retry_after=retry_after,
                    )
                delay = min(retry_after if retry_after is not None else self._backoff_delay(attempt), 45.0)
                logger.warning("Groq rate limit hit; waiting %.1fs (attempt %d)", delay, attempt)
                if on_status:
                    await on_status(
                        f"Rate limit reached on LLM provider; waiting {delay:.0f}s before continuing."
                    )
                await asyncio.sleep(delay)
                continue

            if resp.status_code in (500, 502, 503, 504):
                if attempt > self.max_retries:
                    raise ProviderError(
                        f"Groq API unavailable ({resp.status_code}): {body_text}"
                    )
                delay = self._backoff_delay(attempt)
                if on_status:
                    await on_status(
                        f"LLM provider temporarily busy ({resp.status_code}); retrying in {delay:.0f}s."
                    )
                await asyncio.sleep(delay)
                continue

            if resp.status_code == 401:
                raise ConfigurationError(
                    "Groq API authentication failed (401). Check GROQ_API_KEY."
                )

            raise ProviderError(f"Groq API error ({resp.status_code}): {body_text}")

    @staticmethod
    def _backoff_delay(attempt: int) -> float:
        base = min(2.0 * (2 ** (attempt - 1)), 20.0)
        return base + random.uniform(0.1, 1.2)

    @staticmethod
    def _parse_retry_after(header_value: str | None, body_text: str) -> float | None:
        if header_value:
            try:
                return max(1.0, float(header_value))
            except ValueError:
                pass
        match = re.search(r"try again in\s+(\d+(?:\.\d+)?)\s*(ms|s)", body_text, re.IGNORECASE)
        if match:
            val = float(match.group(1))
            if match.group(2).lower() == "ms":
                return max(1.0, val / 1000.0)
            return max(1.0, val)
        return None

    async def generate_text(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_status: ProgressCallback | None = None,
    ) -> str:
        out_tokens = min(max_output_tokens or self.default_max_output, self.default_max_output)
        temp = self.default_temperature if temperature is None else temperature
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        try:
            return await self._post_chat(
                messages,
                max_output_tokens=out_tokens,
                temperature=temp,
                json_mode=False,
                on_status=on_status,
            )
        except ContextBudgetError:
            # Reduce user prompt payload and retry once — never resend oversized payload
            allowed_user = max(
                200,
                self.token_manager.max_context_tokens
                - self.token_manager.estimate_tokens(system_prompt)
                - out_tokens
                - self.token_manager.safety_margin
                - 128,
            )
            shrunk = self.token_manager.truncate_to_tokens(user_prompt, int(allowed_user * 0.8))
            if on_status:
                await on_status("Payload compacted to stay within model context window.")
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": shrunk},
            ]
            return await self._post_chat(
                messages,
                max_output_tokens=out_tokens,
                temperature=temp,
                json_mode=False,
                on_status=on_status,
            )

    async def generate_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        schema: type[T],
        *,
        max_output_tokens: int | None = None,
        temperature: float | None = None,
        on_status: ProgressCallback | None = None,
    ) -> T:
        # Reasoning models spend output tokens thinking before emitting JSON, so avoid
        # starving structured calls with overly tight per-call caps.
        requested = max_output_tokens or self.default_max_output
        out_tokens = min(self.default_max_output, max(requested, min(self.default_max_output, 1200)))
        temp = 0.1 if temperature is None else temperature
        schema_hint = json.dumps(schema.model_json_schema(), ensure_ascii=True)
        # Keep schema hint concise if huge
        if self.token_manager.estimate_tokens(schema_hint) > 900:
            schema_hint = self.token_manager.truncate_to_tokens(schema_hint, 900)

        full_system = (
            f"{system_prompt.strip()}\n\n"
            "Respond with ONLY a valid JSON object matching this schema (no prose, no markdown):\n"
            f"{schema_hint}"
        )

        # Ensure user prompt fits within remaining budget
        budget = self.token_manager.inspect_budget(
            full_system, context_text=user_prompt, output_tokens=out_tokens
        )
        safe_user = user_prompt
        if not budget.fits:
            safe_user = self.token_manager.truncate_to_tokens(
                user_prompt, max(200, budget.available_for_context)
            )

        messages = [
            {"role": "system", "content": full_system},
            {"role": "user", "content": safe_user},
        ]

        last_error: str = ""
        use_json_mode = True
        for repair_attempt in range(2):
            try:
                raw = await self._post_chat(
                    messages,
                    max_output_tokens=out_tokens,
                    temperature=temp,
                    json_mode=use_json_mode,
                    on_status=on_status,
                )
            except ContextBudgetError:
                if repair_attempt == 0:
                    safe_user = self.token_manager.truncate_to_tokens(
                        safe_user, max(200, int(self.token_manager.estimate_tokens(safe_user) * 0.65))
                    )
                    messages = [
                        {"role": "system", "content": full_system},
                        {"role": "user", "content": safe_user},
                    ]
                    continue
                raise

            extracted = extract_json_payload(raw)
            try:
                parsed = json.loads(extracted)
                return schema.model_validate(parsed)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = str(exc)
                logger.warning(
                    "Structured output validation failed for %s (attempt %d): %s",
                    schema.__name__,
                    repair_attempt + 1,
                    last_error[:240],
                )
                if repair_attempt == 0:
                    use_json_mode = False
                    repair_instruction = (
                        f"Your previous output was invalid for schema {schema.__name__}.\n"
                        f"Error: {last_error[:400]}\n"
                        "Return ONLY a corrected valid JSON object matching all required fields."
                    )
                    messages = [
                        {"role": "system", "content": full_system},
                        {"role": "user", "content": f"{self.token_manager.truncate_to_tokens(safe_user, 900)}\n\n{repair_instruction}"},
                    ]

        raise StructuredOutputError(
            f"Failed to obtain valid {schema.__name__} JSON from model: {last_error[:300]}"
        )
