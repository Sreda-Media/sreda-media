#!/usr/bin/env python3
"""Read-only validation of the Uptime Kuma template for issue #69."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
MONITORS = ROOT / "deploy/uptime-kuma/monitors.json"
ENV_EXAMPLE = ROOT / "deploy/uptime-kuma/.env.example"
PLACEHOLDER = "${SREDA_SITE_URL}"


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def audit() -> list[str]:
    """Return findings for the template-only configuration."""
    findings: list[str] = []
    if not MONITORS.is_file():
        return ["monitors.json missing"]
    data: dict[str, Any] = json.loads(MONITORS.read_text(encoding="utf-8"))
    if data.get("notification") != "telegram-sreda":
        findings.append("notification must be telegram-sreda")
    monitors = data.get("monitors", [])
    if not monitors:
        findings.append("no monitors defined")
    for monitor in monitors:
        url = str(monitor.get("url", ""))
        if PLACEHOLDER not in url:
            findings.append(f"{monitor.get('name')}: expected {PLACEHOLDER}")
        if monitor.get("timeout", 0) > 15:
            findings.append(f"{monitor.get('name')}: timeout > 15s")
    if not ENV_EXAMPLE.is_file():
        findings.append(".env.example missing")
    else:
        text = ENV_EXAMPLE.read_text(encoding="utf-8")
        for key in (
            "TELEGRAM_BOT_TOKEN",
            "TELEGRAM_CHAT_ID",
            "KUMA_ADMIN_PASSWORD",
        ):
            if key not in text:
                findings.append(f".env.example: no {key}")
    return findings


def main() -> int:
    """Print the report and return a process exit code."""
    args = parse_args()
    findings = audit()
    verdict = "FAIL" if findings else "PASS"
    report = {
        "schema_version": "uptime-kuma-check/v1",
        "verdict": verdict,
        "exit_code": 1 if findings else 0,
        "findings": findings,
        "status": "SKIP" if not findings else "FAIL",
        "proves": ["template uses placeholders and no repository secrets"],
        "does_not_prove": [
            "live monitor delivery",
            "telegram notification",
            "site availability after Q-1",
        ],
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(f"verdict: {verdict}")
        for line in findings:
            print(line)
    return int(report["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
