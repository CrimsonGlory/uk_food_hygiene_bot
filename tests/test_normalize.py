from bot.match.normalize import (
    build_fts_query,
    extract_uk_postcode,
    fts_match_terms,
    norm_postcode_key,
    normalize_postcode,
    normalize_query_text,
    tokenize,
)


def test_normalize_postcode_spacing() -> None:
    assert normalize_postcode("cb21dp") == "CB2 1DP"
    assert normalize_postcode("SW1A 1AA") == "SW1A 1AA"
    assert normalize_postcode("M11AA") == "M1 1AA"


def test_norm_postcode_key() -> None:
    assert norm_postcode_key("CB2 1DP") == "CB21DP"


def test_extract_uk_postcode_from_blob() -> None:
    assert extract_uk_postcode("Near 10 Downing St, London SW1A 2AA") == "SW1A 2AA"


def test_tokenize_expands_street_abbreviations() -> None:
    assert "street" in tokenize("10 High St")
    assert "road" in tokenize("1 Station Rd")


def test_normalize_query_text_strips_noise() -> None:
    s = normalize_query_text("The Café, Ltd!!!")
    assert "caf" in s or "cafe" in s  # unicode61 tokenization may vary; ensure stable-ish
    assert "ltd" not in s


def test_fts_query_builds_prefix_and() -> None:
    q = build_fts_query(["foo", "bar"])
    assert q is not None
    assert "AND" in q


def test_fts_match_terms_filters_short_tokens() -> None:
    assert fts_match_terms("a bb ccc dddd") == ["ccc", "dddd"]
