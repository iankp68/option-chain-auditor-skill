"""Audit rules for one option chain.

Design decisions (per approved amendments):

- Every price rule uses the quote midpoint (bid + ask) / 2 exclusively; the
  upper bound is checked against the midpoint too. Bid/ask are only used raw in
  the crossed-quote health check.
- Cross-strike rules (monotonicity, adjacent-strike drop, convexity) run per
  group keyed by (underlying, expiry, option_type), sorted by strike first.
- Missing/UNKNOWN inputs never crash a rule and are never inferred: the
  comparison is skipped, and quote_health() emits an info flag naming the
  missing field.
- Duplicate strikes inside a group: a warning flag is emitted and the
  comparison involving that strike is skipped (no guessing which quote to use).
- The intrinsic lower bound is undiscounted, max(S - K, 0): the CSV specifies
  no day-count convention, so the discount tightening was dropped by decision
  (rate is still parsed and reported but not used in this rule).

Severity: price rules 1-5 are "hard", quote health is "warning", missing
fields are "info".
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Iterable

from checks.parse import Quote

# Tiny tolerance so decimal->float rounding cannot flip a verdict.
EPS = 1e-9
STALE_WINDOW = dt.timedelta(minutes=15)

HARD = "hard"
WARNING = "warning"
INFO = "info"

ALL_FIELDS = (
    "underlying",
    "expiry",
    "option_type",
    "strike",
    "bid",
    "ask",
    "quote_time",
    "underlying_price",
    "rate",
)

GroupKey = tuple[str | None, str | None, str | None]


@dataclass(frozen=True)
class Flag:
    """One finding: which rule fired, how severe, and the evidence used."""

    rule: str
    severity: str
    row_number: int | tuple[int, ...] | None
    evidence: dict[str, object]


# ---------------------------------------------------------------------------
# Per-quote price rules (rules 1-2)
# ---------------------------------------------------------------------------


def intrinsic_lower_bound(quote: Quote) -> list[Flag]:
    """Rule 1: mid must not be below the intrinsic value max(S - K, 0)."""
    mid = quote.midpoint
    strike = quote.strike
    spot = quote.underlying_price
    if mid is None or strike is None or spot is None:
        return []  # missing inputs: info-flagged by quote_health, comparison skipped
    intrinsic = max(spot - strike, 0.0)
    if mid < intrinsic - EPS:
        return [
            Flag(
                "intrinsic_lower_bound",
                HARD,
                quote.row_number,
                {
                    "mid": mid,
                    "strike": strike,
                    "underlying_price": spot,
                    "intrinsic_value": intrinsic,
                },
            )
        ]
    return []


def upper_bound(quote: Quote) -> list[Flag]:
    """Rule 2: mid must not exceed the underlying price."""
    mid = quote.midpoint
    spot = quote.underlying_price
    if mid is None or spot is None:
        return []  # missing inputs: info-flagged, skipped
    if mid > spot + EPS:
        return [
            Flag(
                "upper_bound",
                HARD,
                quote.row_number,
                {"mid": mid, "underlying_price": spot},
            )
        ]
    return []


# ---------------------------------------------------------------------------
# Quote health (rule 6)
# ---------------------------------------------------------------------------


def quote_health(quote: Quote, reference_time: dt.datetime | None) -> list[Flag]:
    """Rule 6: crossed book, stale timestamp, missing fields.

    Missing/unknown fields become info flags naming the field; a crossed book
    (bid >= ask) and a stale timestamp are warnings. Timestamps are only
    compared when they share the same awareness (naive vs aware), so no
    timezone is ever assumed.
    """
    flags: list[Flag] = []
    for field in ALL_FIELDS:
        if getattr(quote, field) is None:
            flags.append(Flag("missing_field", INFO, quote.row_number, {"field": field}))
    if quote.bid is not None and quote.ask is not None and quote.bid >= quote.ask:
        flags.append(
            Flag("crossed_quote", WARNING, quote.row_number, {"bid": quote.bid, "ask": quote.ask})
        )
    if (
        quote.quote_time is not None
        and reference_time is not None
        and (quote.quote_time.tzinfo is None) == (reference_time.tzinfo is None)
        and reference_time - quote.quote_time > STALE_WINDOW
    ):
        flags.append(
            Flag(
                "stale_quote",
                WARNING,
                quote.row_number,
                {
                    "quote_time": quote.quote_time.isoformat(),
                    "reference_time": reference_time.isoformat(),
                    "stale_window_minutes": int(STALE_WINDOW.total_seconds() // 60),
                },
            )
        )
    return flags


# ---------------------------------------------------------------------------
# Cross-strike rules (rules 3-5), grouped and sorted
# ---------------------------------------------------------------------------


def cross_strike_checks(quotes: Iterable[Quote]) -> list[Flag]:
    """Run rules 3-5 per (underlying, expiry, option_type), sorted by strike.

    Duplicate strikes within a group emit a warning and are excluded from the
    comparison ladder; rows with an unknown strike are excluded too (they are
    already info-flagged as missing).
    """
    flags: list[Flag] = []
    groups: dict[GroupKey, list[Quote]] = {}
    for q in quotes:
        groups.setdefault(q.key, []).append(q)

    for key, group in groups.items():
        by_strike: dict[float, list[Quote]] = {}
        for q in group:
            if q.strike is None:
                continue
            by_strike.setdefault(q.strike, []).append(q)

        for strike, rows in sorted(by_strike.items()):
            if len(rows) > 1:
                flags.append(
                    Flag(
                        "duplicate_strike",
                        WARNING,
                        tuple(r.row_number for r in rows),
                        {
                            "underlying": key[0],
                            "expiry": key[1],
                            "option_type": key[2],
                            "strike": strike,
                            "row_numbers": [r.row_number for r in rows],
                        },
                    )
                )

        ladder = sorted(
            (
                q
                for q in group
                if q.strike is not None and len(by_strike[q.strike]) == 1
            ),
            key=lambda q: q.strike,
        )
        if len(ladder) < 2:
            continue
        flags.extend(_monotonicity(ladder, key))
        flags.extend(_adjacent_strike_drop(ladder, key))
        if len(ladder) >= 3:
            flags.extend(_convexity(ladder, key))
    return flags


def _monotonicity(ladder: list[Quote], key: GroupKey) -> list[Flag]:
    """Rule 3: calls must not increase as strike rises."""
    flags: list[Flag] = []
    for prev, curr in zip(ladder, ladder[1:]):
        m_prev, m_curr = prev.midpoint, curr.midpoint
        if m_prev is None or m_curr is None:
            continue  # missing mid: info-flagged, pair skipped
        if m_curr > m_prev + EPS:
            flags.append(
                Flag(
                    "monotonicity",
                    HARD,
                    curr.row_number,
                    {
                        "underlying": key[0],
                        "expiry": key[1],
                        "option_type": key[2],
                        "strike": curr.strike,
                        "mid": m_curr,
                        "prev_strike": prev.strike,
                        "prev_mid": m_prev,
                    },
                )
            )
    return flags


def _adjacent_strike_drop(ladder: list[Quote], key: GroupKey) -> list[Flag]:
    """Rule 4: the drop between adjacent strikes must not exceed the spacing."""
    flags: list[Flag] = []
    for prev, curr in zip(ladder, ladder[1:]):
        m_prev, m_curr = prev.midpoint, curr.midpoint
        if m_prev is None or m_curr is None:
            continue
        spacing = curr.strike - prev.strike
        drop = m_prev - m_curr
        if drop > spacing + EPS:
            flags.append(
                Flag(
                    "adjacent_strike_drop",
                    HARD,
                    curr.row_number,
                    {
                        "underlying": key[0],
                        "expiry": key[1],
                        "option_type": key[2],
                        "strike": curr.strike,
                        "mid": m_curr,
                        "prev_strike": prev.strike,
                        "prev_mid": m_prev,
                        "spacing": spacing,
                    },
                )
            )
    return flags


def _convexity(ladder: list[Quote], key: GroupKey) -> list[Flag]:
    """Rule 5: midpoint must not lie above the chord across three strikes."""
    flags: list[Flag] = []
    for q1, q2, q3 in zip(ladder, ladder[1:], ladder[2:]):
        m1, m2, m3 = q1.midpoint, q2.midpoint, q3.midpoint
        if m1 is None or m2 is None or m3 is None:
            continue
        chord = (m1 + m3) / 2.0
        if m2 > chord + EPS:
            flags.append(
                Flag(
                    "convexity",
                    HARD,
                    q2.row_number,
                    {
                        "underlying": key[0],
                        "expiry": key[1],
                        "option_type": key[2],
                        "strike": q2.strike,
                        "mid": m2,
                        "left_strike": q1.strike,
                        "left_mid": m1,
                        "right_strike": q3.strike,
                        "right_mid": m3,
                        "chord": chord,
                    },
                )
            )
    return flags


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


def audit(quotes: Iterable[Quote]) -> list[Flag]:
    """Run every rule over a parsed chain and return all flags in a fixed order.

    Per row: intrinsic lower bound, upper bound, quote health. Then
    cross-strike checks grouped by (underlying, expiry, option_type). This
    function never triggers the constrained refit; the refit is a separate,
    approval-gated step.
    """
    rows = list(quotes)
    flags: list[Flag] = []
    reference_time = _reference_time(rows)
    for q in rows:
        flags.extend(intrinsic_lower_bound(q))
        flags.extend(upper_bound(q))
        flags.extend(quote_health(q, reference_time))
    flags.extend(cross_strike_checks(rows))
    return flags


def _reference_time(quotes: list[Quote]) -> dt.datetime | None:
    """Latest quote_time in the chain, per awareness group (never mixing naive/aware)."""
    aware = [
        q.quote_time
        for q in quotes
        if q.quote_time is not None and q.quote_time.tzinfo is not None
    ]
    naive = [
        q.quote_time
        for q in quotes
        if q.quote_time is not None and q.quote_time.tzinfo is None
    ]
    if aware:
        return max(aware)
    if naive:
        return max(naive)
    return None
