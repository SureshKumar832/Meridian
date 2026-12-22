"""Token Budget Manager and token-aware document chunker.

Designed for strict context-window safety on limited free-tier LLM models.
Never assumes character count equals token count. Uses `tiktoken` when available,
otherwise applies a conservative multi-feature token estimator.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from app.utils.exceptions import ContextBudgetError

# Optional exact tokenizer; falls back cleanly if not installed.
try:
    import tiktoken  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional dependency
    tiktoken = None

_WORD_RE = re.compile(r"[A-Za-z]+|\d+|[^\sA-Za-z\d]")


@dataclass(frozen=True)
class BudgetReport:
    """Breakdown of estimated tokens for a single LLM request."""

    system_tokens: int
    state_tokens: int
    context_tokens: int
    reserved_output_tokens: int
    safety_margin: int
    max_context_tokens: int

    @property
    def input_tokens(self) -> int:
        return self.system_tokens + self.state_tokens + self.context_tokens

    @property
    def total_reserved(self) -> int:
        return self.input_tokens + self.reserved_output_tokens + self.safety_margin

    @property
    def fits(self) -> bool:
        return self.total_reserved <= self.max_context_tokens

    @property
    def available_for_context(self) -> int:
        return max(
            0,
            self.max_context_tokens
            - self.system_tokens
            - self.state_tokens
            - self.reserved_output_tokens
            - self.safety_margin,
        )


@dataclass(frozen=True)
class TextChunk:
    """Token-bounded chunk preserving source provenance."""

    index: int
    text: str
    token_count: int
    source_code: str
    url: str
    title: str


class TokenBudgetManager:
    """Estimates tokens, enforces budgets, trims payloads, and chunks text."""

    def __init__(
        self,
        max_context_tokens: int = 8192,
        max_output_tokens: int = 1536,
        safety_margin: int = 512,
        model_name: str = "",
    ) -> None:
        self.max_context_tokens = max_context_tokens
        self.max_output_tokens = max_output_tokens
        self.safety_margin = safety_margin
        self.model_name = model_name
        self._encoding = self._load_encoding(model_name)

    @staticmethod
    def _load_encoding(model_name: str):
        if tiktoken is None:
            return None
        try:
            return tiktoken.encoding_for_model(model_name)
        except Exception:
            try:
                return tiktoken.get_encoding("cl100k_base")
            except Exception:
                return None

    @property
    def usable_input_tokens(self) -> int:
        return max(
            256,
            self.max_context_tokens - self.max_output_tokens - self.safety_margin,
        )

    def estimate_tokens(self, text: str) -> int:
        """Estimate token count conservatively.

        When `tiktoken` is available, adds a 10% buffer because Groq models
        (Llama/Mixtral/Qwen/etc.) use slightly different tokenizers.
        Without `tiktoken`, splits into words/digits/punctuation and multiplies
        conservatively (numbers/URLs/JSON often tokenize denser than English prose).
        """
        if not text:
            return 0
        if self._encoding is not None:
            exact = len(self._encoding.encode(text, disallowed_special=()))
            return math.ceil(exact * 1.10)

        pieces = _WORD_RE.findall(text)
        total = 0.0
        for token in pieces:
            if token.isdigit():
                # Digits frequently split into 1-3 digit sub-tokens
                total += max(1.0, len(token) / 2.0)
            elif token.isalpha():
                if len(token) <= 4:
                    total += 1.0
                elif len(token) <= 9:
                    total += 1.35
                else:
                    total += len(token) / 3.2
            else:
                # Punctuation / JSON / markdown symbols
                total += 1.05

        # Take the safer (larger) of structural estimate and char/3.0 heuristic
        char_estimate = len(text) / 3.0
        return math.ceil(max(total, char_estimate) * 1.08)

    def estimate_messages_tokens(self, messages: list[dict[str, str]]) -> int:
        """Estimate total tokens including per-message chat wrapper overhead."""
        total = 4  # priming overhead
        for msg in messages:
            total += 4  # role/content wrapper
            total += self.estimate_tokens(msg.get("role", ""))
            total += self.estimate_tokens(msg.get("content", ""))
        return total

    def inspect_budget(
        self,
        system_prompt: str,
        state_text: str = "",
        context_text: str = "",
        output_tokens: int | None = None,
    ) -> BudgetReport:
        reserved_out = output_tokens if output_tokens is not None else self.max_output_tokens
        return BudgetReport(
            system_tokens=self.estimate_tokens(system_prompt) + 6,
            state_tokens=self.estimate_tokens(state_text) + 4,
            context_tokens=self.estimate_tokens(context_text) + 4,
            reserved_output_tokens=reserved_out,
            safety_margin=self.safety_margin,
            max_context_tokens=self.max_context_tokens,
        )

    def ensure_fits(
        self,
        messages: list[dict[str, str]],
        output_tokens: int | None = None,
    ) -> int:
        """Raise ContextBudgetError if messages + output + margin exceed limit."""
        reserved_out = output_tokens if output_tokens is not None else self.max_output_tokens
        input_est = self.estimate_messages_tokens(messages)
        if input_est + reserved_out + self.safety_margin > self.max_context_tokens:
            raise ContextBudgetError(
                f"Estimated payload ({input_est} input + {reserved_out} output + "
                f"{self.safety_margin} margin) exceeds configured limit "
                f"({self.max_context_tokens} tokens)."
            )
        return input_est

    def truncate_to_tokens(self, text: str, max_tokens: int) -> str:
        """Safely truncate text to stay within `max_tokens`."""
        if max_tokens <= 0 or not text:
            return ""
        if self.estimate_tokens(text) <= max_tokens:
            return text

        # Binary search over character length for accurate cut
        lo, hi = 0, len(text)
        best = ""
        while lo <= hi:
            mid = (lo + hi) // 2
            candidate = text[:mid]
            if self.estimate_tokens(candidate) <= max_tokens:
                best = candidate
                lo = mid + 1
            else:
                hi = mid - 1

        # Prefer breaking cleanly on whitespace / newline near the end
        cut = max(best.rfind("\n"), best.rfind(". "), best.rfind(" "))
        if cut > len(best) * 0.7:
            best = best[:cut].rstrip()
        return best

    def fit_items_to_budget(
        self,
        items: list[str],
        max_tokens: int,
        separator: str = "\n\n",
    ) -> list[str]:
        """Select as many items (in priority order) as fit inside `max_tokens`."""
        if max_tokens <= 0:
            return []
        sep_tokens = self.estimate_tokens(separator)
        selected: list[str] = []
        used = 0
        for item in items:
            cost = self.estimate_tokens(item) + (sep_tokens if selected else 0)
            if used + cost <= max_tokens:
                selected.append(item)
                used += cost
            else:
                # Try skipping oversized item if nothing selected yet, else stop
                if not selected:
                    truncated = self.truncate_to_tokens(item, max_tokens)
                    if truncated:
                        selected.append(truncated)
                break
        return selected

    def chunk_text(
        self,
        text: str,
        *,
        source_code: str,
        url: str,
        title: str,
        chunk_token_size: int = 700,
        chunk_token_overlap: int = 100,
        max_chunks: int = 8,
    ) -> list[TextChunk]:
        """Split a document into overlapping token-bounded chunks.

        Preserves paragraph boundaries where possible and enforces `max_chunks`
        to cap LLM cost on very long pages.
        """
        cleaned = re.sub(r"\n{3,}", "\n\n", (text or "").strip())
        if not cleaned:
            return []

        if chunk_token_overlap >= chunk_token_size:
            chunk_token_overlap = max(0, chunk_token_size // 5)

        paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
        # Split any single huge paragraph into sentence-ish pieces
        segments: list[str] = []
        for para in paragraphs:
            if self.estimate_tokens(para) <= chunk_token_size:
                segments.append(para)
            else:
                sentences = re.split(r"(?<=[.!?])\s+", para)
                buf = ""
                for sent in sentences:
                    if not sent.strip():
                        continue
                    candidate = f"{buf} {sent}".strip() if buf else sent
                    if self.estimate_tokens(candidate) <= chunk_token_size:
                        buf = candidate
                    else:
                        if buf:
                            segments.append(buf)
                        if self.estimate_tokens(sent) <= chunk_token_size:
                            buf = sent
                        else:
                            # Hard slice an exceptionally long sentence/table
                            remaining = sent
                            while remaining:
                                part = self.truncate_to_tokens(remaining, chunk_token_size)
                                if not part:
                                    break
                                segments.append(part)
                                remaining = remaining[len(part) :].lstrip()
                            buf = ""
                if buf:
                    segments.append(buf)

        chunks: list[TextChunk] = []
        current_segs: list[str] = []
        current_tokens = 0

        for seg in segments:
            seg_tokens = self.estimate_tokens(seg)
            if current_segs and current_tokens + seg_tokens > chunk_token_size:
                chunk_text = "\n\n".join(current_segs)
                chunks.append(
                    TextChunk(
                        index=len(chunks),
                        text=chunk_text,
                        token_count=self.estimate_tokens(chunk_text),
                        source_code=source_code,
                        url=url,
                        title=title,
                    )
                )
                if len(chunks) >= max_chunks:
                    return chunks

                # Build overlap tail from previous segments
                overlap_segs: list[str] = []
                overlap_tokens = 0
                if chunk_token_overlap > 0:
                    for prev in reversed(current_segs):
                        pt = self.estimate_tokens(prev)
                        if overlap_tokens + pt <= chunk_token_overlap:
                            overlap_segs.insert(0, prev)
                            overlap_tokens += pt
                        else:
                            break
                current_segs = overlap_segs
                current_tokens = overlap_tokens

            current_segs.append(seg)
            current_tokens += seg_tokens

        if current_segs and len(chunks) < max_chunks:
            chunk_text = "\n\n".join(current_segs)
            chunks.append(
                TextChunk(
                    index=len(chunks),
                    text=chunk_text,
                    token_count=self.estimate_tokens(chunk_text),
                    source_code=source_code,
                    url=url,
                    title=title,
                )
            )
        return chunks
