"""Tests for checks/parse.py -- input contract and UNKNOWN handling."""

import datetime as dt
from pathlib import Path

import pytest

from checks.parse import ParseError, load_chain

ROOT = Path(__file__).resolve().parents[1]
DATA_CLEAN = ROOT / "data" / "clean_chain.csv"
DATA_BROKEN = ROOT / "data" / "broken_chain.csv"

UTC = dt.timezone.utc

HEADER = (
    "underlying,expiry,option_type,strike,bid,ask,quote_time,"
    "underlying_price,rate\n"
)


def _write_csv(tmp_path: Path, body: str) -> Path:
    p = tmp_path / "chain.csv"
    p.write_text(body, encoding="utf-8")
    return p


def test_clean_chain_loads_with_all_fields():
    quotes = load_chain(DATA_CLEAN)
    assert len(quotes) == 3
    q = quotes[0]
    assert q.underlying == "SPY"
    assert q.expiry == "2026-12-18"
    assert q.option_type == "call"
    assert q.strike == 90.0
    assert q.bid == 15.25
    assert q.ask == 15.75
    assert q.quote_time == dt.datetime(2026, 11, 20, 15, 30, tzinfo=UTC)
    assert q.underlying_price == 100.0
    assert q.rate == 0.05
    assert q.row_number == 2
    assert q.midpoint == 15.5


def test_broken_chain_midpoints_are_12_10_4():
    quotes = load_chain(DATA_BROKEN)
    assert [q.midpoint for q in quotes] == [12.0, 10.0, 4.0]
    assert [q.strike for q in quotes] == [90.0, 100.0, 110.0]


def test_row_numbers_increment_from_header():
    quotes = load_chain(DATA_CLEAN)
    assert [q.row_number for q in quotes] == [2, 3, 4]


def test_missing_column_raises(tmp_path):
    body = HEADER.replace(",rate", "")
    p = _write_csv(tmp_path, body)
    with pytest.raises(ParseError, match="rate"):
        load_chain(p)


def test_empty_file_raises(tmp_path):
    p = _write_csv(tmp_path, "")
    with pytest.raises(ParseError, match="empty"):
        load_chain(p)


def test_header_only_raises(tmp_path):
    p = _write_csv(tmp_path, HEADER)
    with pytest.raises(ParseError, match="no data rows"):
        load_chain(p)


def test_blank_numeric_is_unknown(tmp_path):
    body = HEADER + "SPY,2026-12-18,call,90,,15.75,2026-11-20T15:30:00Z,100.0,0.05\n"
    p = _write_csv(tmp_path, body)
    q = load_chain(p)[0]
    assert q.bid is None
    assert q.midpoint is None


def test_unparseable_numeric_is_unknown(tmp_path):
    body = HEADER + "SPY,2026-12-18,call,90,abc,15.75,2026-11-20T15:30:00Z,100.0,0.05\n"
    p = _write_csv(tmp_path, body)
    q = load_chain(p)[0]
    assert q.bid is None


def test_nonfinite_numeric_is_unknown(tmp_path):
    body = HEADER + "SPY,2026-12-18,call,90,nan,15.75,2026-11-20T15:30:00Z,100.0,0.05\n"
    p = _write_csv(tmp_path, body)
    q = load_chain(p)[0]
    assert q.bid is None


def test_unparseable_timestamp_is_unknown(tmp_path):
    body = HEADER + "SPY,2026-12-18,call,90,15.25,15.75,not-a-time,100.0,0.05\n"
    p = _write_csv(tmp_path, body)
    q = load_chain(p)[0]
    assert q.quote_time is None


def test_blank_grouping_key_is_unknown(tmp_path):
    body = HEADER + "SPY,2026-12-18,,90,15.25,15.75,2026-11-20T15:30:00Z,100.0,0.05\n"
    p = _write_csv(tmp_path, body)
    q = load_chain(p)[0]
    assert q.option_type is None
    assert None in q.key


def test_naive_timestamp_kept_naive_as_written(tmp_path):
    # No timezone in the file: kept naive, no zone is assumed.
    body = HEADER + "SPY,2026-12-18,call,90,15.25,15.75,2026-11-20T15:30:00,100.0,0.05\n"
    p = _write_csv(tmp_path, body)
    q = load_chain(p)[0]
    assert q.quote_time == dt.datetime(2026, 11, 20, 15, 30)
    assert q.quote_time.tzinfo is None


def test_loading_never_modifies_data_files():
    before_clean = DATA_CLEAN.read_bytes()
    before_broken = DATA_BROKEN.read_bytes()
    load_chain(DATA_CLEAN)
    load_chain(DATA_BROKEN)
    assert DATA_CLEAN.read_bytes() == before_clean
    assert DATA_BROKEN.read_bytes() == before_broken
