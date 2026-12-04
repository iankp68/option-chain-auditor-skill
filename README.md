# option-chain-auditor-skill

A reusable JiuwenSwarm skill that audits a single-expiry option chain CSV for
no-arbitrage inconsistencies. Pure-Python and deterministic: intrinsic lower
bound, upper bound, strike monotonicity, adjacent-strike drop, midpoint
convexity, and quote health (crossed bid/ask, stale timestamps, missing
fields). It produces a flag table plus a plain-language summary.

## What is included

```
option-chain-auditor-skill/
├── SKILL.md                 # skill instructions (scope, inputs, outputs, procedure, checks, failure handling)
├── README.md                # this file
├── checks/                  # pure-Python stdlib-only implementation
│   ├── __init__.py
│   ├── parse.py             # CSV loading, UNKNOWN handling (missing = never inferred)
│   ├── rules.py             # the six deterministic checks + audit() orchestrator
│   ├── auditor.py           # CLI: python -m checks.auditor <chain.csv>
│   └── refit.py             # approval-gated constrained refit (active-set QP)
├── tests/                   # 29 pytest tests (acceptance: clean chain = zero flags;
│   └── ...                  #  12/10/4 chain = convexity flag; refit = 12.6667/8.6667/4.6667)
└── data/
    ├── clean_chain.csv      # synthetic example input (3 rows) — must yield zero flags
    └── broken_chain.csv     # synthetic example input — yields one convexity flag
```

All data files are synthetic (fictional SPY quotes for 2026-12-18). There are
no API keys, no tokens, and no secrets anywhere in this package.

## Install

Requirements: Python 3.10+ (developed on 3.12). No third-party runtime
dependencies; `pytest` is only needed to run the tests.

```bash
# from inside this folder
python -m venv .venv
.venv\Scripts\python -m pip install pytest      # Windows
# or on POSIX: .venv/bin/python -m pip install pytest
```

## Run

Audit a chain and write `reports/flags.json` + `reports/flags.md`:

```bash
.venv\Scripts\python -m checks.auditor data\clean_chain.csv
.venv\Scripts\python -m checks.auditor data\broken_chain.csv
```

Run the full test suite:

```bash
.venv\Scripts\python -m pytest tests/ -v
```

Or load it as a skill into JiuwenSwarm / an agent and let the agent follow
`SKILL.md`: the agent interprets the flags in plain language while Python does
all arithmetic.

## Boundaries (read this before use)

- **The refit is approval-gated and is not part of the automatic path.**
  `checks/auditor.py` never imports or calls `checks/refit.py`; the constrained
  refit runs only after a human explicitly approves it, and its output is
  fitted midpoints for review — never a tradable quote.
- No live data, no trading, no brokerage, no paid services, no network calls.
- Files under `data/` are never modified.
- Missing or unparseable fields are reported as UNKNOWN, never inferred.
- A flagged midquote is not proof of a profitable trade once spreads and costs
  are counted.

## Repository

Built for the [openJiuwen / JiuwenSwarm](https://github.com/openJiuwen-ai/jiuwenswarm)
project. See that repository for the agent platform and the skills standard.
