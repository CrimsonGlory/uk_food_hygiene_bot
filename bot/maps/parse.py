"""Extract place hints from a Google Maps URL (offline heuristics)."""

from __future__ import annotations

import re
import urllib.parse
from dataclasses import dataclass, field


@dataclass
class ParsedPlace:
    """Structured hints parsed from a Maps URL or free text."""

    name: str | None = None
    address_hint: str | None = None
    postcode: str | None = None  # set by MatchService.enrich_place from URL/text
    latitude: float | None = None
    longitude: float | None = None
    query_text: str | None = None
    final_url: str | None = None
    parse_notes: list[str] = field(default_factory=list)


_COORD_AT_RE = re.compile(
    r"@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)(?:,(\d+(?:\.\d+)?)z)?",
)
_LL_PARAM_RE = re.compile(r"^[ql]=(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)")


def _unquote(s: str) -> str:
    return urllib.parse.unquote_plus(s.replace("+", " "))


def _extract_coords(url: str) -> tuple[float | None, float | None]:
    m = _COORD_AT_RE.search(url)
    if m:
        try:
            return float(m.group(1)), float(m.group(2))
        except ValueError:
            return None, None
    parsed = urllib.parse.urlparse(url)
    q = urllib.parse.parse_qs(parsed.query)
    for key in ("ll", "center"):
        if key in q and q[key]:
            mm = _LL_PARAM_RE.match(q[key][0])
            if mm:
                try:
                    return float(mm.group(1)), float(mm.group(2))
                except ValueError:
                    pass
    return None, None


def _path_place_name(url: str) -> str | None:
    """/maps/place/Name+Here/@..."""
    parsed = urllib.parse.urlparse(url)
    parts = [p for p in parsed.path.split("/") if p]
    # Typical: maps, place, <name...>, @lat,lon...
    try:
        i = parts.index("place")
    except ValueError:
        return None
    if i + 1 >= len(parts):
        return None
    raw = parts[i + 1]
    if raw.startswith("@"):
        return None
    # Strip trailing coordinate segment if mistakenly captured
    name = _unquote(raw)
    if not name or name.startswith("data="):
        return None
    return name


def _extract_query_q(url: str) -> str | None:
    parsed = urllib.parse.urlparse(url)
    q = urllib.parse.parse_qs(parsed.query)
    for key in ("q", "query", "query_place_id"):
        if key in q and q[key]:
            val = q[key][0]
            if key == "query_place_id":
                continue
            return _unquote(val).strip() or None
    return None


def _split_name_address(q: str) -> tuple[str | None, str | None]:
    """Heuristic: 'Name, Address' or 'Address' only."""
    q = q.strip()
    if not q:
        return None, None
    if "," in q:
        left, right = q.split(",", 1)
        left, right = left.strip(), right.strip()
        if len(left) <= 80 and len(right) >= 5:
            return left, right
    return None, q


def parse_maps_url(url: str) -> ParsedPlace:
    notes: list[str] = []
    p = ParsedPlace(final_url=url)

    lat, lon = _extract_coords(url)
    p.latitude, p.longitude = lat, lon
    if lat is not None:
        notes.append("coords_from_url")

    place = _path_place_name(url)
    if place:
        p.name = place
        notes.append("name_from_place_path")

    qtext = _extract_query_q(url)
    if qtext:
        p.query_text = qtext
        n, addr = _split_name_address(qtext)
        if n and not p.name:
            p.name = n
            p.address_hint = addr
            notes.append("split_q_param")
        elif not p.name:
            p.name = qtext
            notes.append("q_as_name")
        elif addr:
            p.address_hint = addr

    # If we only have coords, keep query_text empty for FTS
    if not p.name and not p.address_hint and p.query_text:
        p.name = p.query_text

    p.parse_notes = notes
    return p


def merge_free_text(place: ParsedPlace, message_text: str) -> ParsedPlace:
    """If user added extra text around the URL, keep it as extra hints."""
    # Caller may strip URL and pass remainder
    extra = message_text.strip()
    if not extra:
        return place
    if place.address_hint:
        place.address_hint = f"{place.address_hint} {extra}"
    elif place.name and extra.lower() not in place.name.lower():
        place.address_hint = extra
    else:
        place.query_text = (place.query_text or place.name or "") + " " + extra
    return place
