"""Deterministic relevance-based context retrieval respecting token budgets.

Works out-of-the-box without requiring a vector database (pgvector can be
plugged in as an optional semantic backend later via the same interface).
"""

from __future__ import annotations

import math
import re
from collections import Counter

from app.services.token_manager import TokenBudgetManager

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "into", "about", "more", "than", "their",
    "which", "when", "what", "will", "would", "could", "should", "also", "been",
    "over", "under", "between", "such", "some", "most", "other", "only", "they",
    "its", "can", "may", "per", "via", "based", "using",
}

_STATUS_BOOST = {
    "verified": 0.35,
    "partially_verified": 0.15,
    "pending": 0.0,
    "unverified": -0.05,
    "contradicted": 0.05,  # Keep visible so writer notes disputes!
}


def _tokenize(text: str) -> list[str]:
    return [t for t in _TOKEN_RE.findall((text or "").lower()) if t not in _STOPWORDS]


class ContextRetriever:
    """Ranks and selects non-duplicate findings fitting a strict token budget."""

    def __init__(self, token_manager: TokenBudgetManager) -> None:
        self.token_manager = token_manager

    def rank_findings(
        self,
        query: str,
        findings: list[dict],
        *,
        top_k: int = 25,
    ) -> list[dict]:
        """Rank findings using BM25-inspired keyword overlap + verification status."""
        if not findings:
            return []

        q_tokens = set(_tokenize(query))
        docs_tokens = [
            _tokenize(f"{f.get('question', '')} {f.get('claim', '')} {f.get('evidence_note', '')}")
            for f in findings
        ]

        # Document frequency for IDF weighting
        n_docs = len(findings)
        df: Counter[str] = Counter()
        for toks in docs_tokens:
            for t in set(toks):
                df[t] += 1

        scored: list[tuple[float, int, dict]] = []
        seen_claims: set[str] = set()

        for idx, (finding, toks) in enumerate(zip(findings, docs_tokens)):
            norm_claim = re.sub(r"\W+", " ", (finding.get("claim") or "").lower()).strip()
            if not norm_claim or norm_claim in seen_claims:
                continue
            seen_claims.add(norm_claim)

            tf = Counter(toks)
            score = 0.0
            for qt in q_tokens:
                if qt in tf:
                    idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
                    score += idf * (1.0 + math.log(tf[qt]))

            score += float(finding.get("confidence", 0.5)) * 0.4
            score += _STATUS_BOOST.get(finding.get("verification_status", "pending"), 0.0)
            scored.append((score, -idx, finding))

        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [item[2] for item in scored[:top_k]]

    def format_findings_for_prompt(
        self,
        query: str,
        findings: list[dict],
        *,
        max_tokens: int,
        top_k: int = 25,
    ) -> str:
        """Select, format, and strictly cap ranked findings within `max_tokens`."""
        ranked = self.rank_findings(query, findings, top_k=top_k)
        lines: list[str] = []
        for f in ranked:
            src_str = ", ".join(f.get("source_ids") or [])
            status = f.get("verification_status", "pending")
            ctype = f.get("claim_type", "fact")
            date = f.get("published_date") or "undated"
            fid = f.get("finding_id", "F?")
            lines.append(
                f"- [{fid}] ({ctype} | {status} | {date} | sources: {src_str}) {f.get('claim', '')}"
            )
        selected = self.token_manager.fit_items_to_budget(lines, max_tokens=max_tokens, separator="\n")
        return "\n".join(selected)
