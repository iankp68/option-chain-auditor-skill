"""Acceptance: data/clean_chain.csv must produce exactly zero flags."""

from pathlib import Path

from checks.parse import load_chain
from checks.rules import audit

ROOT = Path(__file__).resolve().parents[1]
DATA_CLEAN = ROOT / "data" / "clean_chain.csv"


def test_clean_chain_has_zero_flags():
    quotes = load_chain(DATA_CLEAN)
    flags = audit(quotes)
    assert flags == []
