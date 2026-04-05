import sqlite3
from pathlib import Path

import pytest

from bot.data import SCHEMA_PATH
from bot.maps.parse import ParsedPlace, parse_maps_url
from bot.match.service import Confidence, MatchService


def _init_db(path: Path) -> None:
    sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = sqlite3.connect(path)
    try:
        conn.executescript(sql)
        conn.execute(
            """
            INSERT INTO establishments (
              fhrs_id, business_name, address_line1, address_line2, address_line3, address_line4,
              postcode, norm_postcode, latitude, longitude, lat_grid, lon_grid,
              rating_value, rating_date, rating_key, local_authority_name, local_authority_code,
              business_type, scheme_type, new_rating_pending
            ) VALUES
            (9000001, 'Test Noodle Bar', '10 High Street', 'Cambridge', NULL, NULL,
             'CB2 1DP', 'CB21DP', 52.200, 0.126, 5220, 13, '5', '2024-01-01', 'k', 'Test LA', '999',
             'Restaurant/Cafe/Canteen', 'FHRS', 'False'),
            (9000002, 'Other Place', '11 Station Road', 'Cambridge', NULL, NULL,
             'CB2 1DP', 'CB21DP', 52.201, 0.127, 5220, 13, '4', '2023-12-01', 'k', 'Test LA', '999',
             'Restaurant/Cafe/Canteen', 'FHRS', 'False')
            """
        )
        conn.execute(
            "INSERT INTO establishment_search (fhrs_id, text_body) VALUES (9000001, ?), (9000002, ?)",
            (
                "test noodle bar 10 high street cambridge cb2 1dp",
                "other place 11 station road cambridge cb2 1dp",
            ),
        )
        conn.commit()
    finally:
        conn.close()


def test_match_high_confidence_name_and_postcode(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite3"
    _init_db(db)
    svc = MatchService(str(db))
    place = ParsedPlace(
        name="Test Noodle Bar",
        address_hint="High St, Cambridge",
        postcode="CB2 1DP",
        latitude=52.2005,
        longitude=0.1261,
        final_url="https://example.test",
    )
    res = svc.find_matches(place)
    assert res.best is not None
    assert res.best.establishment.fhrs_id == 9000001
    assert res.confidence == Confidence.HIGH


def test_match_abbreviated_street_still_finds(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite3"
    _init_db(db)
    svc = MatchService(str(db))
    place = ParsedPlace(
        name="Noodle Bar",
        address_hint="10 High St, Cambridge CB2 1DP",
        final_url="https://example.test",
    )
    res = svc.find_matches(place)
    assert res.best is not None
    assert res.best.establishment.fhrs_id == 9000001


@pytest.mark.parametrize(
    "url,expected_name",
    [
        (
            "https://www.google.com/maps/place/Test+Noodle+Bar/@52.2003982,0.1261394,17z",
            "Test Noodle Bar",
        ),
    ],
)
def test_parse_maps_place_name(url: str, expected_name: str) -> None:
    p = parse_maps_url(url)
    assert p.name == expected_name
    assert p.latitude is not None and p.longitude is not None
