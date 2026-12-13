# option-chain-auditor (skill)

Offline, deterministic audit of a single-expiry option chain for no-arbitrage
inconsistencies: intrinsic lower bound, upper bound, strike monotonicity,
adjacent-strike drop, midpoint convexity, and quote health.

## Requirements
Python 3.12, standard library only. pytest for the bundled tests.

## How to run
From this folder:
    python -m checks.auditor data/clean_chain.csv

## Expected checks
- data/clean_chain.csv returns zero flags.
- data/broken_chain.csv returns one hard convexity flag at row 3.
- The suite passes: python -m pytest tests/ -q    # 29 passed

## Limitations
Single expiry; rules validated for calls only; exercise style is not part of the
input contract; the refit is approval-gated and is never part of the automatic
path (checks/auditor.py never imports checks/refit.py); missing values are
reported as UNKNOWN and never inferred.

## Attribution and license
MIT license, see LICENSE. Rule set follows the IEDA 4000H course lecture materials.
Substantial AI assistance was used in building this package.

## Built on
openJiuwen / JiuwenSwarm: https://github.com/openJiuwen-ai/jiuwenswarm
