"""Text and postcode normalization for UK addresses and business names."""

from __future__ import annotations

import re
import unicodedata
from typing import Iterable

# UK outward postcode pattern (rough)
_POSTCODE_RE = re.compile(
    r"\b([A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2})\b",
    re.IGNORECASE,
)

# Expand common abbreviations (token -> canonical) for matching
_STREET_ABBREV = {
    "st": "street",
    "rd": "road",
    "ave": "avenue",
    "av": "avenue",
    "dr": "drive",
    "ln": "lane",
    "ct": "court",
    "cl": "close",
    "pl": "place",
    "sq": "square",
    "ter": "terrace",
    "terr": "terrace",
    "cres": "crescent",
    "cr": "crescent",
    "gdns": "gardens",
    "gdn": "garden",
    "hwy": "highway",
}

_STOPWORDS = {
    "the",
    "and",
    "ltd",
    "limited",
    "plc",
    "uk",
    "gb",
    "restaurant",
    "cafe",
    "bar",
    "grill",
    "kitchen",
    "at",
    "of",
    "in",
    "by",
}


def strip_accents(s: str) -> str:
    nk = unicodedata.normalize("NFKD", s)
    return "".join(c for c in nk if not unicodedata.combining(c))


def extract_uk_postcode(text: str | None) -> str | None:
    if not text:
        return None
    m = _POSTCODE_RE.search(text.upper().replace("\n", " "))
    if not m:
        return None
    return normalize_postcode(m.group(1))


def normalize_postcode(pc: str | None) -> str | None:
    """Normalise to a single space before the inward code (e.g. M1 1AA, SW1A 1AA)."""
    if not pc:
        return None
    s = strip_accents(pc).upper().strip()
    s = re.sub(r"\s+", "", s)
    if len(s) < 5 or len(s) > 7:
        return None
    # Inward is always digit + 2 letters; outward is 2–4 chars (handles M1, SW1A, etc.).
    m = re.match(r"^(.{2,4})(\d[A-Z]{2})$", s)
    if not m:
        return None
    outward, inward = m.group(1), m.group(2)
    return f"{outward} {inward}"


def norm_postcode_key(pc: str | None) -> str | None:
    """Index key: no spaces, uppercase."""
    n = normalize_postcode(pc)
    if not n:
        return None
    return n.replace(" ", "")


def tokenize(s: str) -> list[str]:
    s = strip_accents(s).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    parts = [p for p in s.split() if p]
    out: list[str] = []
    for p in parts:
        if p in _STOPWORDS:
            continue
        if len(p) < 2:
            continue
        if p in _STREET_ABBREV:
            out.append(_STREET_ABBREV[p])
        else:
            out.append(p)
    return out


def normalize_query_text(s: str) -> str:
    """Single string for fuzzy compare."""
    return " ".join(tokenize(s))


def build_fts_body(
    business_name: str,
    line1: str | None = None,
    line2: str | None = None,
    line3: str | None = None,
    line4: str | None = None,
) -> str:
    parts: list[str] = []
    for chunk in (business_name, line1, line2, line3, line4):
        if chunk:
            parts.append(normalize_query_text(chunk))
    return " ".join(parts)


def fts_match_terms(query: str) -> list[str]:
    """Tokens suitable for FTS5 prefix match."""
    toks = tokenize(query)
    # Prefer slightly longer tokens to reduce noise
    return [t for t in toks if len(t) >= 3][:8]


def escape_fts_token(tok: str) -> str:
    """Escape a token for FTS5 MATCH (double-quote internal quotes)."""
    t = tok.replace('"', '""')
    return f'"{t}"*'


def build_fts_query(terms: Iterable[str]) -> str | None:
    terms = list(terms)
    if not terms:
        return None
    parts = [escape_fts_token(t) for t in terms]
    return " AND ".join(parts)


def lat_lon_grid(lat: float | None, lon: float | None) -> tuple[int | None, int | None]:
    if lat is None or lon is None:
        return None, None
    try:
        la = float(lat)
        lo = float(lon)
    except (TypeError, ValueError):
        return None, None
    if not (-90 <= la <= 90) or not (-180 <= lo <= 180):
        return None, None
    # ~1.1 km cells at UK latitudes; good enough for prefilter
    return int(round(la * 100)), int(round(lo * 100))
