#!/usr/bin/env python3
"""Render the effective Prometheus config from a release plus the external probe."""
from __future__ import annotations

import copy
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import yaml


def fail(message: str) -> None:
    raise SystemExit(f"render-prometheus: {message}")


def render(base_path: Path, template_path: Path, site_url: str) -> dict:
    parsed = urlparse(site_url)
    if parsed.scheme != "https" or not parsed.hostname:
        fail("SREDA_SITE_URL must be an absolute https URL")
    if "sr3da.ru" in site_url.lower() or parsed.path not in {"", "/"}:
        fail("SREDA_SITE_URL is not an allowed origin")
    try:
        base = yaml.safe_load(base_path.read_text(encoding="utf-8"))
        template_text = template_path.read_text(encoding="utf-8")
    except (OSError, yaml.YAMLError) as error:
        fail(f"cannot read Prometheus configuration: {type(error).__name__}")
    if not isinstance(base, dict) or not isinstance(base.get("scrape_configs"), list):
        fail("base Prometheus config has no scrape_configs")
    target_url = site_url.rstrip("/") + "/"
    rendered_template = template_text.replace("${SREDA_SITE_URL}", target_url)
    try:
        template = yaml.safe_load(rendered_template)
    except yaml.YAMLError as error:
        fail(f"cannot parse Prometheus template: {type(error).__name__}")
    if not isinstance(template, dict) or not isinstance(template.get("scrape_configs"), list):
        fail("Prometheus template has no scrape_configs")
    external = [
        job for job in template["scrape_configs"]
        if isinstance(job, dict) and job.get("job_name") == "sreda-external"
    ]
    if len(external) != 1:
        fail("Prometheus template must define exactly one sreda-external job")
    merged = copy.deepcopy(base)
    merged["scrape_configs"] = [
        job for job in merged["scrape_configs"]
        if not (isinstance(job, dict) and job.get("job_name") == "sreda-external")
    ]
    merged["scrape_configs"].append(external[0])
    return merged


def write_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def main() -> int:
    if len(sys.argv) != 5:
        fail("usage: render-prometheus-config.py <base.yml> <template.yml> <site_url> <output.yml>")
    base_path, template_path, site_url, output_path = (
        Path(sys.argv[1]),
        Path(sys.argv[2]),
        sys.argv[3],
        Path(sys.argv[4]),
    )
    data = render(base_path, template_path, site_url)
    try:
        write_atomic(output_path, data)
    except (OSError, yaml.YAMLError) as error:
        fail(f"cannot write Prometheus configuration: {type(error).__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
