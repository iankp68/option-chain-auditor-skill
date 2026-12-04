"""CLI entry point: audit one chain CSV and write the report.

Usage:
    python -m checks.auditor data/broken_chain.csv
    python -m checks.auditor data/clean_chain.csv

Behavior:
- Writes reports/flags.json and reports/flags.md.
- Prints to stdout: records checked, count by severity, count by rule, and the
  rows needing a human decision (any row with a hard or warning flag).
- Flag order is deterministic: sorted by row_number, then rule name.
- Never imports or calls checks/refit.py (that module is approval-gated and
  lives at step 4). data/ is only read, never modified.
- Exit code is always 0: problems are printed, not signalled to the shell.
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from checks.parse import ParseError, load_chain
from checks.rules import audit

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPORTS_DIR = PROJECT_ROOT / "reports"

HUMAN_SEVERITIES = ("hard", "warning")

SENTENCE_1 = "A flagged midquote is not proof of a profitable trade once spreads and costs are counted."
SENTENCE_2 = "Refit output, when produced, is fitted midpoints for review and never a tradable quote."


# ---------------------------------------------------------------------------
# Ordering
# ---------------------------------------------------------------------------


def _rn_sort_key(rn):
    """Sortable key for a row_number that may be None, int, or tuple."""
    if rn is None:
        return (1, 0, 0)
    if isinstance(rn, tuple):
        return (0, min(rn), max(rn))
    return (0, rn, rn)


def _flag_sort_key(flag):
    return _rn_sort_key(flag.row_number) + (flag.rule,)


# ---------------------------------------------------------------------------
# Reporting helpers
# ---------------------------------------------------------------------------


def _flag_to_dict(flag):
    rn = flag.row_number
    return {
        "rule": flag.rule,
        "severity": flag.severity,
        "row_number": list(rn) if isinstance(rn, tuple) else rn,
        "evidence": flag.evidence,
    }


def _human_decision_rows(flags):
    """Rows carrying at least one hard or warning flag, with their rule names."""
    by_rn: dict[object, set[str]] = {}
    for f in flags:
        if f.severity in HUMAN_SEVERITIES:
            rn = tuple(f.row_number) if isinstance(f.row_number, tuple) else f.row_number
            by_rn.setdefault(rn, set()).add(f.rule)
    return [
        {
            "row_number": list(rn) if isinstance(rn, tuple) else rn,
            "rules": sorted(rules),
        }
        for rn, rules in sorted(by_rn.items(), key=lambda kv: _rn_sort_key(kv[0]))
    ]


def _row_label(rn) -> str:
    if isinstance(rn, list):
        return "rows " + ", ".join(str(x) for x in rn)
    return "row " + str(rn)


def _counts_text(counts: Counter) -> str:
    if not counts:
        return "(none)"
    return ", ".join(f"{k}={v}" for k, v in sorted(counts.items()))


def _markdown(report, path) -> str:
    lines = [
        "# Option-Chain Consistency Audit",
        "",
        f"- Chain: `{path}`",
        f"- Records checked: {report['records_checked']}",
        "",
        "## Summary",
        "",
        f"Count by severity: {_counts_text(Counter(report['counts']['by_severity']))}",
        "",
        f"Count by rule: {_counts_text(Counter(report['counts']['by_rule']))}",
        "",
        "## Flag table",
        "",
        "| row | rule | severity | evidence |",
        "|---|---|---|---|",
    ]
    if not report["flags"]:
        lines.append("| - | - | - | No flags. |")
    for f in report["flags"]:
        rn = f["row_number"]
        evidence = "; ".join(f"{k}={v}" for k, v in f["evidence"].items())
        lines.append(f"| {_row_label(rn)} | {f['rule']} | {f['severity']} | {evidence} |")
    lines += [
        "",
        "## Rows needing a human decision",
        "",
    ]
    if not report["human_decision_rows"]:
        lines.append("(none)")
    for row in report["human_decision_rows"]:
        lines.append(f"- {_row_label(row['row_number'])}: " + ", ".join(row["rules"]))
    lines += [
        "",
        f"> {SENTENCE_1}",
        "",
        f"> {SENTENCE_2}",
        "",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: python -m checks.auditor <chain.csv>", file=sys.stderr)
        return 0
    path = argv[0]

    try:
        quotes = load_chain(path)
        flags = audit(quotes)
    except ParseError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 0

    flags.sort(key=_flag_sort_key)
    by_severity = Counter(f.severity for f in flags)
    by_rule = Counter(f.rule for f in flags)
    human_rows = _human_decision_rows(flags)

    report = {
        "chain": path,
        "records_checked": len(quotes),
        "flags": [_flag_to_dict(f) for f in flags],
        "counts": {
            "by_severity": dict(sorted(by_severity.items())),
            "by_rule": dict(sorted(by_rule.items())),
        },
        "human_decision_rows": human_rows,
    }

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / "flags.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (REPORTS_DIR / "flags.md").write_text(
        _markdown(report, path), encoding="utf-8"
    )

    print(f"Chain: {path}")
    print(f"Records checked: {len(quotes)}")
    print(f"Count by severity: {_counts_text(by_severity)}")
    print(f"Count by rule: {_counts_text(by_rule)}")
    print("Rows needing a human decision:")
    if not human_rows:
        print("  (none)")
    for row in human_rows:
        print(f"  - {_row_label(row['row_number'])}: " + ", ".join(row["rules"]))
    print(f"Report written: {REPORTS_DIR / 'flags.json'}, {REPORTS_DIR / 'flags.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
