"""Parse a single-expiry option-chain CSV into Quote records.

Pure standard library. Data files are opened read-only and are never modified.
Any missing or unparseable field becomes UNKNOWN (None). Unknowns are reported
as unknown and are never inferred, per the audit's data contract.
"""

from __future__ import annotations

import csv
import datetime as dt
import math
from dataclasses import dataclass
from pathlib import Path

EXPECTED_COLUMNS = [
    "underlying",
    "expiry",
    "option_type",
    "strike",
    "bid",
    "ask",
    "quote_time",
    "underlying_price",
    "rate",
]

NUMERIC_FIELDS = ("strike", "bid", "ask", "underlying_price", "rate")
TIMESTAMP_FIELD = "quote_time"

# Sentinel for "field missing or unparseable". Never replaced by an inference.
UNKNOWN = None


class ParseError(Exception):
    """Structural CSV problem: missing columns, empty file, or no data rows."""


@dataclass
class Quote:
    """One option quote row.

    Numeric fields and quote_time are UNKNOWN (None) when missing or unparseable.
    row_number is the 1-based CSV line, for traceability in reports.

    Timestamps are parsed with datetime.fromisoformat; "Z" is expanded to
    "+00:00". A timestamp without an explicit timezone is kept naive exactly as
    written -- no zone is ever assumed -- and within-file staleness comparisons
    only compare timestamps of the same awareness (see rules.py).
    """

    underlying: str | None
    expiry: str | None
    option_type: str | None
    strike: float | None
    bid: float | None
    ask: float | None
    quote_time: dt.datetime | None
    underlying_price: float | None
    rate: float | None
    row_number: int

    @property
    def key(self) -> tuple[str | None, str | None, str | None]:
        """Grouping key for all cross-strike rules: (underlying, expiry, option_type)."""
        return (self.underlying, self.expiry, self.option_type)

    @property
    def midpoint(self) -> float | None:
        """(bid + ask) / 2, or UNKNOWN if either side is unknown."""
        if self.bid is None or self.ask is None:
            return UNKNOWN
        return (self.bid + self.ask) / 2.0


def load_chain(path: str | Path) -> list[Quote]:
    """Load a chain CSV into a list of Quote records.

    Raises ParseError for structural problems (missing column, empty file,
    header-only file). Individual unparseable cells become UNKNOWN, never
    raising and never being inferred.
    """
    p = Path(path)
    with p.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ParseError(f"{p}: file is empty or has no header row")
        missing = [c for c in EXPECTED_COLUMNS if c not in reader.fieldnames]
        if missing:
            raise ParseError(f"{p}: missing column(s): {', '.join(missing)}")
        quotes = [
            _parse_row(raw, row_number)
            for row_number, raw in enumerate(reader, start=2)
        ]
    if not quotes:
        raise ParseError(f"{p}: header only, no data rows")
    return quotes


def _parse_row(raw: dict[str, str], row_number: int) -> Quote:
    return Quote(
        underlying=_optional_str(raw.get("underlying")),
        expiry=_optional_str(raw.get("expiry")),
        option_type=_optional_str(raw.get("option_type")),
        strike=_parse_number(raw.get("strike")),
        bid=_parse_number(raw.get("bid")),
        ask=_parse_number(raw.get("ask")),
        quote_time=_parse_timestamp(raw.get(TIMESTAMP_FIELD)),
        underlying_price=_parse_number(raw.get("underlying_price")),
        rate=_parse_number(raw.get("rate")),
        row_number=row_number,
    )


def _optional_str(text: str | None) -> str | None:
    """Trim a string field; blank or missing becomes UNKNOWN."""
    if text is None:
        return UNKNOWN
    stripped = text.strip()
    return stripped if stripped else UNKNOWN


def _parse_number(text: str | None) -> float | None:
    """Parse a numeric field; blank, unparseable, or non-finite -> UNKNOWN."""
    if text is None:
        return UNKNOWN
    stripped = text.strip()
    if not stripped:
        return UNKNOWN
    try:
        value = float(stripped)
    except ValueError:
        return UNKNOWN
    if not math.isfinite(value):
        return UNKNOWN  # nan / inf are not usable quote values
    return value


def _parse_timestamp(text: str | None) -> dt.datetime | None:
    """Parse an ISO 8601 timestamp; blank or unparseable -> UNKNOWN."""
    if text is None:
        return UNKNOWN
    stripped = text.strip()
    if not stripped:
        return UNKNOWN
    try:
        return dt.datetime.fromisoformat(stripped.replace("Z", "+00:00"))
    except ValueError:
        return UNKNOWN
