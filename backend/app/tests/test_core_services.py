"""Unit tests for token budget management, chunking, summarization, retrieval, and URL utils."""

from __future__ import annotations

import pytest

from app.schemas.research import ChunkExtraction, DocumentSummary
from app.services.retrieval import ContextRetriever
from app.services.summarization import HierarchicalSummarizer
from app.services.token_manager import TokenBudgetManager
from app.utils.exceptions import ContextBudgetError
from app.utils.url_utils import classify_source_tier, is_safe_public_url, normalize_url


def test_normalize_url_deduplicates_tracking_and_www():
    u1 = normalize_url("https://www.Example.com/report/ai/?utm_source=twitter&b=2&a=1#section")
    u2 = normalize_url("https://example.com/report/ai?a=1&b=2")
    assert u1 == u2 == "https://example.com/report/ai?a=1&b=2"


def test_classify_source_tier():
    assert classify_source_tier("https://abdm.gov.in/overview") == "primary"
    assert classify_source_tier("https://pubmed.ncbi.nlm.nih.gov/12345") == "primary"
    assert classify_source_tier("https://someblog.example.com/post") == "secondary"


def test_ssrf_guard_blocks_private_addresses():
    assert is_safe_public_url("http://127.0.0.1:8000/secret") is False
    assert is_safe_public_url("http://localhost/admin") is False
    assert is_safe_public_url("http://169.254.169.254/latest/meta-data") is False
    assert is_safe_public_url("http://10.0.0.5/internal") is False
    assert is_safe_public_url("https://abdm.gov.in/mission") is True


def test_token_budget_manager_rejects_oversized_payload():
    tm = TokenBudgetManager(max_context_tokens=1024, max_output_tokens=256, safety_margin=128)
    big_text = "healthcare artificial intelligence diagnostics " * 250
    with pytest.raises(ContextBudgetError):
        tm.ensure_fits([{"role": "user", "content": big_text}])


def test_token_budget_manager_fit_items_and_truncate():
    tm = TokenBudgetManager(max_context_tokens=2048, max_output_tokens=256, safety_margin=128)
    items = [f"Finding {i}: AI diagnostics improve accuracy across Indian hospitals." for i in range(20)]
    fitted = tm.fit_items_to_budget(items, max_tokens=120)
    assert 1 <= len(fitted) < len(items)
    joined = "\n\n".join(fitted)
    assert tm.estimate_tokens(joined) <= 120


def test_token_aware_chunking_respects_max_chunks_and_overlap():
    tm = TokenBudgetManager(max_context_tokens=4096, max_output_tokens=512, safety_margin=128)
    paragraphs = [
        f"Paragraph {i}: India's digital health ecosystem expanded with telemedicine and AI screening tools."
        for i in range(30)
    ]
    doc = "\n\n".join(paragraphs)
    chunks = tm.chunk_text(
        doc,
        source_code="S1",
        url="https://example.org/doc",
        title="Test Doc",
        chunk_token_size=120,
        chunk_token_overlap=25,
        max_chunks=4,
    )
    assert 2 <= len(chunks) <= 4
    for ch in chunks:
        assert ch.source_code == "S1"
        assert ch.url == "https://example.org/doc"
        assert ch.token_count <= 140  # small tolerance for rounding


@pytest.mark.asyncio
async def test_hierarchical_summarization_map_reduce(mock_llm):
    tm = TokenBudgetManager(max_context_tokens=4096, max_output_tokens=512, safety_margin=128)
    summarizer = HierarchicalSummarizer(
        llm=mock_llm,
        token_manager=tm,
        chunk_token_size=100,
        chunk_token_overlap=20,
        max_chunks_per_document=3,
    )
    long_text = "\n\n".join(
        [f"Section {i}: ABDM and AI radiology deployments grew rapidly in tier-2 Indian cities." for i in range(25)]
    )
    summary = await summarizer.summarize_document(
        text=long_text,
        source_code="S1",
        title="Long Report",
        url="https://example.org/long",
        research_focus="India healthcare AI",
    )
    assert isinstance(summary, DocumentSummary)
    assert mock_llm.structured_calls.count("ChunkExtraction") >= 2
    assert "DocumentSummary" in mock_llm.structured_calls


def test_context_retriever_ranks_deduplicates_and_budgets():
    tm = TokenBudgetManager(max_context_tokens=4096, max_output_tokens=512, safety_margin=128)
    retriever = ContextRetriever(tm)
    findings = [
        {"finding_id": "F1", "claim": "ABDM boosts AI interoperability in India.", "verification_status": "verified", "confidence": 0.9, "source_ids": ["S1", "S2"]},
        {"finding_id": "F2", "claim": "ABDM boosts AI interoperability in India.", "verification_status": "pending", "confidence": 0.4, "source_ids": ["S1"]},  # duplicate
        {"finding_id": "F3", "claim": "Global wheat prices shifted in 2022.", "verification_status": "unverified", "confidence": 0.5, "source_ids": ["S3"]},
    ]
    ranked = retriever.rank_findings("ABDM AI India healthcare", findings, top_k=5)
    assert len(ranked) == 2
    assert ranked[0]["finding_id"] == "F1"

    formatted = retriever.format_findings_for_prompt("ABDM AI", findings, max_tokens=150)
    assert "F1" in formatted
    assert tm.estimate_tokens(formatted) <= 150
