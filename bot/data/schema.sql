-- UK FHRS offline store + FTS for name/address fallback search

PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;

DROP TABLE IF EXISTS establishment_search;
DROP TABLE IF EXISTS establishments;
DROP TABLE IF EXISTS meta;

CREATE TABLE meta (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);

CREATE TABLE establishments (
  fhrs_id INTEGER PRIMARY KEY,
  business_name TEXT NOT NULL,
  address_line1 TEXT,
  address_line2 TEXT,
  address_line3 TEXT,
  address_line4 TEXT,
  postcode TEXT,
  norm_postcode TEXT,
  latitude REAL,
  longitude REAL,
  lat_grid INTEGER,
  lon_grid INTEGER,
  rating_value TEXT,
  rating_date TEXT,
  rating_key TEXT,
  local_authority_name TEXT,
  local_authority_code TEXT,
  business_type TEXT,
  scheme_type TEXT,
  new_rating_pending TEXT
);

CREATE INDEX idx_establishments_norm_postcode ON establishments (norm_postcode);
CREATE INDEX idx_establishments_lat_lon_grid ON establishments (lat_grid, lon_grid);

-- Prefix-friendly token search when postcode/geo are missing
CREATE VIRTUAL TABLE establishment_search USING fts5(
  fhrs_id UNINDEXED,
  text_body,
  tokenize = 'unicode61 remove_diacritics 1'
);
