#!/usr/bin/env python3
"""End-to-end synchronization test against an isolated Uptime Kuma container."""
from __future__ import annotations

import copy
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SYNC_SCRIPT = ROOT / "scripts/sync-uptime-kuma.py"
MONITORS = ROOT / "deploy/uptime-kuma/monitors.json"
SITE = "https://sreda.sielom.ru"
USERNAME = "admin"
PASSWORD = "-".join(("integration", "pass", "1"))
NOTIFICATION = "telegram-sreda"

SPEC = importlib.util.spec_from_file_location("sync_uptime_kuma", SYNC_SCRIPT)
assert SPEC is not None and SPEC.loader is not None
sync_kuma = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync_kuma)


def connect(port):
    client = sync_kuma.KumaClient(f"http://127.0.0.1:{port}", timeout=20)
    client.connect()
    return client


def login(port):
    client = connect(port)
    client.login(
        {
            "token": None,
            "username": USERNAME,
            "password": PASSWORD,
            "twofa_token": None,
            "site_url": None,
            "timeout_seconds": 20,
        }
    )
    return client


def monitors(client):
    return sync_kuma._live_by_id(client.refresh_monitors())


def new_monitor_payload(name, url):
    payload = copy.deepcopy(sync_kuma.MONITOR_DEFAULTS)
    payload.update(
        {
            "name": name,
            "url": url,
            "interval": 60,
            "timeout": 15,
            "accepted_statuscodes": ["200"],
            "notificationIDList": {},
        }
    )
    return payload


