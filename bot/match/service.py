"""Offline establishment matching against SQLite FHRS data."""

from __future__ import annotations

import logging
import sqlite3
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Sequence

from bot.config import (
    DATABASE_PATH,
    MATCH_HIGH_GAP,
    MATCH_HIGH_MIN_SCORE,
    MATCH_MAX_CANDIDATES_PREFILTER,
    MATCH_MEDIUM_MIN_SCORE,
)
from bot.maps.parse import ParsedPlace
from bot.match.normalize import (
    build_fts_query,
    extract_uk_postcode,
    fts_match_terms,
    lat_lon_grid,
    norm_postcode_key,
    normalize_postcode,
)
from bot.match.scoring import ScoreBreakdown, combined_score, haversine_m

log = logging.getLogger(__name__)


class Confidence(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


@dataclass
class Establishment:
    fhrs_id: int
    business_name: str
    address_line1: str | None
    address_line2: str | None
    address_line3: str | None
    address_line4: str | None
    postcode: str | None
    norm_postcode: str | None
    latitude: float | None
    longitude: float | None
    rating_value: str | None
    rating_date: str | None
    rating_key: str | None
    local_authority_name: str | None
    local_authority_code: str | None
    business_type: str | None
    scheme_type: str | None
    new_rating_pending: str | None

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> Establishment:
        return cls(
            fhrs_id=int(row["fhrs_id"]),
            business_name=row["business_name"],
            address_line1=row["address_line1"],
            address_line2=row["address_line2"],
            address_line3=row["address_line3"],
            address_line4=row["address_line4"],
            postcode=row["postcode"],
            norm_postcode=row["norm_postcode"],
            latitude=row["latitude"],
            longitude=row["longitude"],
            rating_value=row["rating_value"],
            rating_date=row["rating_date"],
            rating_key=row["rating_key"],
            local_authority_name=row["local_authority_name"],
            local_authority_code=row["local_authority_code"],
            business_type=row["business_type"],
            scheme_type=row["scheme_type"],
            new_rating_pending=row["new_rating_pending"],
        )

    def full_address(self) -> str:
        parts = [
            self.address_line1,
            self.address_line2,
            self.address_line3,
            self.address_line4,
            self.postcode,
        ]
        return ", ".join(p for p in parts if p)


@dataclass
class ScoredEstablishment:
    establishment: Establishment
    score: float
    breakdown: ScoreBreakdown


@dataclass
class MatchResult:
    confidence: Confidence
    best: ScoredEstablishment | None
    alternatives: list[ScoredEstablishment]
    debug_source: str


class MatchService:
    def __init__(self, db_path: str | None = None) -> None:
        self.db_path = str(db_path or DATABASE_PATH)

    def get_establishment(self, fhrs_id: int) -> Establishment | None:
        if not Path(self.db_path).exists():
            return None
        conn = self._connect()
        try:
            cur = conn.execute("SELECT * FROM establishments WHERE fhrs_id = ?", (fhrs_id,))
            row = cur.fetchone()
            return Establishment.from_row(row) if row else None
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def enrich_place(self, place: ParsedPlace) -> ParsedPlace:
        blob = " ".join(
            x
            for x in (
                place.final_url,
                place.name,
                place.address_hint,
                place.query_text,
            )
            if x
        )
        pc = extract_uk_postcode(blob)
        if pc:
            # store normalized in address flow by setting ParsedPlace - we mutate
            place.postcode = normalize_postcode(pc) or pc
        return place

    def _candidate_rows(self, conn: sqlite3.Connection, place: ParsedPlace) -> tuple[list[sqlite3.Row], str]:
        npk = norm_postcode_key(place.postcode) if place.postcode else None
        if npk:
            cur = conn.execute(
                """
                SELECT *,
                  CASE
                    WHEN latitude IS NOT NULL AND longitude IS NOT NULL AND ? IS NOT NULL AND ? IS NOT NULL
                    THEN ((latitude - ?)*(latitude-?) + (longitude-?)*(longitude-?))
                    ELSE NULL
                  END AS d2
                FROM establishments
                WHERE norm_postcode = ?
                ORDER BY CASE WHEN d2 IS NULL THEN 1 ELSE 0 END, d2
                LIMIT ?
                """,
                (
                    place.latitude,
                    place.longitude,
                    place.latitude,
                    place.latitude,
                    place.longitude,
                    place.longitude,
                    npk,
                    MATCH_MAX_CANDIDATES_PREFILTER,
                ),
            )
            rows = cur.fetchall()
            if rows:
                return rows, "postcode"

        lg, lng = lat_lon_grid(place.latitude, place.longitude)
        if lg is not None and lng is not None:
            cur = conn.execute(
                """
                SELECT *,
                  CASE
                    WHEN latitude IS NOT NULL AND longitude IS NOT NULL
                    THEN ((latitude - ?)*(latitude-?) + (longitude-?)*(longitude-?))
                    ELSE NULL
                  END AS d2
                FROM establishments
                WHERE lat_grid BETWEEN ? AND ? AND lon_grid BETWEEN ? AND ?
                ORDER BY CASE WHEN d2 IS NULL THEN 1 ELSE 0 END, d2
                LIMIT ?
                """,
                (
                    place.latitude,
                    place.latitude,
                    place.longitude,
                    place.longitude,
                    lg - 4,
                    lg + 4,
                    lng - 4,
                    lng + 4,
                    MATCH_MAX_CANDIDATES_PREFILTER,
                ),
            )
            rows = cur.fetchall()
            if rows:
                return rows, "geo_grid"

        terms = fts_match_terms(
            " ".join(
                x
                for x in (
                    place.name,
                    place.address_hint,
                    place.query_text,
                )
                if x
            )
        )
        q = build_fts_query(terms)
        if q:
            try:
                cur = conn.execute(
                    """
                    SELECT e.*, bm25(establishment_search) AS bm
                    FROM establishment_search s
                    JOIN establishments e ON e.fhrs_id = s.fhrs_id
                    WHERE establishment_search MATCH ?
                    ORDER BY bm
                    LIMIT ?
                    """,
                    (q, MATCH_MAX_CANDIDATES_PREFILTER),
                )
                rows = cur.fetchall()
                if rows:
                    return rows, "fts"
            except sqlite3.OperationalError as e:
                log.warning("FTS query failed (%s); falling back to token scan", e)

        # Last resort: very weak — first long token substring on business_name
        if terms:
            like = f"%{terms[0]}%"
            cur = conn.execute(
                """
                SELECT * FROM establishments
                WHERE lower(business_name) LIKE lower(?)
                LIMIT ?
                """,
                (like, min(120, MATCH_MAX_CANDIDATES_PREFILTER)),
            )
            rows = cur.fetchall()
            if rows:
                return rows, "like_name"

        return [], "none"

    def score_rows(
        self,
        rows: Sequence[sqlite3.Row],
        place: ParsedPlace,
        query_np: str | None,
    ) -> list[ScoredEstablishment]:
        q_name = (place.name or place.query_text or "").strip() or None
        q_addr = (place.address_hint or "").strip() or None

        scored: list[ScoredEstablishment] = []
        for row in rows:
            est = Establishment.from_row(row)
            cand_addr = est.full_address()
            pc_match = bool(
                query_np
                and est.norm_postcode
                and query_np.replace(" ", "") == est.norm_postcode.replace(" ", "")
            )
            dist = None
            if (
                place.latitude is not None
                and place.longitude is not None
                and est.latitude is not None
                and est.longitude is not None
            ):
                dist = haversine_m(
                    place.latitude,
                    place.longitude,
                    float(est.latitude),
                    float(est.longitude),
                )

            total, br = combined_score(
                q_name,
                q_addr,
                est.business_name,
                cand_addr,
                pc_match,
                dist,
            )
            scored.append(ScoredEstablishment(establishment=est, score=total, breakdown=br))

        scored.sort(key=lambda s: s.score, reverse=True)
        return scored

    def find_matches(self, place: ParsedPlace) -> MatchResult:
        self.enrich_place(place)
        query_np = norm_postcode_key(place.postcode) if place.postcode else None

        if not Path(self.db_path).exists():
            return MatchResult(
                confidence=Confidence.LOW,
                best=None,
                alternatives=[],
                debug_source="no_database",
            )

        conn = self._connect()
        try:
            rows, src = self._candidate_rows(conn, place)
        finally:
            conn.close()

        if not rows:
            return MatchResult(confidence=Confidence.LOW, best=None, alternatives=[], debug_source=src)

        scored = self.score_rows(rows, place, query_np)
        if not scored:
            return MatchResult(confidence=Confidence.LOW, best=None, alternatives=[], debug_source=src)

        best = scored[0]
        second = scored[1] if len(scored) > 1 else None
        gap = best.score - second.score if second else MATCH_HIGH_GAP

        conf = Confidence.LOW
        if best.score >= MATCH_HIGH_MIN_SCORE and gap >= MATCH_HIGH_GAP:
            conf = Confidence.HIGH
        elif best.score >= MATCH_MEDIUM_MIN_SCORE:
            conf = Confidence.MEDIUM

        # Up to two extra rows so the UI can offer three choices total (best + 2).
        alts = scored[1:3] if conf != Confidence.HIGH else []
        return MatchResult(confidence=conf, best=best, alternatives=alts, debug_source=src)
