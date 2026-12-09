#!/usr/bin/env python3
"""Check the DevOps-side CMS health and log contract (issue #68).

The script is read-only. It verifies that the local Compose service uses the
authoritative endpoints ``/healthz`` and ``/readyz`` and that the committed
CMS log example carries a UUIDv4 ``correlation_id``. It never edits files,
starts containers or touches the authoritative log-schema checker.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COMPOSE = ROOT / "deploy" / "dev" / "cms-compose.yml"
DEFAULT_SAMPLE = (
    ROOT / "docs" / "examples" / "logs" / "cms-request-finished.jsonl"
)
REQUIRED_FIELDS = (
    "event",
    "component",
    "operation",
    "outcome",
    "timestamp",
    "environment",
    "release",
)
OLD_ENDPOINT_RE = re.compile(r'"\/(?:health|ready)"')


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compose", type=Path, default=DEFAULT_COMPOSE)
    parser.add_argument("--sample", type=Path, default=DEFAULT_SAMPLE)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args(argv)


def check_compose(path: Path) -> list[str]:
    """Return reasons why the Compose healthcheck does not match."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return [f"compose file unreadable: {path}"]

    reasons: list[str] = []
    normalized = text.replace('\\"', '"')
    if "cms-api:" not in normalized:
        reasons.append("cms-api service missing")
    if "healthcheck:" not in normalized:
        reasons.append("cms-api healthcheck missing")
    for endpoint in ("/healthz", "/readyz"):
        if f'"{endpoint}"' not in normalized:
            reasons.append(f"healthcheck missing {endpoint}")
    for match in OLD_ENDPOINT_RE.findall(normalized):
        reasons.append(f"old endpoint in healthcheck: {match}")
    return reasons


def check_log_sample(path: Path) -> list[str]:
    """Return reasons why the CMS log sample does not match."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return [f"log sample unreadable: {path}"]

    records: list[dict[str, Any]] = []
    for lineno, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            return [f"invalid JSON at {path.name}:{lineno}"]
        if isinstance(record, dict):
            records.append(record)
    if not records:
        return ["log sample has no JSON objects"]

    reasons: list[str] = []
    for field in REQUIRED_FIELDS:
        if not all(isinstance(item.get(field), str) and item[field] for item in records):
            reasons.append(f"log field missing: {field}")
    for index, record in enumerate(records, 1):
        value = record.get("correlation_id")
        try:
            valid = isinstance(value, str) and UUID(value).version == 4
        except ValueError:
            valid = False
        if not valid:
            reasons.append(f"record {index}: correlation_id is not UUIDv4")
    return reasons


def main(argv: list[str] | None = None) -> int:
    """Run the read-only contract checks."""
    args = parse_args(argv)
    reasons = check_compose(args.compose) + check_log_sample(args.sample)
    verdict = "PASS" if not reasons else "FAIL"
    details = {
        "verdict": verdict,
        "exit_code": 0 if not reasons else 1,
        "compose": str(args.compose),
        "sample": str(args.sample),
        "reasons": reasons,
        "does_not_prove": [
            "runtime availability",
            "real Loki ingestion",
            "database readiness",
        ],
    }
    if args.json:
        print(json.dumps(details, sort_keys=True, ensure_ascii=True))
    elif reasons:
        for reason in reasons:
            print(f"FAIL: {reason}", file=sys.stderr)
    else:
        print("ok: CMS health endpoints and correlation_id contract")
    return int(details["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
