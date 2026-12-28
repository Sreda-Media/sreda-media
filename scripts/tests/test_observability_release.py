#!/usr/bin/env python3
"""Exercise the stdin interface shared by CI and the VPS."""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
RECEIVER = ROOT / "scripts/deploy-observability.sh"
OBS = "deploy/observability"
KUMA = "deploy/uptime-kuma"


def archive(entries=(), base_entries=None):
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as stream:
        for path, data in [
            *(
                [
                    (f"{OBS}/docker-compose.yml", b"services: {}\n"),
                    (f"{OBS}/grafana-provisioning/alerting/rules.yml", b"{}\n"),
                    (f"{KUMA}/docker-compose.yml", b"services: {}\n"),
                    (f"{KUMA}/monitors.json", b"{}\n"),
                ]
                if base_entries is None
                else base_entries
            ),
            *entries,
        ]:
            if isinstance(data, tarfile.TarInfo):
                stream.addfile(data)
            else:
                info = tarfile.TarInfo(path)
                info.size = len(data)
                stream.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class ArchiveCheck(unittest.TestCase):
    def run_receiver(self, payload):
        return subprocess.run(
            ["bash", RECEIVER.as_posix(), "--check-archive"],
            cwd=ROOT, input=payload, capture_output=True, timeout=30, check=False,
        )

    def test_example_env_is_allowed(self):
        result = self.run_receiver(archive([(f"{OBS}/.env.example", b"VAR=test\n")]))
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_invalid_archive_fails(self):
        self.assertNotEqual(self.run_receiver(b"not gzip").returncode, 0)

    def test_rejects_env_and_paths_outside_release(self):
        for path in (
            f"{OBS}/.env", f"{KUMA}/nested/.env.production",
            f"{OBS}/../outside.yml", f"/{OBS}/file.yml",
            f"{OBS}/folder/.env.example/child", "scripts/foreign.sh",
            f"{OBS}/docker-compose.yml", f"{OBS}/dir/./file",
        ):
            with self.subTest(path=path):
                result = self.run_receiver(archive([(path, b"")]))
                self.assertNotEqual(result.returncode, 0)

    def test_rejects_links_and_special_entries(self):
        for kind in (
            tarfile.SYMTYPE, tarfile.LNKTYPE, tarfile.FIFOTYPE,
            tarfile.CHRTYPE, tarfile.BLKTYPE,
        ):
            with self.subTest(kind=kind):
                entry = tarfile.TarInfo(f"{OBS}/invalid")
                entry.type = kind
                entry.linkname = f"{OBS}/docker-compose.yml"
                result = self.run_receiver(archive([(entry.name, entry)]))
                self.assertNotEqual(result.returncode, 0)

    def test_rejects_duplicate_paths_and_missing_required_files(self):
        duplicate = archive(
            [("deploy/observability/docker-compose.yml", b"services: {}\n")],
            base_entries=[],
        )
        self.assertNotEqual(self.run_receiver(duplicate).returncode, 0)
        missing = archive(base_entries=[(f"{OBS}/docker-compose.yml", b"services: {}\n")])
        self.assertNotEqual(self.run_receiver(missing).returncode, 0)

    def test_rejects_expansion_beyond_limit(self):
        payload = archive([(f"{OBS}/oversize.yml", b"x" * (64 * 1024 * 1024 + 1))])
        self.assertNotEqual(self.run_receiver(payload).returncode, 0)


