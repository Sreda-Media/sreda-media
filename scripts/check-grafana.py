#!/usr/bin/env python3
"""Verify that the live Grafana loaded the alert provisioning from a release."""
import argparse
import http.client
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import quote

import yaml


REQUIRED_RULES = {"sreda-slo-fast-burn", "sreda-slo-slow-burn"}
REQUIRED_CONTACT = "sreda-telegram"


def get_json(port, path, token=None):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"{path}: HTTP {response.status}")
        return json.loads(response.read(4 * 1024 * 1024 + 1))
    finally:
        connection.close()


def contains(expected, actual):
    """Grafana can add defaults when it serializes a provisioned query."""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(
            key in actual and contains(value, actual[key])
            for key, value in expected.items()
        )
    if isinstance(expected, list):
        return (
            isinstance(actual, list) and len(expected) == len(actual)
            and all(contains(left, right) for left, right in zip(expected, actual))
        )
    return expected == actual


def load_provisioning(release):
    def read_yaml(path):
        return yaml.safe_load((release / path).read_text(encoding="utf-8"))

    rules_document = read_yaml("grafana-provisioning/alerting/rules.yml")
    rules = [rule for group in rules_document["groups"] for rule in group["rules"]]
    contacts = read_yaml("telegram/contact-points.yml")["contactPoints"]
    receivers = {
        (point["name"], receiver["uid"])
        for point in contacts for receiver in point["receivers"]
    }
    dashboards = set()
    for path in sorted((release / "grafana-dashboards").glob("*.json")):
        dashboard = json.loads(path.read_text(encoding="utf-8"))
        uid = dashboard.get("uid") if isinstance(dashboard, dict) else None
        if not isinstance(uid, str) or not uid:
            raise ValueError(f"dashboard without uid: {path.name}")
        dashboards.add(uid)
    deleted = {rule["uid"] for rule in rules_document.get("deleteRules", [])}
    return rules, deleted, receivers, dashboards


def check(rules, deleted, receivers, token, external_probe, dashboards=()):
    def grafana(path):
        return get_json(3000, path, token)

    if get_json(3000, "/api/health").get("database") != "ok":
        raise ValueError("Grafana database not ready")
    prefix = "/api/v1/provisioning"
    actual_rules = {item["uid"]: item for item in grafana(f"{prefix}/alert-rules")}
    if not REQUIRED_RULES.issubset(actual_rules):
        missing = ", ".join(sorted(REQUIRED_RULES - set(actual_rules)))
        raise ValueError(f"Grafana is missing required alert rules: {missing}")
    if not REQUIRED_RULES.issubset({rule["uid"] for rule in rules}):
        missing = ", ".join(sorted(REQUIRED_RULES - {rule["uid"] for rule in rules}))
        raise ValueError(f"release is missing required alert rules: {missing}")
    for expected in rules:
        uid = expected["uid"]
        actual = actual_rules.get(uid, {})
        fields = ("title", "condition", "data", "labels", "annotations", "isPaused")
        # Grafana adds query defaults while keeping the provisioned expression.
        if not contains({key: expected[key] for key in fields if key in expected}, actual):
            raise ValueError(f"Grafana alert rule differs from release: {uid}")
    if deleted.intersection(actual_rules):
        raise ValueError("Grafana still reports a rule marked for deletion")
    actual_contacts = {
        (item["name"], item["uid"]) for item in grafana(f"{prefix}/contact-points")
    }
    if not any(name == REQUIRED_CONTACT for name, _ in actual_contacts):
        raise ValueError(f"Grafana is missing contact point {REQUIRED_CONTACT}")
    if not any(name == REQUIRED_CONTACT for name, _ in receivers):
        raise ValueError(f"release is missing contact point {REQUIRED_CONTACT}")
    if not receivers.issubset(actual_contacts):
        raise ValueError("Grafana did not load the expected alert contact points")

    for uid in ("loki", "prometheus"):
        grafana(f"/api/datasources/uid/{quote(uid, safe='')}")
    for uid in sorted(dashboards):
        loaded = grafana(f"/api/dashboards/uid/{quote(uid, safe='')}")
        if not isinstance(loaded, dict) or (loaded.get("dashboard") or {}).get("uid") != uid:
            raise ValueError(f"Grafana did not load dashboard: {uid}")
    if external_probe:
        targets = grafana(
            "/api/datasources/proxy/uid/prometheus/api/v1/targets?state=active"
        )["data"]["activeTargets"]
        if not any(
            target.get("labels", {}).get("job") == "sreda-external"
            and target.get("health") == "up"
            for target in targets
        ):
            raise ValueError("Prometheus has no healthy sreda-external scrape")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("release", type=Path)
    parser.add_argument(
        "--token-file", type=Path,
        default=Path(os.environ.get("SREDA_OBSERVABILITY_ROOT", "/srv/sreda/observability-cd"))
        / "shared/grafana-read-token",
    )
    parser.add_argument("--require-external-probe", action="store_true")
    args = parser.parse_args()
    try:
        token = args.token_file.read_text(encoding="utf-8").strip()
        if not token or any(char.isspace() for char in token):
            raise ValueError
        rules, deleted, receivers, dashboards = load_provisioning(args.release)
    except (OSError, ValueError, KeyError, TypeError, yaml.YAMLError):
        print("Grafana smoke: cannot read the token or provisioning files", file=sys.stderr)
        return 1
    deadline = time.monotonic() + 90
    while True:
        try:
            check(rules, deleted, receivers, token, args.require_external_probe, dashboards)
            print("Grafana smoke: alert rules, contact points, dashboards and datasources verified")
            return 0
        except (OSError, http.client.HTTPException, KeyError, TypeError):
            reason = "Grafana or Prometheus is unavailable or returned an unexpected response"
        except json.JSONDecodeError:
            reason = "Grafana or Prometheus returned invalid JSON"
        except ValueError as exc:
            reason = str(exc)
        if time.monotonic() >= deadline:
            print(f"Grafana smoke: {reason}", file=sys.stderr)
            return 1
        time.sleep(2)


if __name__ == "__main__":
    raise SystemExit(main())
