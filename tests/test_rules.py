"""Tests for checks/rules.py -- per-rule behavior and grouping."""

import datetime as dt

from checks.parse import Quote
from checks.rules import audit

UTC = dt.timezone.utc
T = dt.datetime(2026, 11, 20, 15, 30, tzinfo=UTC)


def q(
    strike,
    bid,
    ask,
    row_number,
    spot=100.0,
    rate=0.05,
    option_type="call",
    underlying="SPY",
    expiry="2026-12-18",
    quote_time=T,
):
    return Quote(
        underlying, expiry, option_type, strike, bid, ask, quote_time, spot, rate, row_number
    )


def test_convexity_only_for_12_10_4():
    # Midpoints 12 / 10 / 4 at strikes 90 / 100 / 110 (the broken chain).
    quotes = [
        q(90, 11.75, 12.25, 2),
        q(100, 9.75, 10.25, 3),
        q(110, 3.75, 4.25, 4),
    ]
    flags = audit(quotes)
    assert len(flags) == 1
    f = flags[0]
    assert f.rule == "convexity"
    assert f.severity == "hard"
    assert f.row_number == 3
    assert f.evidence["strike"] == 100.0
    assert f.evidence["mid"] == 10.0
    assert f.evidence["chord"] == 8.0


def test_monotonicity_only_break():
    # Midpoints 10 / 12 / 14 increase with strike: only monotonicity fires.
    quotes = [
        q(90, 9.75, 10.25, 2),
        q(100, 11.75, 12.25, 3),
        q(110, 13.75, 14.25, 4),
    ]
    flags = audit(quotes)
    assert flags
    assert {f.rule for f in flags} == {"monotonicity"}
    assert {f.row_number for f in flags} == {3, 4}
    assert all(f.severity == "hard" for f in flags)


def test_crossed_bid_ask():
    quotes = [q(100, 15.75, 15.25, 2)]
    flags = audit(quotes)
    assert [f.rule for f in flags] == ["crossed_quote"]
    assert flags[0].severity == "warning"
    assert flags[0].evidence == {"bid": 15.75, "ask": 15.25}


def test_blank_mid_reports_info_and_never_crashes():
    quotes = [q(100, None, 15.75, 2)]
    flags = audit(quotes)
    assert {f.rule for f in flags} == {"missing_field"}
    assert all(f.severity == "info" for f in flags)
    assert flags[0].evidence["field"] == "bid"


def test_duplicate_strike_warns_and_skips_comparison():
    quotes = [
        q(90, 9.75, 10.25, 2),
        q(100, 9.25, 9.75, 3),
        q(100, 10.75, 11.25, 4),
        q(110, 3.75, 4.25, 5),
    ]
    flags = audit(quotes)
    assert [f.rule for f in flags] == ["duplicate_strike"]
    f = flags[0]
    assert f.severity == "warning"
    assert f.evidence["strike"] == 100.0
    assert f.evidence["row_numbers"] == [3, 4]


def test_intrinsic_lower_bound_violation():
    # Mid 4 < intrinsic max(100 - 95, 0) = 5.
    quotes = [q(95, 3.75, 4.25, 2)]
    flags = audit(quotes)
    assert [f.rule for f in flags] == ["intrinsic_lower_bound"]
    assert flags[0].severity == "hard"
    assert flags[0].evidence["intrinsic_value"] == 5.0


def test_upper_bound_violation():
    # Mid 101 > spot 100.
    quotes = [q(100, 100.75, 101.25, 2)]
    flags = audit(quotes)
    assert [f.rule for f in flags] == ["upper_bound"]
    assert flags[0].severity == "hard"


def test_adjacent_strike_drop_violation():
    # Mid drop 15 -> 4 = 11 > spacing 10.
    quotes = [
        q(90, 14.75, 15.25, 2),
        q(100, 3.75, 4.25, 3),
    ]
    flags = audit(quotes)
    assert [f.rule for f in flags] == ["adjacent_strike_drop"]
    assert flags[0].severity == "hard"
    assert flags[0].evidence["spacing"] == 10.0
    assert flags[0].evidence["prev_mid"] == 15.0
    assert flags[0].evidence["mid"] == 4.0


def test_stale_quote_warns():
    old = dt.datetime(2026, 11, 20, 14, 30, tzinfo=UTC)  # 60 min before reference
    quotes = [
        q(90, 9.75, 10.25, 2, quote_time=old),
        q(110, 3.75, 4.25, 3),
    ]
    flags = audit(quotes)
    assert any(f.rule == "stale_quote" and f.severity == "warning" for f in flags)
    assert all(f.severity != "hard" for f in flags)


def test_missing_strike_does_not_crash_cross_strike():
    quotes = [
        q(None, 9.75, 10.25, 2),
        q(110, 3.75, 4.25, 3),
    ]
    flags = audit(quotes)
    assert {f.rule for f in flags} == {"missing_field"}
    assert all(f.severity == "info" for f in flags)
    assert flags[0].evidence["field"] == "strike"
