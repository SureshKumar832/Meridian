"""Agent 3: Information Verification Agent.

Evaluates relevance, flags undated/outdated claims, distinguishes facts vs.
estimates/opinions/predictions, detects cross-source contradictions, and marks
inconclusive claims explicitly as `unverified` (never fabricating verification).
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from app.schemas.research import VerificationResult
from app.services.llm_service import BaseLLMClient, ProgressCallback

logger = logging.getLogger(__name__)


def _is_likely_outdated_or_undated(pub_date: str | None) -> bool:
    if not pub_date:
        return True
    current_year = datetime.now(timezone.utc).year
    for year in range(1990, current_year - 3):
        if str(year) in pub_date:
            return True
    return False


async def run_verifier(
    *,
    llm: BaseLLMClient,
    research_goal: str,
    sources_by_code: dict[str, dict[str, Any]],
    findings: list[dict[str, Any]],
    on_status: ProgressCallback | None = None,
) -> dict[str, Any]:
    """Verify pending findings against collected source evidence."""
    pending = [f for f in findings if f.get("verification_status") == "pending"]
    if not pending:
        return {
            "updated_findings": findings,
            "new_contradictions": [],
            "source_updates": {},
            "summary_note": "No new pending findings to verify.",
        }

    # Build compact evidence packet respecting token budget
    relevant_codes: list[str] = []
    for f in pending:
        for sid in f.get("source_ids") or []:
            if sid in sources_by_code and sid not in relevant_codes:
                relevant_codes.append(sid)

    src_lines: list[str] = []
    for sid in relevant_codes:
        s = sources_by_code[sid]
        date_str = s.get("published_date") or "undated"
        src_lines.append(
            f"[{sid}] tier={s.get('source_tier','secondary')} | date={date_str} | "
            f"domain={s.get('domain','')} | summary={(s.get('summary') or s.get('snippet') or '')[:260]}"
        )

    finding_lines: list[str] = [
        f"[{f['finding_id']}] type={f.get('claim_type','fact')} | sources={','.join(f.get('source_ids') or [])} | "
        f"claim={f.get('claim','')}"
        for f in pending
    ]

    budget = max(550, int(llm.token_manager.usable_input_tokens * 0.65))
    half = max(250, budget // 2)
    src_block = "\n".join(llm.token_manager.fit_items_to_budget(src_lines, max_tokens=half, separator="\n"))
    finding_block = "\n".join(
        llm.token_manager.fit_items_to_budget(finding_lines, max_tokens=half, separator="\n")
    )

    system_prompt = (
        "You are a skeptical Information Verification Agent. Evaluate each pending finding strictly "
        "against the provided source digests.\n"
        "STRICT RULES:\n"
        "- Mark 'verified' ONLY when backed by a primary/authoritative source OR corroborated by >=2 independent sources.\n"
        "- Mark 'partially_verified' when supported by a single secondary source with clear attribution.\n"
        "- Mark 'unverified' when evidence is weak, indirect, undated, or inconclusive.\n"
        "- Mark 'contradicted' when independent sources directly conflict.\n"
        "- Never treat LLM plausibility as verification. Never fabricate citations or dates.\n"
        "- Distinguish claim_type carefully: 'fact', 'estimate', 'opinion', or 'prediction'."
    )
    user_prompt = (
        f"Research goal: {research_goal}\n\n"
        f"Sources:\n{src_block}\n\n"
        f"Pending findings to verify:\n{finding_block}\n\n"
        "Return assessments for each pending finding, any detected contradictions, and source_relevance (0-1)."
    )

    try:
        result = await llm.generate_structured(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            schema=VerificationResult,
            max_output_tokens=1100,
            on_status=on_status,
        )
    except Exception as exc:
        logger.warning("Verification LLM pass failed; marking pending items unverified: %s", exc)
        # Never falsely mark as verified on failure!
        updated = []
        for f in findings:
            item = dict(f)
            if item.get("verification_status") == "pending":
                item["verification_status"] = "unverified"
                item["evidence_note"] = (
                    (item.get("evidence_note") or "") + " [Automated verification unavailable]"
                ).strip()
            updated.append(item)
        return {
            "updated_findings": updated,
            "new_contradictions": [],
            "source_updates": {},
            "summary_note": "Verification encountered an error; pending claims labeled unverified.",
        }

    assessment_map = {a.finding_id: a for a in result.assessments}
    updated_findings: list[dict[str, Any]] = []
    source_updates: dict[str, dict[str, Any]] = {}

    for f in findings:
        item = dict(f)
        fid = item.get("finding_id")
        if fid in assessment_map:
            a = assessment_map[fid]
            # Validate supporting sources actually exist
            valid_support = [
                sid for sid in (a.supporting_source_ids or item.get("source_ids") or [])
                if sid in sources_by_code
            ]
            if not valid_support:
                valid_support = [sid for sid in item.get("source_ids") or [] if sid in sources_by_code]

            status = a.verification_status
            # Deterministic safeguard: don't allow 'verified' with zero valid sources
            # or a single secondary source with no corroboration.
            if status == "verified":
                tiers = [sources_by_code[sid].get("source_tier") for sid in valid_support]
                unique_domains = {sources_by_code[sid].get("domain") for sid in valid_support}
                if not valid_support:
                    status = "unverified"
                elif "primary" not in tiers and len(unique_domains) < 2:
                    status = "partially_verified"

            item["verification_status"] = status
            item["claim_type"] = a.claim_type
            item["source_ids"] = valid_support or item.get("source_ids") or []
            if a.notes:
                item["evidence_note"] = a.notes.strip()[:300]

            for sid in valid_support:
                existing_up = source_updates.setdefault(sid, {"statuses": [], "notes": []})
                existing_up["statuses"].append(status)
                if a.notes:
                    existing_up["notes"].append(a.notes[:160])
        elif item.get("verification_status") == "pending":
            # Inconclusive fallback — never silently assume verified
            item["verification_status"] = "unverified"

        updated_findings.append(item)

    # Apply source relevance and rolled-up verification status
    priority = {
        "verified": 4,
        "contradicted": 3,
        "partially_verified": 2,
        "unverified": 1,
        "pending": 0,
    }
    normalized_source_updates: dict[str, dict[str, Any]] = {}
    for sid, src in sources_by_code.items():
        upd: dict[str, Any] = {
            "is_outdated_or_undated": _is_likely_outdated_or_undated(src.get("published_date"))
        }
        if sid in result.source_relevance:
            upd["relevance_score"] = round(max(0.0, min(1.0, float(result.source_relevance[sid]))), 3)
        if sid in source_updates:
            best_status = max(
                source_updates[sid]["statuses"], key=lambda st: priority.get(st, 0)
            )
            upd["verification_status"] = best_status
            if source_updates[sid]["notes"]:
                upd["verification_notes"] = " | ".join(dict.fromkeys(source_updates[sid]["notes"][:2]))
        normalized_source_updates[sid] = upd

    valid_contradictions: list[dict[str, Any]] = []
    for c in result.contradictions:
        sids = [sid for sid in c.source_ids if sid in sources_by_code]
        valid_contradictions.append(
            {
                "topic": c.topic,
                "description": c.description,
                "source_ids": sids,
                "severity": c.severity,
            }
        )

    return {
        "updated_findings": updated_findings,
        "new_contradictions": valid_contradictions,
        "source_updates": normalized_source_updates,
        "summary_note": result.summary_note or "Verification pass completed.",
    }
