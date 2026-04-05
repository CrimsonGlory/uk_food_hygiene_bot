"""Scoring helpers for establishment matching."""

from __future__ import annotations

import math
from dataclasses import dataclass

from rapidfuzz import fuzz

from bot.match.normalize import normalize_query_text


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1 - a)))
    return r * c


def text_similarity(a: str | None, b: str | None) -> float:
    if not a or not b:
        return 0.0
    a = normalize_query_text(a)
    b = normalize_query_text(b)
    if not a or not b:
        return 0.0
    return float(
        max(
            fuzz.WRatio(a, b),
            fuzz.token_set_ratio(a, b),
            fuzz.partial_token_sort_ratio(a, b),
        )
    )


def geo_bonus_meters(dist_m: float | None) -> float:
    if dist_m is None:
        return 0.0
    if dist_m <= 40:
        return 14.0
    if dist_m <= 120:
        return 10.0
    if dist_m <= 350:
        return 6.0
    if dist_m <= 800:
        return 3.0
    if dist_m >= 3000:
        return -8.0
    return 0.0


@dataclass
class ScoreBreakdown:
    name: float
    address: float
    postcode: float
    geo: float
    raw_total: float


def combined_score(
    query_name: str | None,
    query_address: str | None,
    cand_name: str,
    cand_address: str,
    postcode_match: bool,
    dist_m: float | None,
) -> tuple[float, ScoreBreakdown]:
    ns = text_similarity(query_name, cand_name)
    as_ = text_similarity(query_address, cand_address) if query_address else 0.0
    ps = 18.0 if postcode_match else 0.0
    gs = geo_bonus_meters(dist_m)

    # Weighted blend on 0..100-ish scale, then bonuses
    base = 0.0
    if query_name:
        base += 0.58 * ns
    if query_address:
        base += 0.37 * as_
    elif query_name:
        # If no address hint, lean more on name
        base += 0.37 * min(ns, as_ if as_ else ns)

    total = base + ps + gs
    # Clamp for sanity
    total = max(0.0, min(120.0, total))
    return total, ScoreBreakdown(name=ns, address=as_, postcode=ps, geo=gs, raw_total=total)