def run_sync(port, monitors_path, config_path, state_path, journal_path, failures_path, mode):
    command = [
        sys.executable,
        str(SYNC_SCRIPT),
        mode,
        str(monitors_path),
        "--site-url",
        SITE,
        "--config",
        str(config_path),
        "--state",
        str(state_path),
        "--journal",
        str(journal_path),
        "--failures-log",
        str(failures_path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120, check=False)
    if result.returncode != 0 and mode == "--apply":
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
    return result


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: kuma_integration.py <port>")
    port = int(sys.argv[1])
    with tempfile.TemporaryDirectory(prefix="kuma-integration-") as work_name:
        work = Path(work_name)
        config_path = work / "config.json"
        config_path.write_text(
            json.dumps(
                {
                    "url": f"http://127.0.0.1:{port}",
                    "username": USERNAME,
                    "password": PASSWORD,
                    "timeout_seconds": 20,
                }
            ),
            encoding="utf-8",
        )
        os.chmod(config_path, 0o600)

        client = connect(port)
        try:
            result = client.sio.call("setup", (USERNAME, PASSWORD), timeout=20)
            if not isinstance(result, dict) or result.get("ok") is not True:
                raise AssertionError(f"Kuma setup failed: {result}")
        finally:
            client.close()

        client = login(port)
        notification_payload = {
            "name": NOTIFICATION,
            "type": "telegram",
            "isDefault": False,
            "applyExisting": False,
            "telegramBotToken": "000000:integration-test",
            "telegramChatID": "1",
        }
        response = client.sio.call("addNotification", (notification_payload, None), timeout=20)
        if not isinstance(response, dict) or response.get("ok") is not True:
            raise AssertionError(f"notification creation failed: {response}")
        notification_id = response["id"]
        client.close()

        state = work / "state.json"
        journal = work / "journal.json"
        failures = work / "failures.jsonl"

        result = run_sync(port, MONITORS, config_path, state, journal, failures, "--dry-run")
        assert result.returncode == 0, result.stderr
        client = login(port)
        assert monitors(client) == {}, "dry-run must not create monitors"
        client.close()

        result = run_sync(port, MONITORS, config_path, state, journal, failures, "--apply")
        assert result.returncode == 0, result.stderr
        client = login(port)
        live = monitors(client)
        assert len(live) == 2, live
        by_name = {monitor["name"]: monitor for monitor in live.values()}
        expected = {
            "sreda-main": (SITE, "200"),
            "sreda-404": (SITE + "/__sreda-nonexistent-page__", "404"),
        }
        for name, (url, status) in expected.items():
            monitor = by_name[name]
            assert monitor["url"] == url, monitor
            assert monitor["accepted_statuscodes"] == [status], monitor
            assert monitor["interval"] == 60, monitor
            assert monitor["timeout"] == 15, monitor
            assert monitor["active"] is True, monitor
            assert monitor["notificationIDList"] == {str(notification_id): True}, monitor
        first_ids = {name: monitor["id"] for name, monitor in by_name.items()}
        saved = json.loads(state.read_text(encoding="utf-8"))
        for name, monitor_id in first_ids.items():
            assert saved["monitors"][name]["id"] == monitor_id

        result = run_sync(port, MONITORS, config_path, state, journal, failures, "--apply")
        assert result.returncode == 0, result.stderr
        client = login(port)
        assert len(monitors(client)) == 2, "repeated synchronization created duplicates"
        manual_id = client.add_monitor(
            new_monitor_payload("manual-monitor", "https://example.invalid/manual")
        )
        client.close()

        declaration = json.loads(MONITORS.read_text(encoding="utf-8"))
        declaration["interval_seconds"] = 120
        declaration["monitors"].append(
            {
                "name": "sreda-extra",
                "type": "http",
                "url": "${SREDA_SITE_URL}/extra",
                "expected_status": 200,
                "timeout": 10,
                "interval_seconds": 120,
            }
        )
        changed = work / "monitors-changed.json"
        changed.write_text(json.dumps(declaration), encoding="utf-8")
        result = run_sync(port, changed, config_path, state, journal, failures, "--apply")
        assert result.returncode == 0, result.stderr
        client = login(port)
        live = monitors(client)
        by_name = {monitor["name"]: monitor for monitor in live.values()}
        assert by_name["sreda-main"]["id"] == first_ids["sreda-main"]
        assert by_name["sreda-main"]["interval"] == 120
        assert by_name["sreda-404"]["id"] == first_ids["sreda-404"]
        assert by_name["manual-monitor"]["id"] == manual_id
        assert "sreda-extra" in by_name
        assert len(live) == 4
        client.close()

        reduced = work / "monitors-reduced.json"
        reduced_data = json.loads(MONITORS.read_text(encoding="utf-8"))
        reduced_data["interval_seconds"] = 120
        reduced_data["monitors"] = [
            monitor for monitor in reduced_data["monitors"] if monitor["name"] == "sreda-main"
        ]
        reduced.write_text(json.dumps(reduced_data), encoding="utf-8")
        result = run_sync(port, reduced, config_path, state, journal, failures, "--apply")
        assert result.returncode == 0, result.stderr
        client = login(port)
        by_name = {monitor["name"]: monitor for monitor in monitors(client).values()}
        assert "sreda-404" in by_name, "removing a monitor from JSON must not delete history"
        client.close()

        dry_data = json.loads(MONITORS.read_text(encoding="utf-8"))
        dry_data["interval_seconds"] = 180
        dry_path = work / "monitors-dry.json"
        dry_path.write_text(json.dumps(dry_data), encoding="utf-8")
        result = run_sync(port, dry_path, config_path, state, journal, failures, "--dry-run")
        assert result.returncode == 0, result.stderr
        assert "plan: update sreda-main (interval)" in result.stdout, result.stdout
        client = login(port)
        by_name = {monitor["name"]: monitor for monitor in monitors(client).values()}
        assert by_name["sreda-main"]["interval"] == 120, "dry-run modified Kuma"
        duplicate_id = client.add_monitor(new_monitor_payload("sreda-main", SITE + "/duplicate"))
        client.close()

        ambiguous_state = work / "ambiguous-state.json"
        ambiguous_journal = work / "ambiguous-journal.json"
        ambiguous_failures = work / "ambiguous-failures.jsonl"
        result = run_sync(
            port, MONITORS, config_path, ambiguous_state,
            ambiguous_journal, ambiguous_failures, "--apply",
        )
        assert result.returncode != 0, "ambiguous monitor names must fail"
        assert "ambiguous" in result.stderr.lower(), result.stderr
        assert not ambiguous_state.exists()
        client = login(port)
        assert duplicate_id in monitors(client)
        client.close()
    print("ok: Uptime Kuma integration synchronization")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