@unittest.skipIf(os.name != "posix", "deployment rollback test requires POSIX permissions")
class DeployRollback(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location(
            "observability_release", ROOT / "scripts/observability_release.py",
        )
        assert spec is not None and spec.loader is not None
        self.release = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.release)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for directory in (
            self.root / "shared/overrides",
            self.root / "releases",
            self.root / "state",
        ):
            directory.mkdir(parents=True, exist_ok=True)
            directory.chmod(0o755)
        self.root.chmod(0o755)
        (self.root / "shared").chmod(0o755)
        baseline = self.root / "releases/baseline"
        obs = baseline / "deploy/observability"
        obs.mkdir(parents=True)
        compose = obs / "docker-compose.yml"
        compose.write_text("services: {}\n", encoding="utf-8")
        compose.chmod(0o644)
        rules = obs / "grafana-provisioning/alerting/rules.yml"
        rules.parent.mkdir(parents=True)
        rules.write_text("{}\n", encoding="utf-8")
        rules.chmod(0o644)
        for directory in [baseline, baseline / "deploy", obs, rules.parent]:
            directory.chmod(0o755)
        (self.root / "current").symlink_to(baseline, target_is_directory=True)
        env_file = self.root / "shared/observability.env"
        env_file.write_text("SREDA_SITE_URL=https://sreda.sielom.ru\n", encoding="utf-8")
        env_file.chmod(0o600)
        self.compose_sha = hashlib.sha256(compose.read_bytes()).hexdigest()
        settings = {
            "observability": {
                "project": "sreda-observability",
                "profiles": [],
                "compose_sha256": [self.compose_sha],
                "env_file": str(env_file),
                "overrides": [],
            }
        }
        deploy_json = self.root / "shared/deploy.json"
        deploy_json.write_text(json.dumps(settings), encoding="utf-8")
        deploy_json.chmod(0o644)
        self.calls = []

    def fake_run(self, command, root, label, timeout=600, capture=False, show=False, extra_env=None):
        self.calls.append(command)
        if "config" in command:
            if "--format" in command:
                return b'{"services": {}}'
            return b""
        if "ps" in command:
            if "docker" in command and command[:2] == ["docker", "ps"]:
                return b"abcdef123456\n"
            return b"container-id\n"
        if "inspect" in command:
            return b"a" * 64 + b"|/sreda-test\n"
        if "up" in command:
            return b""
        if "logs" in command:
            return b""
        raise AssertionError(f"unexpected command: {command}")

    def test_failed_healthcheck_rolls_back_previous_release(self):
        calls = {"health": 0}

        def fake_health(*_args, **_kwargs):
            calls["health"] += 1
            if calls["health"] == 1:
                raise self.release.DeployError("simulated healthcheck failure")

        payload = archive()
        with patch.object(self.release, "run", side_effect=self.fake_run), \
                patch.object(self.release, "check_hooks"), \
                patch.object(self.release, "healthcheck", side_effect=fake_health), \
                patch.object(self.release, "grafana_hook"), \
                patch.object(self.release, "kuma_hook"), \
                patch.object(self.release.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(payload))):
            with self.assertRaisesRegex(self.release.DeployError, "simulated healthcheck failure"):
                self.release.deploy(self.root)
        self.assertEqual(calls["health"], 2)
        current = self.root / "current"
        self.assertEqual(current.resolve().name, "baseline")
        self.assertEqual(list((self.root / "releases").glob("release-*")), [])
        self.assertFalse((self.root / "state/pending.json").exists())
        up_directories = [
            command[command.index("--project-directory") + 1]
            for command in self.calls if "up" in command
        ]
        baseline_directory = str(self.root / "releases/baseline/deploy/observability")
        self.assertGreaterEqual(len(up_directories), 2)
        self.assertNotEqual(up_directories[0], baseline_directory)
        self.assertEqual(up_directories[-1], baseline_directory)

    def test_successful_deploy_switches_current_and_keeps_history(self):
        payload = archive()
        with patch.object(self.release, "run", side_effect=self.fake_run), \
                patch.object(self.release, "check_hooks"), \
                patch.object(self.release, "healthcheck"), \
                patch.object(self.release, "grafana_hook"), \
                patch.object(self.release, "kuma_hook"), \
                patch.object(self.release.sys, "stdin", SimpleNamespace(buffer=io.BytesIO(payload))):
            self.release.deploy(self.root)
        current = self.root / "current"
        self.assertTrue(current.is_symlink())
        release_name = current.resolve().name
        self.assertTrue(release_name.startswith("release-"))
        self.assertTrue((self.root / "releases" / release_name).is_dir())
        self.assertTrue((self.root / "state/previous.json").exists())


if __name__ == "__main__":
    unittest.main()
