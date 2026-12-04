"""Approval-gated constrained refit for one option chain.

This module is ONLY run after explicit human approval. The auditor never
imports or calls it.

Fits quote midpoints as a function of strike by least squares, subject to the
same no-arbitrage shape constraints the audit checks:

  - non-increasing: fitted call prices must not rise as strike rises
  - convexity: secant slopes must be non-decreasing (second differences >= 0)

The projection onto the intersection of those two convex cones is solved with
a deterministic active-set quadratic program (standard library only, no
external solvers). Output is fitted midpoints for review and never a tradable
quote; data files are never written.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from checks.parse import Quote

TOL = 1e-10
MAX_ITER = 200

GroupKey = tuple[str | None, str | None, str | None]


# ---------------------------------------------------------------------------
# Small dense linear solver (Gaussian elimination with partial pivoting)
# ---------------------------------------------------------------------------


def _solve_linear(matrix: list[list[float]], rhs: list[float]) -> list[float]:
    """Solve A x = b for a small symmetric positive-definite system."""
    n = len(rhs)
    aug = [row[:] + [rhs[i]] for i, row in enumerate(matrix)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(aug[r][col]))
        if abs(aug[pivot][col]) < 1e-12:
            raise ValueError("singular system in refit solver")
        aug[col], aug[pivot] = aug[pivot], aug[col]
        piv = aug[col][col]
        aug[col] = [x / piv for x in aug[col]]
        for r in range(n):
            if r != col:
                factor = aug[r][col]
                aug[r] = [x - factor * y for x, y in zip(aug[r], aug[col])]
    return [aug[i][n] for i in range(n)]


# ---------------------------------------------------------------------------
# Constraint rows
# ---------------------------------------------------------------------------


def _constraint_rows(strikes: list[float]) -> list[list[float]]:
    """Inequality rows g with g . m <= 0 encoding the shape constraints.

    - Monotonicity:      m[i+1] - m[i] <= 0            (i = 0 .. n-2)
    - Convexity: slope(K[i+2]) - slope(K[i+1]) >= 0 is rewritten as
      -m[i]/h1 + m[i+1]*(1/h1 + 1/h2) - m[i+2]/h2 <= 0 (i = 0 .. n-3)
    """
    n = len(strikes)
    rows: list[list[float]] = []
    for i in range(n - 1):
        row = [0.0] * n
        row[i] = -1.0
        row[i + 1] = 1.0
        rows.append(row)
    for i in range(n - 2):
        h1 = strikes[i + 1] - strikes[i]
        h2 = strikes[i + 2] - strikes[i + 1]
        row = [0.0] * n
        row[i] = -1.0 / h1
        row[i + 1] = 1.0 / h1 + 1.0 / h2
        row[i + 2] = -1.0 / h2
        rows.append(row)
    return rows


# ---------------------------------------------------------------------------
# Active-set QP: min 1/2 ||m - y||^2  s.t.  G m <= 0
# ---------------------------------------------------------------------------


def _active_set_qp(y: list[float], rows: list[list[float]]) -> list[float]:
    """Project y onto the polyhedral cone { m : rows[j] . m <= 0 }.

    Deterministic active-set method: at each step solve the equality-constrained
    least-squares problem for the active constraints, then add the most violated
    inactive constraint or drop the active constraint with the most negative
    multiplier, until the KKT conditions hold.
    """
    n = len(y)
    active: list[int] = []
    m: list[float] = list(y)
    lam: list[float] = []

    for _ in range(MAX_ITER):
        if active:
            a_rows = [rows[j] for j in active]
            gram = [
                [sum(a[k] * b[k] for k in range(n)) for b in a_rows]
                for a in a_rows
            ]
            rhs = [sum(a[k] * y[k] for k in range(n)) for a in a_rows]
            lam = _solve_linear(gram, rhs)
            m = [
                y[k] - sum(lam[idx] * rows[active[idx]][k] for idx in range(len(active)))
                for k in range(n)
            ]
        else:
            m = list(y)

        # Add the most violated inactive constraint, if any.
        worst_v, worst_j = TOL, -1
        for j in range(len(rows)):
            if j in active:
                continue
            v = sum(rows[j][k] * m[k] for k in range(n))
            if v > worst_v:
                worst_v, worst_j = v, j
        if worst_j >= 0:
            active.append(worst_j)
            continue

        # Drop the active constraint with the most negative multiplier, if any.
        if active:
            idx = min(range(len(lam)), key=lambda i: lam[i])
            if lam[idx] < -TOL:
                active.pop(idx)
                continue

        break  # KKT satisfied
    return m


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def fit_midpoints(strikes: list[float], midpoints: list[float]) -> list[float]:
    """Constrained least-squares fit of midpoints by strike.

    Returns fitted midpoints, one per strike, preserving order. Requires
    strictly increasing strikes and at least one midpoint per strike; inputs
    are never inferred from missing data (callers must pre-filter unknowns).
    """
    n = len(midpoints)
    if n <= 1:
        return [float(m) for m in midpoints]
    for a, b in zip(strikes, strikes[1:]):
        if not b > a:
            raise ValueError("fit_midpoints requires strictly increasing strikes")
    return _active_set_qp([float(m) for m in midpoints], _constraint_rows(strikes))


@dataclass
class FittedGroup:
    """Refit result for one (underlying, expiry, option_type) group."""

    key: GroupKey
    strikes: list[float]
    original_midpoints: list[float]
    fitted_midpoints: list[float]


def refit_quotes(quotes: Iterable[Quote]) -> list[FittedGroup]:
    """Group quotes by (underlying, expiry, option_type), sort by strike, fit.

    Groups with fewer than three comparable strikes, or with any unknown
    strike/midpoint, are returned with the original midpoints (unknowns are
    never inferred); the audit already flags those rows separately.
    """
    groups: dict[GroupKey, list[Quote]] = {}
    for q in quotes:
        groups.setdefault(q.key, []).append(q)

    result: list[FittedGroup] = []
    for key in sorted(groups):
        group = groups[key]
        by_strike: dict[float, list[Quote]] = {}
        for q in group:
            if q.strike is None:
                continue
            by_strike.setdefault(q.strike, []).append(q)
        ladder = sorted(
            (q for q in group if q.strike is not None and len(by_strike[q.strike]) == 1),
            key=lambda q: q.strike,
        )
        strikes = [q.strike for q in ladder]
        mids = [q.midpoint for q in ladder]
        if len(strikes) < 3 or any(m is None for m in mids):
            result.append(FittedGroup(key, strikes, mids, list(mids)))
            continue
        result.append(FittedGroup(key, strikes, mids, fit_midpoints(strikes, mids)))
    return result
