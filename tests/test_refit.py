"""Tests for checks/refit.py -- approval-gated constrained refit."""

import datetime as dt

from checks.parse import Quote
from checks.refit import fit_midpoints, refit_quotes

UTC = dt.timezone.utc
T = dt.datetime(2026, 11, 20, 15, 30, tzinfo=UTC)


def q(strike, bid, ask, row_number, spot=100.0, rate=0.05):
    return Quote(
        "SPY",
        "2026-12-18",
        "call",
        strike,
        bid,
        ask,
        T,
        spot,
        rate,
        row_number,
    )


def test_acceptance_refit_returns_12_6667_8_6667_4_6667():
    # Midpoints 12 / 10 / 4 at strikes 90 / 100 / 110.
    fitted = fit_midpoints([90.0, 100.0, 110.0], [12.0, 10.0, 4.0])
    expected = [12.6667, 8.6667, 4.6667]
    for got, want in zip(fitted, expected):
        assert abs(got - want) < 1e-3, (fitted, expected)
    # Fitted sequence must be non-increasing.
    assert fitted[0] >= fitted[1] >= fitted[2]
    # Second difference must be non-negative (convexity).
    second_diff = fitted[2] - 2 * fitted[1] + fitted[0]
    assert second_diff >= -1e-9


def test_clean_midpoints_are_unchanged():
    # 15.5 / 9.0 / 4.5 is already non-increasing and convex: fit == input.
    fitted = fit_midpoints([90.0, 100.0, 110.0], [15.5, 9.0, 4.5])
    for got, want in zip(fitted, [15.5, 9.0, 4.5]):
        assert abs(got - want) < 1e-9


def test_monotonicity_violation_is_corrected():
    # 10 / 12 / 14 rises with strike: fit must be non-increasing.
    fitted = fit_midpoints([90.0, 100.0, 110.0], [10.0, 12.0, 14.0])
    assert fitted[0] >= fitted[1] >= fitted[2]


def test_one_or_two_points_are_unchanged():
    assert fit_midpoints([90.0], [7.5]) == [7.5]
    assert fit_midpoints([90.0, 100.0], [7.5, 6.0]) == [7.5, 6.0]


def test_refit_quotes_groups_broken_chain():
    quotes = [
        q(90, 11.75, 12.25, 2),
        q(100, 9.75, 10.25, 3),
        q(110, 3.75, 4.25, 4),
    ]
    groups = refit_quotes(quotes)
    assert len(groups) == 1
    g = groups[0]
    assert g.key == ("SPY", "2026-12-18", "call")
    assert g.strikes == [90.0, 100.0, 110.0]
    assert g.original_midpoints == [12.0, 10.0, 4.0]
    for got, want in zip(g.fitted_midpoints, [12.6667, 8.6667, 4.6667]):
        assert abs(got - want) < 1e-3
