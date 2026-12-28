#!/usr/bin/env python3
"""Unit tests for the server-side Prometheus config renderer."""
import importlib.util
from pathlib import Path
import tempfile
import unittest

import yaml


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "render_prometheus_config", ROOT / "scripts/render-prometheus-config.py",
)
assert SPEC is not None and SPEC.loader is not None
renderer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(renderer)


class PrometheusRender(unittest.TestCase):
    def test_keeps_release_jobs_and_adds_external_probe(self):
        base = ROOT / "deploy/observability/prometheus.yml"
        template = ROOT / "deploy/observability/prometheus-external.yml.template"
        data = renderer.render(base, template, "https://sreda.sielom.ru")
        jobs = {job["job_name"]: job for job in data["scrape_configs"]}
        self.assertIn("alloy", jobs)
        self.assertIn("sreda-external", jobs)
        self.assertEqual(
            jobs["sreda-external"]["static_configs"][0]["targets"],
            ["https://sreda.sielom.ru/"],
        )

    def test_rejects_staging_retired_domain(self):
        base = ROOT / "deploy/observability/prometheus.yml"
        template = ROOT / "deploy/observability/prometheus-external.yml.template"
        with self.assertRaises(SystemExit):
            renderer.render(base, template, "https://cms.sr3da.ru")

    def test_atomic_output_is_valid_yaml(self):
        base = ROOT / "deploy/observability/prometheus.yml"
        template = ROOT / "deploy/observability/prometheus-external.yml.template"
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "overrides/prometheus.yml"
            renderer.write_atomic(output, renderer.render(base, template, "https://staging.sreda.sielom.ru"))
            data = yaml.safe_load(output.read_text(encoding="utf-8"))
            targets = [
                target for job in data["scrape_configs"] if job["job_name"] == "sreda-external"
                for target in job["static_configs"][0]["targets"]
            ]
            self.assertEqual(targets, ["https://staging.sreda.sielom.ru/"])


if __name__ == "__main__":
    unittest.main()
