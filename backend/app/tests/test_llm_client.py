"""Tests for GroqLLMClient error handling, rate limits, context errors, and JSON repair."""

from __future__ import annotations

import json

import httpx
import pytest

from app.config import Settings
from app.schemas.research import SearchQueryPlan
from app.services.llm_service import GroqLLMClient, extract_json_payload
from app.utils.exceptions import ConfigurationError, ContextBudgetError, RateLimitError


def test_extract_json_payload_handles_fences_and_trailing_commas():
    raw = 'Sure! Here is the JSON:\n```json\n{"queries": ["a", "b",],}\n```'
    assert json.loads(extract_json_payload(raw)) == {"queries": ["a", "b"]}


def test_extract_json_payload_strips_think_blocks():
    raw = '<think>Analyzing query options...</think>\n{"queries": ["India AI"]}'
    assert json.loads(extract_json_payload(raw)) == {"queries": ["India AI"]}


@pytest.mark.asyncio
async def test_groq_client_falls_back_on_json_validate_failed():
    seen_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_payloads.append(body)
        if len(seen_payloads) == 1:
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": "Failed to generate JSON.",
                        "type": "invalid_request_error",
                        "code": "json_validate_failed",
                        "failed_generation": "max completion tokens reached before generating a valid document",
                    }
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '<think>done</think>{"queries": ["ABDM AI India"]}'
                        }
                    }
                ],
                "usage": {"prompt_tokens": 20, "completion_tokens": 15},
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http:
        client = GroqLLMClient(
            Settings(
                groq_api_key="gsk_test",
                groq_model="test-reasoning-model",
                max_context_tokens=8192,
                max_output_tokens=1536,
            ),
            http_client=http,
        )
        res = await client.generate_structured(
            "system", "user", SearchQueryPlan, max_output_tokens=450
        )

    assert res.queries == ["ABDM AI India"]
    assert len(seen_payloads) == 2
    assert "response_format" in seen_payloads[0]
    assert "response_format" not in seen_payloads[1]
    assert seen_payloads[1]["max_tokens"] >= seen_payloads[0]["max_tokens"]


def test_groq_client_requires_api_key_and_model():
    with pytest.raises(ConfigurationError, match="GROQ_API_KEY"):
        GroqLLMClient(Settings(groq_api_key="", groq_model=""))

    with pytest.raises(ConfigurationError, match="GROQ_MODEL"):
        GroqLLMClient(Settings(groq_api_key="gsk_test", groq_model=""))


@pytest.mark.asyncio
async def test_groq_client_does_not_blindly_retry_context_error():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            413,
            text="Request too large: maximum context length exceeded",
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http:
        client = GroqLLMClient(
            Settings(
                groq_api_key="gsk_test",
                groq_model="test-model",
                llm_max_retries=3,
            ),
            http_client=http,
        )
        with pytest.raises(ContextBudgetError):
            await client._post_chat(
                [{"role": "user", "content": "hello"}],
                max_output_tokens=200,
                temperature=0.1,
            )
    assert calls == 1


@pytest.mark.asyncio
async def test_groq_client_recovers_from_invalid_json_with_single_repair():
    responses = [
        {"choices": [{"message": {"content": "NOT VALID JSON"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
        {"choices": [{"message": {"content": '{"queries": ["India AI healthcare"]}'}}], "usage": {"prompt_tokens": 15, "completion_tokens": 10}},
    ]
    idx = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal idx
        data = responses[idx]
        idx += 1
        return httpx.Response(200, json=data)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http:
        client = GroqLLMClient(
            Settings(groq_api_key="gsk_test", groq_model="test-model"),
            http_client=http,
        )
        result = await client.generate_structured("system", "user", SearchQueryPlan)
    assert result.queries == ["India AI healthcare"]
    assert idx == 2
    assert client.usage.call_count == 2


@pytest.mark.asyncio
async def test_groq_client_raises_rate_limit_after_retries(monkeypatch):
    async def fast_sleep(_):
        return None

    monkeypatch.setattr("app.services.llm_service.asyncio.sleep", fast_sleep)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"retry-after": "1"}, text="rate limit")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as http:
        client = GroqLLMClient(
            Settings(groq_api_key="gsk_test", groq_model="test-model", llm_max_retries=1),
            http_client=http,
        )
        with pytest.raises(RateLimitError):
            await client.generate_text("sys", "usr")
