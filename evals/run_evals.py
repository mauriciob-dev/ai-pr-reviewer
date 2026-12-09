"""Offline evaluation of the reviewer against PRs with known (seeded) bugs.

Each case in evals/cases/<name>/ has:
  repo/          the repository AFTER the change (tools read from here)
  pr.diff        the unified diff of the PR
  expected.json  {"findings": [{"path", "lines": [start, end], "category"}]}

A finding matches an expected issue if it is on the same file and its line is
within the expected range (+-2 lines). Category is reported but not required
(a SQL injection labelled "bug" instead of "security" still counts as caught).

    python evals/run_evals.py [--case rb_idor] [--min-recall 0.6] [--min-precision 0.6]
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from reviewer.config import Settings
from reviewer.deps import Deps
from reviewer.graph import run_review
from reviewer.llm import default_llm
from reviewer.models import Finding
from reviewer.sources import LocalSource

CASES_DIR = Path(__file__).parent / "cases"
TOLERANCE = 2


def matches(f: Finding, exp: dict) -> bool:
    start, end = exp["lines"]
    return f.path == exp["path"] and start - TOLERANCE <= f.line <= end + TOLERANCE


def run_case(case_dir: Path, settings: Settings) -> dict:
    expected = json.loads((case_dir / "expected.json").read_text())["findings"]
    source = LocalSource(
        diff_path=case_dir / "pr.diff",
        repo_root=case_dir / "repo",
        title=case_dir.name.replace("_", " "),
    )
    deps = Deps(source=source, llm=default_llm(settings.model), settings=settings)
    t0 = time.time()
    state = run_review(deps)
    found = state.get("final_findings", []) + state.get("general_findings", [])

    true_pos = [f for f in found if any(matches(f, e) for e in expected)]
    caught = [e for e in expected if any(matches(f, e) for f in found)]
    return {
        "case": case_dir.name,
        "expected": len(expected),
        "caught": len(caught),
        "findings": len(found),
        "true_positives": len(true_pos),
        "false_positives": [f"{f.path}:{f.line} {f.title}" for f in found if f not in true_pos],
        "tokens": deps.total_tokens(),
        "seconds": round(time.time() - t0, 1),
        "errors": state.get("errors", []),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", help="Run a single case by name")
    parser.add_argument("--min-recall", type=float, default=0.0)
    parser.add_argument("--min-precision", type=float, default=0.0)
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING)

    settings = Settings()
    cases = sorted(p for p in CASES_DIR.iterdir() if p.is_dir())
    if args.case:
        cases = [c for c in cases if c.name == args.case]

    results = [run_case(c, settings) for c in cases]

    print(f"\n{'case':<22}{'caught':>8}{'findings':>10}{'FP':>5}{'tokens':>9}{'secs':>7}")
    for r in results:
        print(
            f"{r['case']:<22}{r['caught']:>4}/{r['expected']:<3}{r['findings']:>10}"
            f"{len(r['false_positives']):>5}{r['tokens']:>9,}{r['seconds']:>7}"
        )
        for fp in r["false_positives"]:
            print(f"    FP: {fp}")
        for err in r["errors"]:
            print(f"    ERROR: {err}")

    expected = sum(r["expected"] for r in results)
    findings = sum(r["findings"] for r in results)
    recall = sum(r["caught"] for r in results) / expected if expected else 1.0
    precision = sum(r["true_positives"] for r in results) / findings if findings else 1.0
    tokens = sum(r["tokens"] for r in results)
    print(f"\nrecall={recall:.2f}  precision={precision:.2f}  total_tokens={tokens:,}")

    report = Path(__file__).parent / "last_report.json"
    report.write_text(
        json.dumps(
            {"recall": recall, "precision": precision, "model": settings.model, "cases": results},
            indent=2,
        )
    )
    ok = recall >= args.min_recall and precision >= args.min_precision
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
