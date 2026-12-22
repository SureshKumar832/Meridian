"""URL normalization, domain extraction, and source deduplication helpers."""

from __future__ import annotations

import hashlib
import re
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "fbclid",
    "msclkid",
    "ref",
    "ref_src",
    "mc_cid",
    "mc_eid",
    "igshid",
}

_PRIMARY_DOMAIN_SUFFIXES = (
    ".gov",
    ".gov.in",
    ".nic.in",
    ".edu",
    ".ac.in",
    ".edu.in",
    ".int",
    "who.int",
    "worldbank.org",
    "oecd.org",
    "imf.org",
    "niti.gov.in",
    "mohfw.gov.in",
    "abdm.gov.in",
    "icmr.gov.in",
    "arxiv.org",
    "pubmed.ncbi.nlm.nih.gov",
    "ncbi.nlm.nih.gov",
    "nature.com",
    "thelancet.com",
    "nejm.org",
    "bmj.com",
    "ieee.org",
)


def normalize_url(url: str) -> str:
    """Normalize a URL deterministically for deduplication.

    - Lowercases scheme and host
    - Strips leading `www.`
    - Removes fragment identifiers
    - Removes common tracking query parameters and sorts remaining query params
    - Strips trailing slashes on non-root paths
    """
    raw = (url or "").strip()
    if not raw:
        return ""
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""

    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    if (scheme == "http" and netloc.endswith(":80")) or (
        scheme == "https" and netloc.endswith(":443")
    ):
        netloc = netloc.rsplit(":", 1)[0]

    path = re.sub(r"/{2,}", "/", parsed.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]

    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    filtered_query.sort()
    query = urlencode(filtered_query)

    return urlunparse((scheme, netloc, path, "", query, ""))


def extract_domain(url: str) -> str:
    """Extract clean registered-looking domain (without leading `www.`)."""
    normalized = normalize_url(url)
    if not normalized:
        return ""
    netloc = urlparse(normalized).netloc.lower()
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc


def classify_source_tier(url: str) -> str:
    """Heuristically distinguish primary/authoritative sources from secondary ones."""
    domain = extract_domain(url)
    if not domain:
        return "unknown"
    for suffix in _PRIMARY_DOMAIN_SUFFIXES:
        if domain == suffix or domain.endswith(suffix):
            return "primary"
    return "secondary"


def url_hash(normalized_url: str) -> str:
    """Short stable hash suitable for cache keys and source identifiers."""
    return hashlib.sha256(normalized_url.encode("utf-8")).hexdigest()[:16]


def is_safe_public_url(url: str) -> bool:
    """Basic SSRF guard to avoid fetching localhost/private metadata addresses."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if not host:
        return False
    blocked_exact = {"localhost", "0.0.0.0", "127.0.0.1", "::1", "169.254.169.254"}
    if host in blocked_exact:
        return False
    if host.endswith(".local") or host.endswith(".internal"):
        return False
    # Reject raw private IPv4 literals
    ipv4 = re.fullmatch(r"(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})", host)
    if ipv4:
        a, b = int(ipv4.group(1)), int(ipv4.group(2))
        if a in (10, 127, 0) or (a == 172 and 16 <= b <= 31) or (a == 192 and b == 168):
            return False
        if a == 169 and b == 254:
            return False
    return True
