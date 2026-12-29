import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch


SPEC = importlib.util.spec_from_file_location(
    "check_grafana", Path(__file__).resolve().parents[1] / "check-grafana.py",
)
assert SPEC is not None and SPEC.loader is not None
grafana = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(grafana)


class GrafanaSmoke(unittest.TestCase):
    def setUp(self):
        self.rule = {
            "uid": "sreda-slo-fast-burn", "title": "Test", "condition": "A",
            "data": [{"model": {"expr": "new"}, "refId": "A"}],
        }
        self.second_rule = {
            "uid": "sreda-slo-slow-burn", "title": "Test slow", "condition": "A",
            "data": [{"model": {"expr": "new"}, "refId": "A"}],
        }
        self.probe_health = "up"
        self.expression = "new"
        self.contacts = [("sreda-telegram", "sreda-telegram")]

    def fake_get(self, port, path, token=None):
        if path == "/api/health":
            return {"database": "ok"}
        self.assertEqual(port, 3000)
        self.assertEqual(token, "read-token")
        if path.startswith("/api/datasources/proxy/uid/prometheus/api/v1/targets"):
            return {"data": {"activeTargets": [
                {"labels": {"job": "sreda-external"}, "health": self.probe_health},
            ]}}
        if path.endswith("/alert-rules"):
            return [
                dict(rule, data=[{"model": {"expr": self.expression, "intervalMs": 1000}, "refId": "A"}])
                for rule in (self.rule, self.second_rule)
            ]
        if path.endswith("/contact-points"):
            return [{"name": name, "uid": uid} for name, uid in self.contacts]
        if "/api/dashboards/uid/" in path:
            uid = path.rsplit("/", 1)[-1]
            return {"dashboard": {"uid": uid}}
        return {}

    def verify(self, deleted=(), rules=None):
        with patch.object(grafana, "get_json", side_effect=self.fake_get):
            grafana.check(
                rules or [self.rule, self.second_rule], set(deleted),
                set(self.contacts), "read-token", external_probe=True,
                dashboards={"sreda-overview", "sreda-slo", "sreda-slo-external"},
            )

    def test_accepts_provisioned_rule_and_healthy_probe(self):
        self.verify()

    def test_rejects_stale_expression_with_same_uid(self):
        self.expression = "old"
        with self.assertRaisesRegex(ValueError, "rule differs"):
            self.verify()

    def test_rejects_missing_probe_health(self):
        self.probe_health = "down"
        with self.assertRaisesRegex(ValueError, "sreda-external"):
            self.verify()

    def test_rejects_rule_marked_for_deletion(self):
        with self.assertRaisesRegex(ValueError, "marked for deletion"):
            self.verify(deleted=("sreda-slo-fast-burn",))

    def test_rejects_missing_slo_rule(self):
        with self.assertRaisesRegex(ValueError, "missing required alert rules"):
            self.verify(rules=[self.rule])

    def test_rejects_missing_telegram_contact(self):
        self.contacts = [("other", "other")]
        with self.assertRaisesRegex(ValueError, "sreda-telegram"):
            self.verify()
