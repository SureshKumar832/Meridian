"""Agent 5: Report Writer Agent.

Generates comprehensive, evidence-grounded reports SECTION BY SECTION so every
LLM call stays comfortably inside limited Groq context and output token budgets.
Saves completed sections incrementally via callback and never invents citations.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

from app.config import DepthProfile
from app.schemas.research import ReportSection
from app.services.llm_service import BaseLLMClient, ProgressCallback
from app.services.report_service import assemble_markdown_report
from app.services.retrieval import ContextRetriever

logger = logging.getLogger(__name__)

SectionSavedCallback = Callable[[ReportSection, list[ReportSection]], Awaitable[None]]

_CITATION_CODE_RE = re.compile(r"\b(S\d+)\b")


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:60] or "section"


async def run_report_writer(
    *,
    llm: BaseLLMClient,
    query: str,
    scope: str | None,
    research_plan: dict[str, Any],
    findings: list[dict[str, Any]],
    contradictions: list[dict[str, Any]],
    sources: list[dict[str, Any]],
    iteration_count: int,
    profile: DepthProfile,
    on_section_saved: SectionSavedCallback | None = None,
    on_status: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Generate the complete research report section-by-section."""
    retriever = ContextRetriever(llm.token_manager)
    valid_source_codes = {s["source_code"] for s in sources}
    subtopics: list[str] = [str(s) for s in (research_plan.get("subtopics") or []) if str(s).strip()]

    # Build ordered section outline respecting target_report_sections
    outline: list[tuple[str, str, str]] = [
        ("executive-summary", "Executive Summary", "Synthesize headline findings, key numbers, and strategic takeaways across the entire report."),
        ("methodology", "Methodology & Scope", "Explain research scope, iterative multi-agent search strategy, verification standards, and source distribution."),
    ]

    # Allocate dimension sections cleanly
    reserved_tail = 3  # Analysis & Insights, Limitations, Conclusion
    max_topic_sections = max(1, profile.target_report_sections - 2 - reserved_tail)
    topic_groups: list[str] = subtopics[:max_topic_sections]
    if not topic_groups:
        topic_groups = ["Key Research Findings"]

    for topic in topic_groups:
        outline.append(
            (
                _slugify(topic),
                topic,
                f"Present detailed evidence-backed findings specifically on: {topic}. "
                "Include concrete metrics, dates, examples, and a compact markdown comparison table if helpful.",
            )
        )

    outline.extend(
        [
            (
                "analysis-and-insights",
                "Analysis, Trends & Strategic Insights",
                "Synthesize cross-cutting patterns, tensions/contradictions, opportunities, risks, and future implications strictly grounded in evidence.",
            ),
            (
                "limitations",
                "Limitations & Evidence Gaps",
                "Transparently document unverified claims, undated/outdated sources, contradictions, and areas where public evidence was limited.",
            ),
            (
                "conclusion",
                "Conclusion",
                "Deliver a crisp, grounded closing assessment summarizing the overall answer to the research question.",
            ),
        ]
    )

    verified_cnt = sum(1 for f in findings if f.get("verification_status") == "verified")
    partial_cnt = sum(1 for f in findings if f.get("verification_status") == "partially_verified")
    unverified_cnt = sum(1 for f in findings if f.get("verification_status") == "unverified")
    primary_cnt = sum(1 for s in sources if s.get("source_tier") == "primary")
    contradiction_notes = "\n".join(
        f"- {c.get('topic')}: {c.get('description')} (sources: {', '.join(c.get('source_ids') or [])})"
        for c in contradictions[:6]
    )

    system_prompt = (
        "You are a senior Research Report Writer. Write authoritative, analytical, editorial-quality "
        "Markdown for the requested report section ONLY (do NOT include the section's H2 heading itself).\n"
        "STRICT GROUNDING RULES:\n"
        "- Base EVERY factual claim, number, and date strictly on the provided Evidence Pack.\n"
        "- Cite sources inline using exact bracketed IDs like [S1] or [S2, S5].\n"
        "- Distinguish clearly between verified facts, estimates, opinions, and predictions.\n"
        "- Explicitly flag any unverified or contradicted information instead of smoothing it over.\n"
        "- NEVER invent URLs, statistics, quotes, or source IDs."
    )

    sections: list[ReportSection] = []
    evidence_token_budget = max(550, int(llm.token_manager.usable_input_tokens * 0.58))

    for sec_id, heading, instruction in outline:
        if on_status:
            await on_status(f"Drafting report section: {heading}")

        # Retrieve only findings relevant to this section within token budget
        retrieval_query = f"{query} {heading} {instruction}"
        evidence_text = retriever.format_findings_for_prompt(
            retrieval_query,
            findings,
            max_tokens=evidence_token_budget,
            top_k=22,
        )
        if not evidence_text:
            evidence_text = "Limited structured findings available; state data gaps transparently."

        extra_context = ""
        if sec_id == "methodology":
            extra_context = (
                f"\nSession metrics:\n"
                f"- Research depth: {profile.name}\n"
                f"- Supervisor iterations executed: {iteration_count}\n"
                f"- Total deduplicated sources: {len(sources)} ({primary_cnt} primary/authoritative)\n"
                f"- Findings breakdown: {verified_cnt} verified, {partial_cnt} partially verified, "
                f"{unverified_cnt} unverified, {len(contradictions)} contradictions noted\n"
            )
        elif sec_id == "limitations" and contradiction_notes:
            extra_context = f"\nDetected contradictions:\n{contradiction_notes}\n"
        elif sec_id == "analysis-and-insights" and contradiction_notes:
            extra_context = f"\nCross-source contradictions to weigh:\n{contradiction_notes}\n"

        user_prompt = (
            f"Research Question: {query}\n"
            + (f"Scope: {scope}\n" if scope else "")
            + f"\nSection to write: {heading}\n"
            f"Section objective: {instruction}\n"
            f"{extra_context}\n"
            f"Evidence Pack (cite using exact IDs like [S1]):\n{evidence_text}\n\n"
            "Write clear, structured Markdown (paragraphs, bullet points, or concise tables as appropriate). "
            "Target 220-420 words for this section."
        )

        max_out = min(900, llm.token_manager.max_output_tokens)
        try:
            body = await llm.generate_text(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_output_tokens=max_out,
                temperature=0.25,
                on_status=on_status,
            )
        except Exception as exc:
            logger.warning("Failed to write section '%s': %s", heading, exc)
            body = (
                f"*Automated synthesis for this section encountered an upstream error ({type(exc).__name__}). "
                "Please review the verified findings and source explorer for raw evidence.*"
            )

        # Strip accidental duplicate leading H2 heading
        body = re.sub(rf"^##\s+{re.escape(heading)}\s*\n+", "", body.strip(), flags=re.IGNORECASE).strip()

        # Validate inline citation codes match actual collected sources
        cited_codes = [
            code for code in dict.fromkeys(_CITATION_CODE_RE.findall(body))
            if code in valid_source_codes
        ]

        section = ReportSection(
            id=sec_id,
            heading=heading,
            markdown=body,
            source_ids=cited_codes,
        )
        sections.append(section)

        if on_section_saved:
            await on_section_saved(section, list(sections))

    # Build deterministic references list from actual collected sources
    references = [
        {
            "source_code": s["source_code"],
            "title": s["title"],
            "url": s["url"],
            "domain": s["domain"],
            "source_tier": s.get("source_tier", "secondary"),
            "published_date": s.get("published_date"),
            "verification_status": s.get("verification_status", "pending"),
            "relevance_score": s.get("relevance_score", 0.0),
        }
        for s in sources
    ]

    report_title = (research_plan.get("research_goal") or query).strip()
    if len(report_title) > 120:
        report_title = report_title[:117].rsplit(" ", 1)[0] + "..."

    markdown_content = assemble_markdown_report(
        title=report_title,
        query=query,
        scope=scope,
        depth=profile.name,
        sections=sections,
        references=references,
    )
    exec_summary = next((s.markdown for s in sections if s.id == "executive-summary"), "")
    word_count = len(re.findall(r"\S+", markdown_content))

    return {
        "title": report_title,
        "executive_summary": exec_summary,
        "sections": [s.model_dump() for s in sections],
        "markdown_content": markdown_content,
        "references": references,
        "word_count": word_count,
    }
