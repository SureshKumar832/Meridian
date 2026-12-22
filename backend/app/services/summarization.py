"""Hierarchical map-reduce summarization pipeline respecting strict token budgets."""

from __future__ import annotations

import logging
from typing import Protocol

from app.schemas.research import ChunkExtraction, DocumentSummary
from app.services.llm_service import BaseLLMClient, ProgressCallback
from app.services.token_manager import TextChunk, TokenBudgetManager

logger = logging.getLogger(__name__)


class SummaryCache(Protocol):
    """Optional cache interface for reusing document summaries across sessions."""

    async def get(self, url_hash: str) -> DocumentSummary | None: ...
    async def set(self, url_hash: str, summary: DocumentSummary) -> None: ...


class HierarchicalSummarizer:
    """Summarizes long documents via map-reduce with recursive group reduction."""

    def __init__(
        self,
        llm: BaseLLMClient,
        token_manager: TokenBudgetManager,
        chunk_token_size: int = 700,
        chunk_token_overlap: int = 100,
        max_chunks_per_document: int = 8,
    ) -> None:
        self.llm = llm
        self.token_manager = token_manager
        self.chunk_token_size = chunk_token_size
        self.chunk_token_overlap = chunk_token_overlap
        self.max_chunks_per_document = max_chunks_per_document

    async def summarize_document(
        self,
        *,
        text: str,
        source_code: str,
        title: str,
        url: str,
        research_focus: str,
        on_status: ProgressCallback | None = None,
    ) -> DocumentSummary:
        """Run map-reduce summarization preserving source attribution."""
        cleaned = (text or "").strip()
        if not cleaned:
            return DocumentSummary(
                source_code=source_code,
                title=title,
                url=url,
                summary="No extractable text available from this source.",
            )

        chunks = self.token_manager.chunk_text(
            cleaned,
            source_code=source_code,
            url=url,
            title=title,
            chunk_token_size=self.chunk_token_size,
            chunk_token_overlap=self.chunk_token_overlap,
            max_chunks=self.max_chunks_per_document,
        )

        # Single short chunk: fast direct extraction (saves LLM calls on free tier)
        if len(chunks) == 1:
            extraction = await self._map_chunk(chunks[0], research_focus, on_status=on_status)
            return DocumentSummary(
                source_code=source_code,
                title=title,
                url=url,
                summary=extraction.summary,
                key_facts=extraction.key_facts,
                statistics=extraction.statistics,
            )

        # Map stage: summarize chunks independently (never concatenate raw chunks)
        mapped: list[ChunkExtraction] = []
        for chunk in chunks:
            try:
                ext = await self._map_chunk(chunk, research_focus, on_status=on_status)
                mapped.append(ext)
            except Exception as exc:
                logger.warning("Chunk %d summarization failed for %s: %s", chunk.index, source_code, exc)

        if not mapped:
            return DocumentSummary(
                source_code=source_code,
                title=title,
                url=url,
                summary=self.token_manager.truncate_to_tokens(cleaned, 200),
            )

        # Reduce stage: recursively merge groups if combined summaries exceed budget
        return await self._reduce_extractions(
            mapped,
            source_code=source_code,
            title=title,
            url=url,
            research_focus=research_focus,
            on_status=on_status,
        )

    async def _map_chunk(
        self,
        chunk: TextChunk,
        research_focus: str,
        on_status: ProgressCallback | None = None,
    ) -> ChunkExtraction:
        system = (
            "You are a precise research extraction engine. Extract ONLY facts and statistics "
            "explicitly stated in the provided chunk. Do not invent numbers, dates, or claims. "
            "Keep summary concise (<=120 words)."
        )
        user = (
            f"Research focus: {research_focus}\n"
            f"Source: [{chunk.source_code}] {chunk.title} ({chunk.url})\n"
            f"Chunk {chunk.index + 1}:\n{chunk.text}"
        )
        return await self.llm.generate_structured(
            system, user, ChunkExtraction, max_output_tokens=1024, on_status=on_status
        )

    async def _reduce_extractions(
        self,
        extractions: list[ChunkExtraction],
        *,
        source_code: str,
        title: str,
        url: str,
        research_focus: str,
        on_status: ProgressCallback | None = None,
        depth: int = 0,
    ) -> DocumentSummary:
        blocks: list[str] = []
        for idx, ext in enumerate(extractions, start=1):
            facts = "; ".join(ext.key_facts)
            stats = "; ".join(ext.statistics)
            blocks.append(
                f"Part {idx}: {ext.summary}"
                + (f"\nFacts: {facts}" if facts else "")
                + (f"\nStats: {stats}" if stats else "")
            )

        reduce_budget = max(450, int(self.token_manager.usable_input_tokens * 0.65))
        combined = "\n\n".join(blocks)

        # If combined summaries are too large, group and reduce recursively
        if self.token_manager.estimate_tokens(combined) > reduce_budget and depth < 3 and len(extractions) > 2:
            groups: list[list[ChunkExtraction]] = []
            cur_group: list[ChunkExtraction] = []
            cur_tokens = 0
            for ext, block in zip(extractions, blocks):
                bt = self.token_manager.estimate_tokens(block)
                if cur_group and cur_tokens + bt > reduce_budget:
                    groups.append(cur_group)
                    cur_group = []
                    cur_tokens = 0
                cur_group.append(ext)
                cur_tokens += bt
            if cur_group:
                groups.append(cur_group)

            intermediate: list[ChunkExtraction] = []
            for grp in groups:
                reduced = await self._reduce_extractions(
                    grp,
                    source_code=source_code,
                    title=title,
                    url=url,
                    research_focus=research_focus,
                    on_status=on_status,
                    depth=depth + 1,
                )
                intermediate.append(
                    ChunkExtraction(
                        summary=reduced.summary,
                        key_facts=reduced.key_facts[:6],
                        statistics=reduced.statistics[:5],
                    )
                )
            return await self._reduce_extractions(
                intermediate,
                source_code=source_code,
                title=title,
                url=url,
                research_focus=research_focus,
                on_status=on_status,
                depth=depth + 1,
            )

        system = (
            "Combine chunk summaries from ONE source into a single concise, deduplicated "
            "document summary. Highlight any internal contradictions. Never invent facts "
            "not present in the chunk summaries. Keep source attribution exact."
        )
        safe_combined = self.token_manager.truncate_to_tokens(combined, reduce_budget)
        user = (
            f"Research focus: {research_focus}\n"
            f"Source ID: {source_code}\nTitle: {title}\nURL: {url}\n\n"
            f"Chunk summaries:\n{safe_combined}"
        )
        return await self.llm.generate_structured(
            system, user, DocumentSummary, max_output_tokens=1200, on_status=on_status
        )
