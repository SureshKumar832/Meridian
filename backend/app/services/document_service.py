"""Safe web document fetching and HTML-to-text extraction."""

from __future__ import annotations

import logging
import re

import httpx
from bs4 import BeautifulSoup

from app.utils.url_utils import is_safe_public_url

logger = logging.getLogger(__name__)

_NOISE_TAGS = (
    "script",
    "style",
    "noscript",
    "svg",
    "iframe",
    "nav",
    "footer",
    "header",
    "aside",
    "form",
    "button",
)


def extract_clean_text_from_html(html: str) -> str:
    """Extract readable main text from HTML, stripping boilerplate chrome."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all(_NOISE_TAGS):
        tag.decompose()

    # Prefer semantic article/main containers when substantial
    main_container = soup.find("article") or soup.find("main") or soup.body or soup
    raw_text = main_container.get_text(separator="\n")

    lines: list[str] = []
    for line in raw_text.splitlines():
        cleaned = re.sub(r"\s+", " ", line).strip()
        if len(cleaned) >= 25 or (cleaned.endswith(":") and len(cleaned) >= 8):
            lines.append(cleaned)

    text = "\n\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


class DocumentService:
    """Fetches permitted public web pages safely with size and timeout caps."""

    def __init__(
        self,
        timeout_seconds: float = 15.0,
        max_bytes: int = 1_500_000,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes
        self._http_client = http_client

    async def fetch_text(self, url: str) -> str | None:
        """Fetch and extract readable text from a URL, or return None gracefully."""
        if not is_safe_public_url(url):
            logger.debug("Skipping unsafe/private URL: %s", url)
            return None

        headers = {
            "User-Agent": (
                "Mozilla/5.0 (compatible; AutonomousResearchAnalyst/1.0; +https://example.org/bot)"
            ),
            "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.5",
        }
        try:
            if self._http_client is not None:
                resp = await self._http_client.get(
                    url, headers=headers, timeout=self.timeout_seconds, follow_redirects=True
                )
            else:
                async with httpx.AsyncClient(
                    timeout=self.timeout_seconds, follow_redirects=True
                ) as client:
                    resp = await client.get(url, headers=headers)
        except Exception as exc:
            logger.debug("Document fetch skipped for %s: %s", url, exc)
            return None

        if resp.status_code != 200:
            return None

        content_type = (resp.headers.get("content-type") or "").lower()
        if not any(ct in content_type for ct in ("text/html", "application/xhtml+xml", "text/plain")):
            return None

        raw_bytes = resp.content[: self.max_bytes]
        if not raw_bytes:
            return None
        encoding = resp.encoding or "utf-8"
        decoded = raw_bytes.decode(encoding, errors="replace")

        if "text/plain" in content_type:
            return re.sub(r"\n{3,}", "\n\n", decoded).strip()

        extracted = extract_clean_text_from_html(decoded)
        return extracted if len(extracted) >= 120 else None
