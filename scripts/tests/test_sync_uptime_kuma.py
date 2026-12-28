#!/usr/bin/env python3
"""Unit tests for the Uptime Kuma synchronization logic."""
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/sync-uptime-kuma.py"
SPEC = importlib.util.spec_from_file_location("sync_uptime_kuma", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
sync_kuma = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(sync_kuma)

SITE = "https://sreda.sielom.ru"
NOTIFICATIONS = [
    {
        "id": 7,
        "name": "telegram-sreda",
        "config": json.dumps({"name": "telegram-sreda", "type": "telegram"}),
    }
]


def declaration(monitors=None):
    return sync_kuma.validate_declaration(
        {
            "notification": "telegram-sreda",
            "interval_seconds": 60,
            "monitors": monitors
            or [
                {
                    "name": "sreda-main",
                    "type": "http",
                    "url": "${SREDA_SITE_URL}",
                    "expected_status": 200,
                    "timeout": 15,
                },
                {
                    "name": "sreda-404",
                    "type": "http",
                    "url": "${SREDA_SITE_URL}/__sreda-nonexistent-page__",
                    "expected_status": 404,
                    "timeout": 15,
                },
            ],
        }
    )


class FakeKuma:
    def __init__(self, notifications=None):
        self._notifications = copy.deepcopy(NOTIFICATIONS if notifications is None else notifications)
        self.store = {}
        self.next_id = 1
        self.fail_edit_once = set()
        self.mutations = []

    def notifications(self):
        return copy.deepcopy(self._notifications)

    def monitors(self):
        return {str(key): copy.deepcopy(value) for key, value in self.store.items()}

    def refresh_monitors(self):
        return self.monitors()

    def get_monitor(self, monitor_id):
        if monitor_id not in self.store:
            raise sync_kuma.KumaError("monitor not found")
        return copy.deepcopy(self.store[monitor_id])

    def add_monitor(self, payload):
        monitor_id = self.next_id
        self.next_id += 1
        monitor = copy.deepcopy(payload)
        monitor["id"] = monitor_id
        monitor.setdefault("active", True)
        monitor.setdefault("maxretries", 0)
        monitor.setdefault("method", "GET")
        monitor["notificationIDList"] = dict(monitor.get("notificationIDList") or {})
        self.store[monitor_id] = monitor
        self.mutations.append(("add", monitor_id))
        return monitor_id

    def edit_monitor(self, payload):
        monitor_id = payload["id"]
        if monitor_id not in self.store:
            raise sync_kuma.KumaError("monitor not found")
        name = payload.get("name")
        if name in self.fail_edit_once:
            self.fail_edit_once.remove(name)
            raise sync_kuma.KumaError("monitor update rejected: simulated failure")
        active = self.store[monitor_id].get("active", True)
        updated = copy.deepcopy(payload)
        updated["active"] = active
        self.store[monitor_id] = updated
        self.mutations.append(("edit", monitor_id))

    def resume_monitor(self, monitor_id):
        self.store[monitor_id]["active"] = True
        self.mutations.append(("resume", monitor_id))

    def pause_monitor(self, monitor_id):
        self.store[monitor_id]["active"] = False
        self.mutations.append(("pause", monitor_id))

    def seed(self, name, url="https://example.invalid", **extra):
        monitor_id = self.next_id
        self.next_id += 1
        monitor = {
            "id": monitor_id,
            "name": name,
            "type": "http",
            "url": url,
            "interval": 60,
            "timeout": 15,
            "accepted_statuscodes": ["200"],
            "notificationIDList": {},
            "active": True,
            "method": "GET",
            "maxretries": 0,
        }
        monitor.update(extra)
        self.store[monitor_id] = monitor
        return monitor_id


class DeclarationValidation(unittest.TestCase):
    def test_rejects_duplicates_and_bad_values(self):
        with self.assertRaisesRegex(sync_kuma.SyncError, "duplicate"):
            declaration([
                {"name": "same", "type": "http", "url": SITE, "expected_status": 200, "timeout": 15},
                {"name": "same", "type": "http", "url": SITE, "expected_status": 200, "timeout": 15},
            ])
        with self.assertRaisesRegex(sync_kuma.SyncError, "expected_status"):
            declaration([
                {"name": "bad", "type": "http", "url": SITE, "expected_status": 99, "timeout": 15},
            ])
        with self.assertRaisesRegex(sync_kuma.SyncError, "interval_seconds"):
            declaration([
                {"name": "fast", "type": "http", "url": SITE, "expected_status": 200,
                 "timeout": 15, "interval_seconds": 5},
            ])

    def test_site_url_rejects_retired_domain(self):
        for value in ("https://sr3da.ru", "https://cms.sr3da.ru", "http://sreda.sielom.ru"):
            with self.subTest(value=value):
                with self.assertRaises(sync_kuma.SyncError):
                    sync_kuma.resolve_site_url(value)
        self.assertEqual(sync_kuma.resolve_site_url("https://sreda.sielom.ru/"), SITE)
        self.assertEqual(
            sync_kuma.resolve_site_url("https://staging.sreda.sielom.ru"),
            "https://staging.sreda.sielom.ru",
        )

    def test_render_substitutes_site_url(self):
        rendered = sync_kuma.render_monitors(declaration(), SITE)
        self.assertEqual(rendered[0]["url"], SITE)
        self.assertEqual(rendered[1]["url"], SITE + "/__sreda-nonexistent-page__")
        self.assertEqual(rendered[1]["accepted_statuscodes"], ["404"])

    def test_notification_matching_rejects_ambiguous_or_missing(self):
        with self.assertRaisesRegex(sync_kuma.SyncError, "not configured"):
            sync_kuma.notification_id_for([], "telegram-sreda")
        duplicate = copy.deepcopy(NOTIFICATIONS * 2)
        with self.assertRaisesRegex(sync_kuma.SyncError, "ambiguous"):
            sync_kuma.notification_id_for(duplicate, "telegram-sreda")
        wrong = [{"id": 1, "name": "telegram-sreda", "config": json.dumps({"type": "webhook"})}]
        with self.assertRaisesRegex(sync_kuma.SyncError, "Telegram"):
            sync_kuma.notification_id_for(wrong, "telegram-sreda")


class Synchronization(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.state = self.root / "state/kuma-sync.json"
        self.journal = self.root / "state/kuma-sync-journal.json"
        self.failures = self.root / "state/kuma-sync-failures.jsonl"
        self.logs = []

    def run_sync(self, client, decl, *, dry_run=False):
        sync_kuma.synchronize(
            client,
            decl,
            SITE,
            self.state,
            self.journal,
            self.failures,
            dry_run=dry_run,
            log=self.logs.append,
        )

    def test_dry_run_does_not_write(self):
        client = FakeKuma()
        self.run_sync(client, declaration(), dry_run=True)
        self.assertEqual(client.store, {})
        self.assertFalse(self.state.exists())
        self.assertFalse(self.journal.exists())
        self.assertTrue(any("plan: create sreda-main" in line for line in self.logs))

    def test_create_is_idempotent_and_preserves_unmanaged_and_removed(self):
        client = FakeKuma()
        unmanaged = client.seed("manual-monitor")
        self.run_sync(client, declaration())
        self.assertEqual(len(client.store), 3)
        first_state = json.loads(self.state.read_text(encoding="utf-8"))
        ids = {name: entry["id"] for name, entry in first_state["monitors"].items()}
        self.assertEqual(ids["sreda-main"], 2)
        self.assertEqual(ids["sreda-404"], 3)
        for monitor_id in ids.values():
            monitor = client.store[monitor_id]
            self.assertEqual(monitor["notificationIDList"], {"7": True})
            self.assertTrue(monitor["active"])
        self.assertEqual(client.store[ids["sreda-main"]]["accepted_statuscodes"], ["200"])
        self.assertEqual(client.store[ids["sreda-404"]]["accepted_statuscodes"], ["404"])

        client.mutations.clear()
        self.logs.clear()
        self.run_sync(client, declaration())
        self.assertEqual(client.mutations, [])
        self.assertEqual(len(client.store), 3)
        self.assertIn("plan: unchanged sreda-main", self.logs)

        removed_declaration = declaration([
            {
                "name": "sreda-main",
                "type": "http",
                "url": "${SREDA_SITE_URL}",
                "expected_status": 200,
                "timeout": 15,
            }
        ])
        self.run_sync(client, removed_declaration)
        self.assertIn(unmanaged, client.store)
        self.assertIn(ids["sreda-404"], client.store)
        state = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertIn("sreda-404", state["monitors"])

    def test_ambiguous_name_fails_before_any_write(self):
        client = FakeKuma()
        client.seed("sreda-main")
        client.seed("sreda-main")
        with self.assertRaisesRegex(sync_kuma.SyncError, "ambiguous matching"):
            self.run_sync(client, declaration())
        self.assertEqual(client.mutations, [])

    def test_missing_notification_fails_before_any_write(self):
        client = FakeKuma(notifications=[])
        with self.assertRaisesRegex(sync_kuma.SyncError, "not configured"):
            self.run_sync(client, declaration())
        self.assertEqual(client.store, {})

    def test_state_id_wins_over_name_lookup(self):
        client = FakeKuma()
        self.run_sync(client, declaration())
        state = json.loads(self.state.read_text(encoding="utf-8"))
        monitor_id = state["monitors"]["sreda-main"]["id"]
        client.store[monitor_id]["name"] = "renamed-outside"
        self.run_sync(client, declaration())
        self.assertEqual(client.store[monitor_id]["name"], "sreda-main")
        self.assertEqual(len(client.store), 2)

    def test_partial_failure_restores_previous_settings(self):
        client = FakeKuma()
        self.run_sync(client, declaration())
        state = json.loads(self.state.read_text(encoding="utf-8"))
        main_id = state["monitors"]["sreda-main"]["id"]
        previous_url = client.store[main_id]["url"]
        changed = declaration([
            {
                "name": "sreda-main",
                "type": "http",
                "url": "${SREDA_SITE_URL}/new",
                "expected_status": 200,
                "timeout": 15,
            },
            {
                "name": "sreda-404",
                "type": "http",
                "url": "${SREDA_SITE_URL}/changed-404",
                "expected_status": 404,
                "timeout": 15,
            },
        ])
        client.fail_edit_once.add("sreda-404")
        with self.assertRaisesRegex(sync_kuma.SyncError, "previous settings restored"):
            self.run_sync(client, changed)
        self.assertEqual(client.store[main_id]["url"], previous_url)
        journal = json.loads(self.journal.read_text(encoding="utf-8"))
        self.assertEqual(journal["status"], "rolled_back")
        self.assertTrue(self.failures.exists())
        self.assertIn("sreda-404", self.failures.read_text(encoding="utf-8"))

    def test_partial_failure_pauses_new_monitor_and_keeps_id(self):
        client = FakeKuma()
        self.run_sync(client, declaration())
        state = json.loads(self.state.read_text(encoding="utf-8"))
        main_id = state["monitors"]["sreda-main"]["id"]
        changed = declaration([
            {
                "name": "sreda-new",
                "type": "http",
                "url": "${SREDA_SITE_URL}/new",
                "expected_status": 200,
                "timeout": 15,
            },
            {
                "name": "sreda-main",
                "type": "http",
                "url": "${SREDA_SITE_URL}/changed",
                "expected_status": 200,
                "timeout": 15,
            },
        ])
        client.fail_edit_once.add("sreda-main")
        with self.assertRaisesRegex(sync_kuma.SyncError, "previous settings restored"):
            self.run_sync(client, changed)
        created = [monitor for monitor in client.store.values() if monitor["name"] == "sreda-new"]
        self.assertEqual(len(created), 1)
        self.assertFalse(created[0]["active"])
        state_after = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual(state_after["monitors"]["sreda-new"]["id"], created[0]["id"])
        self.assertEqual(client.store[main_id]["url"], SITE)


if __name__ == "__main__":
    unittest.main()
