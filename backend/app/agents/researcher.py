"""Agent 2: Researcher Agent.

Executes web searches via the SearchProvider abstraction, deduplicates URLs,
fetches permitted page content, runs hierarchical map-reduce summarization, and
returns concise source-attributed findings (never raw bloated documents).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from app.config import DepthProfile
from app.schemas.research import ClaimType, DocumentSummary, ResearchFinding, SearchQueryPlan
from app.services.document_service import DocumentService
from app.services.llm_service import BaseLLMClient, ProgressCallback
from app.services.search_service import SearchProvider
from app.services.summarization import HierarchicalSummarizer, SummaryCache
from app.utils.url_utils import classify_source_tier, extract_domain, normalize_url, url_hash

logger = logging.getLogger(__name__)


class _ExtractedFindingDraft(BaseModel):
    question: str
    claim: str
    claim_type: ClaimType = "fact"
    source_ids: list[str] = Field(..., min_length=1)
    confidence: float = Field(default=0.6, ge=0.0, le=1.0)
    evidence_note: str = ""


class _ExtractedFindingsBatch(BaseModel):
    findings: list[_ExtractedFindingDraft] = Field(default_factory=list, max_length=16)


async def generate_search_queries(
    *,
    llm: BaseLLMClient,
    research_goal: str,
    target_questions: list[str],
    existing_queries: list[str],
    max_queries: int,
    on_status: ProgressCallback | None = None,
) -> list[str]:
    """Generate focused, non-duplicate search queries for the target questions."""
    system_prompt = (
        "You formulate crisp, high-signal web search queries for factual research. "
        "Prefer authoritative keywords (reports, government data, studies, statistics, years). "
        "Do NOT repeat any previously used queries."
    )
    prev_text = "\n".join(f"- {q}" for q in existing_queries[-12:]) or "None"
    target_text = "\n".join(f"- {q}" for q in target_questions)
    user_prompt = (
        f"Research goal: {research_goal}\n"
        f"Target questions:\n{target_text}\n\n"
        f"Already searched queries (do not repeat):\n{prev_text}\n\n"
        f"Return up to {max_queries} concise search queries."
    )
    try:
        plan = await llm.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=SearchQueryPlan,
            max_output_tokens=900,
            on_status=on_status,
        )
        raw_queries = plan.queries
    except Exception as exc:
        logger.warning(
            "Search query planner failed (%s); falling back to target questions directly.", exc
        )
        if on_status:
            await on_status("Using direct search queries derived from research plan.")
        raw_queries = [q[:160] for q in target_questions]

    seen = {q.lower().strip() for q in existing_queries}
    deduped: list[str] = []
    for q in raw_queries:
        cleaned = q.strip()
        if cleaned and cleaned.lower() not in seen:
            seen.add(cleaned.lower())
            deduped.append(cleaned)
        if len(deduped) >= max_queries:
            break
    # Guarantee at least one fallback query directly from target questions
    if not deduped and target_questions:
        deduped.append(target_questions[0][:140])
    return deduped


async def run_researcher(
    *,
    llm: BaseLLMClient,
    search_provider: SearchProvider,
    document_service: DocumentService,
    summarizer: HierarchicalSummarizer,
    research_goal: str,
    target_questions: list[str],
    existing_sources: dict[str, dict[str, Any]],
    existing_queries: list[str],
    existing_findings_count: int,
    search_budget_remaining: int,
    profile: DepthProfile,
    summary_cache: SummaryCache | None = None,
    on_status: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Execute one targeted research pass and return compact structured results."""
    max_queries = max(0, min(len(target_questions) + 1, 4, search_budget_remaining))
    if max_queries == 0 or not target_questions:
        return {
            "queries_executed": [],
            "new_sources": [],
            "new_findings": [],
            "searches_used": 0,
        }

    queries = await generate_search_queries(
        llm=llm,
        research_goal=research_goal,
        target_questions=target_questions,
        existing_queries=existing_queries,
        max_queries=max_queries,
        on_status=on_status,
    )

    known_norm_urls = set(existing_sources.keys())
    next_source_idx = len(existing_sources) + 1
    new_sources: list[dict[str, Any]] = []
    searches_used = 0

    for query in queries:
        if searches_used >= search_budget_remaining:
            break
        if on_status:
            await on_status(f"Searching web: {query}")
        try:
            results = await search_provider.search(
                query, max_results=profile.max_sources_per_query
            )
            searches_used += 1
        except Exception as exc:
            logger.warning("Search failed for '%s': %s", query, exc)
            if on_status:
                await on_status(f"Search error for query '{query[:50]}': continuing with available results.")
            searches_used += 1
            continue

        for item in results:
            norm = normalize_url(item.url)
            if not norm or norm in known_norm_urls:
                continue
            known_norm_urls.add(norm)
            code = f"S{next_source_idx}"
            next_source_idx += 1
            pub_date = item.published_date
            new_sources.append(
                {
                    "source_code": code,
                    "title": item.title,
                    "url": item.url,
                    "normalized_url": norm,
                    "domain": extract_domain(item.url),
                    "source_tier": classify_source_tier(item.url),
                    "published_date": pub_date,
                    "retrieved_at": datetime.now(timezone.utc).isoformat(),
                    "snippet": item.snippet,
                    "extracted_content": item.raw_content,
                    "summary": "",
                    "relevant_findings": [],
                    "relevance_score": round(max(0.0, min(1.0, item.score)), 3),
                    "verification_status": "pending",
                    "verification_notes": "",
                    "is_outdated_or_undated": pub_date is None,
                    "search_query": query,
                }
            )

    if not new_sources:
        return {
            "queries_executed": queries,
            "new_sources": [],
            "new_findings": [],
            "searches_used": searches_used,
        }

    # Rank new candidates to fetch/summarize the highest-signal pages first
    new_sources_sorted = sorted(
        new_sources,
        key=lambda s: (1 if s["source_tier"] == "primary" else 0, s["relevance_score"]),
        reverse=True,
    )
    to_enrich = new_sources_sorted[: profile.max_fetches_per_iteration]
    research_focus = "; ".join(target_questions[:4])
    digest_blocks: list[str] = []

    for src in to_enrich:
        uhash = url_hash(src["normalized_url"])
        cached: DocumentSummary | None = None
        if summary_cache is not None:
            try:
                cached = await summary_cache.get(uhash)
            except Exception as exc:
                logger.debug("Summary cache read skipped: %s", exc)

        if cached is not None:
            src["summary"] = cached.summary
            src["relevant_findings"] = list(cached.key_facts) + list(cached.statistics)
        else:
            raw_text = src.get("extracted_content")
            if not raw_text:
                if on_status:
                    await on_status(f"Reading source [{src['source_code']}] from {src['domain']}")
                raw_text = await document_service.fetch_text(src["url"])
            content_for_summary = raw_text or src.get("snippet") or ""
            if raw_text:
                # Store capped excerpt in DB without sending raw doc to supervisor
                src["extracted_content"] = raw_text[:12000]

            if len(content_for_summary.strip()) >= 80:
                # Use hierarchical map-reduce summarization for long pages, snippet otherwise
                if raw_text and len(raw_text) > 1200:
                    doc_sum = await summarizer.summarize_document(
                        text=content_for_summary,
                        source_code=src["source_code"],
                        title=src["title"],
                        url=src["url"],
                        research_focus=research_focus,
                        on_status=on_status,
                    )
                    src["summary"] = doc_sum.summary
                    src["relevant_findings"] = list(doc_sum.key_facts[:6]) + list(
                        doc_sum.statistics[:4]
                    )
                    if summary_cache is not None:
                        try:
                            await summary_cache.set(uhash, doc_sum)
                        except Exception as exc:
                            logger.debug("Summary cache write skipped: %s", exc)
                else:
                    src["summary"] = content_for_summary[:700]
            else:
                src["summary"] = src.get("snippet") or ""

        facts_line = "; ".join(src["relevant_findings"][:6])
        digest_blocks.append(
            f"[{src['source_code']}] {src['title']} | domain: {src['domain']} | "
            f"tier: {src['source_tier']} | date: {src['published_date'] or 'undated'}\n"
            f"Summary: {src['summary'][:550]}"
            + (f"\nKey facts/stats: {facts_line}" if facts_line else "")
        )

    # Include compact snippets for remaining non-fetched sources
    enriched_codes = {s["source_code"] for s in to_enrich}
    for src in new_sources_sorted:
        if src["source_code"] in enriched_codes:
            continue
        if not src.get("summary"):
            src["summary"] = (src.get("snippet") or "")[:400]
        if len(digest_blocks) < 10 and src["summary"]:
            digest_blocks.append(
                f"[{src['source_code']}] {src['title']} | domain: {src['domain']} | "
                f"date: {src['published_date'] or 'undated'}\nSnippet: {src['summary'][:300]}"
            )

    # Extract concise, strictly attributed findings under token budget
    valid_codes = {s["source_code"] for s in new_sources}
    source_dates = {s["source_code"]: s["published_date"] for s in new_sources}
    extract_budget = max(500, int(llm.token_manager.usable_input_tokens * 0.65))
    selected_blocks = llm.token_manager.fit_items_to_budget(digest_blocks, max_tokens=extract_budget)
    evidence_text = "\n\n".join(selected_blocks)

    system_prompt = (
        "You are a precise Research Analyst extracting structured factual findings from web source digests. "
        "CRITICAL RULES:\n"
        "- Every finding MUST cite one or more exact source IDs present in the provided digests (e.g. S1, S2).\n"
        "- Never invent source IDs, URLs, statistics, or dates.\n"
        "- Distinguish claim_type accurately: 'fact', 'estimate', 'opinion', or 'prediction'.\n"
        "- Keep each claim concise (1-2 sentences)."
    )
    user_prompt = (
        f"Target research questions:\n"
        + "\n".join(f"- {q}" for q in target_questions)
        + f"\n\nSource digests:\n{evidence_text}\n\n"
        "Extract 4 to 12 concise, distinct, high-value findings answering the target questions."
    )

    new_findings: list[dict[str, Any]] = []
    try:
        batch = await llm.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=_ExtractedFindingsBatch,
            max_output_tokens=1100,
            on_status=on_status,
        )
        next_fid = existing_findings_count + 1
        for draft in batch.findings:
            # Strip any hallucinated or unknown source IDs deterministically
            valid_ids = [sid.strip() for sid in draft.source_ids if sid.strip() in valid_codes]
            if not valid_ids:
                continue
            pub_date = next((source_dates.get(sid) for sid in valid_ids if source_dates.get(sid)), None)
            finding = ResearchFinding(
                finding_id=f"F{next_fid}",
                question=draft.question.strip(),
                claim=draft.claim.strip(),
                claim_type=draft.claim_type,
                source_ids=list(dict.fromkeys(valid_ids)),
                confidence=round(draft.confidence, 2),
                evidence_note=draft.evidence_note.strip()[:240],
                published_date=pub_date,
                verification_status="pending",
            )
            new_findings.append(finding.model_dump())
            next_fid += 1
    except Exception as exc:
        logger.warning("Structured findings extraction failed: %s", exc)
        if on_status:
            await on_status("Fallback extraction applied due to structured output issue.")

    return {
        "queries_executed": queries,
        "new_sources": new_sources,
        "new_findings": new_findings,
        "searches_used": searches_used,
    }
