---
name: option-chain-auditor
description: Offline, deterministic audit of a single-expiry option chain CSV for no-arbitrage inconsistencies (intrinsic lower bound, upper bound, strike monotonicity, adjacent-strike drop, midpoint convexity, quote health), producing a flag table and a plain-language summary, with an approval-gated constrained refit. Triggers: option chain, no-arbitrage check, audit option chain, flag inconsistencies, convexity violation, chain consistency.
---

# Option-Chain Consistency Auditor

## Scope
Audit one single-expiry option chain from a CSV. Pure-Python, deterministic checks only: no live market data, no trading, no brokerage, no paid services, no API keys, no network. All arithmetic is done in Python; interpretation is done by the agent; any repair (refit) requires explicit human approval. Files under `data/` are never modified; missing fields are reported as UNKNOWN and never inferred.

## Inputs
- A CSV with columns (exact order irrelevant, names required):
  `underlying, expiry, option_type, strike, bid, ask, quote_time, underlying_price, rate`
- Example (synthetic): `data/clean_chain.csv`
  - clean chain: SPY calls at strikes 90 / 100 / 110, must return **zero flags**
  - broken chain: `data/broken_chain.csv` (synthetic), midpoints 12 / 10 / 4 at strikes 90 / 100 / 110, must flag convexity
- Any missing, blank, unparseable, or non-finite value is UNKNOWN (`None`). Timestamps are parsed as ISO 8601; a timestamp without an explicit timezone stays naive as written — no timezone is ever assumed.

## Outputs
- `reports/flags.json` and `reports/flags.md`: flag table (rule, severity, row, evidence), counts by severity and by rule, rows needing a human decision.
- Stdout summary: records checked, count by severity, count by rule, human-decision rows.
- Optional (approval-gated only): fitted midpoints per strike group from `checks/refit.py`, marked as fitted midpoints for review — never a tradable quote.

## Procedure
1. Load the chain: `from checks.parse import load_chain; quotes = load_chain("data/clean_chain.csv")`.
2. Run every rule: `from checks.rules import audit; flags = audit(quotes)`.
3. Or run the CLI, which sorts (row_number, then rule), writes the reports, and prints the summary:
   `python -m checks.auditor data/clean_chain.csv`
4. Interpret the flags in plain language. Do not claim a flagged midquote is proof of a profitable trade once spreads and costs are counted.
5. Refit ONLY after the user explicitly approves: `from checks.refit import fit_midpoints` (or `refit_quotes`). Output is fitted midpoints for review, never a tradable quote. `checks/auditor.py` never calls the refit module.

## Checks
Cross-strike rules run per group `(underlying, expiry, option_type)`, sorted by strike; every price rule uses the midpoint `(bid + ask) / 2`.

| # | Rule | Severity |
|---|------|----------|
| 1 | Intrinsic lower bound: mid >= max(S - K, 0) | hard |
| 2 | Upper bound: mid <= S | hard |
| 3 | Monotonicity: calls must not increase as strike rises | hard |
| 4 | Adjacent-strike drop must not exceed strike spacing | hard |
| 5 | Midpoint convexity across three consecutive strikes: mid <= (left + right) / 2 | hard |
| 6 | Quote health: crossed bid/ask (bid >= ask), stale timestamp (> 15 min behind the chain's latest, same awareness only) | warning |
| - | Missing / UNKNOWN fields | info (names the field) |

Behavior guarantees:
- Missing inputs never crash a rule; the comparison is skipped and an info flag names the missing field.
- Duplicate strikes within a group emit a `duplicate_strike` warning and are excluded from comparisons (no guessing which quote to use).
- A clean chain returns exactly zero flags.

## Failure handling
- Structural CSV problems (missing column, empty file, header-only) raise `checks.parse.ParseError` with a clear message; the auditor prints it and still exits 0.
- Unparseable cells never raise: they become UNKNOWN and are reported as unknown.
- The auditor always exits 0; problems are printed, not signaled through the exit code.
- Never modify files under `data/`; never infer a missing value; the refit is approval-gated and never part of the automatic path.

## Verification
```
python -m pytest tests/ -v
```
Expect 29 passing tests, including:
- `data/clean_chain.csv` → zero flags;
- midpoints 12 / 10 / 4 at strikes 90 / 100 / 110 → flagged for convexity only, and `fit_midpoints([90.0, 100.0, 110.0], [12.0, 10.0, 4.0])` returns 12.6667 / 8.6667 / 4.6667 within 1e-3.
