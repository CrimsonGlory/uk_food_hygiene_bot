#!/usr/bin/env python3
"""Download FHRS open-data CSV and build a local SQLite database."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

# Allow `python scripts/update_fhrs_data.py` from repo root
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import httpx

from bot.config import DATA_DIR, DATABASE_PATH, FHRS_CSV_URL
from bot.data import SCHEMA_PATH
from bot.match.normalize import build_fts_body, lat_lon_grid, norm_postcode_key


def _float_or_none(val: str | None) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except ValueError:
        return None


def _apply_schema(conn: sqlite3.Connection, schema_path: Path) -> None:
    sql = schema_path.read_text(encoding="utf-8")
    conn.executescript(sql)


def _download(url: str, dest: Path, timeout: float) -> bytes:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=timeout) as client:
        r = client.get(url)
        r.raise_for_status()
        data = r.content
    dest.write_bytes(data)
    return data


def _meta_get(conn: sqlite3.Connection, key: str) -> str | None:
    cur = conn.execute("SELECT value FROM meta WHERE key = ?", (key,))
    row = cur.fetchone()
    return row[0] if row else None


def _meta_set(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


def ingest_csv_to_sqlite(
    csv_bytes: bytes,
    conn: sqlite3.Connection,
    batch_size: int = 5000,
) -> int:
    conn.execute("DELETE FROM establishment_search")
    conn.execute("DELETE FROM establishments")

    text = io.TextIOWrapper(io.BytesIO(csv_bytes), encoding="utf-8", newline="")
    reader = csv.DictReader(text)
    required = {"FHRSID", "BusinessName", "PostCode"}
    if reader.fieldnames is None or not required.issubset(set(reader.fieldnames)):
        raise RuntimeError(f"Unexpected CSV columns: {reader.fieldnames}")

    batch_est: list[tuple] = []
    batch_fts: list[tuple[int, str]] = []
    count = 0

    def flush() -> None:
        nonlocal batch_est, batch_fts
        if batch_est:
            conn.executemany(
                """
                INSERT INTO establishments (
                  fhrs_id, business_name, address_line1, address_line2, address_line3, address_line4,
                  postcode, norm_postcode, latitude, longitude, lat_grid, lon_grid,
                  rating_value, rating_date, rating_key, local_authority_name, local_authority_code,
                  business_type, scheme_type, new_rating_pending
                ) VALUES (
                  ?,?,?,?,?,?,
                  ?,?,?,?,?,?,
                  ?,?,?,?,?,?,
                  ?,?
                )
                """,
                batch_est,
            )
            batch_est = []
        if batch_fts:
            conn.executemany(
                "INSERT INTO establishment_search (fhrs_id, text_body) VALUES (?, ?)",
                batch_fts,
            )
            batch_fts = []

    for row in reader:
        try:
            fhrs_id = int(row["FHRSID"])
        except (TypeError, ValueError):
            continue

        name = (row.get("BusinessName") or "").strip() or "Unknown"
        a1 = (row.get("AddressLine1") or "").strip() or None
        a2 = (row.get("AddressLine2") or "").strip() or None
        a3 = (row.get("AddressLine3") or "").strip() or None
        a4 = (row.get("AddressLine4") or "").strip() or None
        pc = (row.get("PostCode") or "").strip() or None
        npk = norm_postcode_key(pc)
        lat = _float_or_none(row.get("Latitude"))
        lon = _float_or_none(row.get("Longitude"))
        lg, lng = lat_lon_grid(lat, lon)

        batch_est.append(
            (
                fhrs_id,
                name,
                a1,
                a2,
                a3,
                a4,
                pc,
                npk,
                lat,
                lon,
                lg,
                lng,
                (row.get("RatingValue") or "").strip() or None,
                (row.get("RatingDate") or "").strip() or None,
                (row.get("RatingKey") or "").strip() or None,
                (row.get("LocalAuthorityName") or "").strip() or None,
                (row.get("LocalAuthorityCode") or "").strip() or None,
                (row.get("BusinessType") or "").strip() or None,
                (row.get("SchemeType") or "").strip() or None,
                (row.get("NewRatingPending") or "").strip() or None,
            )
        )
        body = build_fts_body(name, a1, a2, a3, a4)
        batch_fts.append((fhrs_id, body))
        count += 1

        if len(batch_est) >= batch_size:
            flush()

    flush()
    conn.commit()
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description="Download FHRS CSV and rebuild SQLite cache.")
    parser.add_argument("--url", default=FHRS_CSV_URL, help="CSV download URL")
    parser.add_argument(
        "--db",
        type=Path,
        default=DATABASE_PATH,
        help="Output SQLite path",
    )
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=DATA_DIR / "raw",
        help="Directory for downloaded CSV",
    )
    parser.add_argument("--skip-download", action="store_true", help="Use existing raw CSV only")
    parser.add_argument("--force", action="store_true", help="Rebuild even if checksum unchanged")
    parser.add_argument("--timeout", type=float, default=600.0)
    args = parser.parse_args()

    schema_path = SCHEMA_PATH
    if not schema_path.exists():
        print("schema.sql not found:", schema_path, file=sys.stderr)
        return 2

    args.db.parent.mkdir(parents=True, exist_ok=True)
    raw_path = args.raw_dir / "FHRS_All_en-GB.csv"

    if args.skip_download:
        if not raw_path.exists():
            print("Missing raw CSV:", raw_path, file=sys.stderr)
            return 2
        data = raw_path.read_bytes()
    else:
        print("Downloading", args.url)
        data = _download(args.url, raw_path, timeout=args.timeout)

    digest = hashlib.sha256(data).hexdigest()

    had_existing_db = args.db.exists() and args.db.stat().st_size > 0
    conn = sqlite3.connect(args.db)
    try:
        if had_existing_db and not args.force:
            try:
                prev = _meta_get(conn, "csv_sha256")
                nrows = conn.execute("SELECT COUNT(1) FROM establishments").fetchone()[0]
            except sqlite3.Error:
                prev, nrows = None, 0
            if prev == digest and nrows > 0:
                print("Database is up to date (sha256 match). Use --force to rebuild.")
                return 0

        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        _apply_schema(conn, schema_path)

        print("Ingesting rows…")
        n = ingest_csv_to_sqlite(data, conn)
        now = datetime.now(timezone.utc).isoformat()
        _meta_set(conn, "csv_sha256", digest)
        _meta_set(conn, "ingested_at_utc", now)
        _meta_set(conn, "source_url", args.url)
        conn.commit()
        print(f"Done. {n} establishments loaded into {args.db}")
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
