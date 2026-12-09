#!/usr/bin/env python3
"""Read-only audit of CI hygiene for issue #72.

Checks Node.js setup versions and records which dependency advisories need
repository settings rather than workflow edits. It never edits files or gates
CI on advisory findings.
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = ROOT / ".github/workflows"
NODE_VERSION = re.compile(r"node-version:\s*['\"]?(\d+(?:\.\d+)*)")


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def audit_node_versions() -> list[str]:
    """Flag Node.js 20 setups that produce deprecation warnings."""
    findings: list[str] = []
    for wf in sorted(WORKFLOWS.glob("*.y*ml")):
        for lineno, line in enumerate(
            wf.read_text(encoding="utf-8").splitlines(), 1
        ):
            match = NODE_VERSION.search(line)
            if match and match.group(1).split(".")[0] == "20":
                findings.append(
                    f"{wf.relative_to(ROOT)}:{lineno}: node-version 20"
                )
    return findings


def build_report() -> dict[str, Any]:
    """Build the machine-readable hygiene report."""
    findings = audit_node_versions()
    return {
        "schema_version": "ci-hygiene/v1",
        "checks": [
            {
                "id": "node-version-not-20",
                "status": "FAIL" if findings else "PASS",
                "findings": findings,
                "proves": ["no Node.js 20 setup steps in workflows"],
                "does_not_prove": [
                    "runtime availability",
                    "dependency graph repository setting",
                    "advisory absence",
                ],
            },
            {
                "id": "dependency-graph-setting",
                "status": "SKIP",
                "skip_reason": "repository setting owned by @Cewerty",
                "proves": [],
                "does_not_prove": [
                    "dependency review availability",
                    "Dependabot configuration",
                ],
            },
        ],
    }


def main() -> int:
    """Print the report and return a process exit code."""
    args = parse_args()
    report = build_report()
    failed = any(c["status"] == "FAIL" for c in report["checks"])
    report["verdict"] = "FAIL" if failed else "PASS"
    report["exit_code"] = 1 if failed else 0
    if args.json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        for check in report["checks"]:
            print(f"{check['id']}: {check['status']}")
        for line in sum(
            [check.get("findings", []) for check in report["checks"]], []
        ):
            print(line)
        print(f"verdict: {report['verdict']}")
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
