#!/usr/bin/env python3
"""Verify an observability archive and apply a release from the local receiver."""

import argparse
from contextlib import contextmanager
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.error import URLError
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler


ROOT = Path("/srv/sreda/observability-cd")
HERE = Path(__file__).resolve().parent
STACKS = ("observability", "uptime-kuma")
REQUIRED = {
    "deploy/observability/docker-compose.yml",
    "deploy/observability/grafana-provisioning/alerting/rules.yml",
    "deploy/uptime-kuma/docker-compose.yml",
    "deploy/uptime-kuma/monitors.json",
}
ARCHIVE_LIMIT = 16 * 1024 * 1024
TAR_LIMIT = 64 * 1024 * 1024
ENTRY_LIMIT = 1024
INPUT_TIMEOUT = 120
HEALTH_TIMEOUT = 90
CHUNK_SIZE = 64 * 1024
COMPONENT = re.compile(r"[A-Za-z0-9._-]{1,128}")
PROJECT = re.compile(r"[a-z0-9][a-z0-9_-]*")
SHA256 = re.compile(r"[a-f0-9]{64}")


class DeployError(Exception):
    """Error that is safe to show in deployment logs."""


def fail(message):
    raise DeployError(message)


def log(message):
    print(f"observability: {message}", flush=True)


def interrupt(signum, _frame):
    fail(f"received signal {signum}")


def bounded_copy(source, destination, limit, label):
    total = 0
    while chunk := source.read(CHUNK_SIZE):
        total += len(chunk)
        if total > limit:
            fail(f"{label} exceeds the size limit")
        destination.write(chunk)
    if not total:
        fail(f"{label} is empty")


def checked_members(archive):
    entries = {}
    expanded = 0
    for member in archive:
        path = member.name
        parts = path.split("/")
        if len(entries) >= ENTRY_LIMIT:
            fail("too many archive entries")
        if (
            not all(COMPONENT.fullmatch(part) and part not in {".", ".."} for part in parts)
            or len(path) > 512
        ):
            fail("invalid archive path")
        if member.type not in {tarfile.DIRTYPE, tarfile.REGTYPE, tarfile.AREGTYPE} or member.issparse():
            fail("archive links and special files are forbidden")
        if path == "deploy":
            allowed = member.isdir()
        else:
            allowed = len(parts) >= 2 and parts[0] == "deploy" and parts[1] in STACKS
            if len(parts) == 2:
                allowed = allowed and member.isdir()
        if not allowed:
            fail("archive entry is outside the deployment directories")
        for index, part in enumerate(parts):
            folded = part.casefold()
            if folded == ".env" or folded.startswith(".env."):
                if (
                    part != ".env.example"
                    or index != len(parts) - 1
                    or not member.isfile()
                ):
                    fail("server environment files are forbidden in the archive")
        if path in entries:
            fail("duplicate archive entry")
        if member.size < 0 or (member.isdir() and member.size != 0):
            fail("invalid archive entry size")
        expanded += member.size
        if expanded > TAR_LIMIT:
            fail("expanded archive exceeds the size limit")
        entries[path] = member

    for path in entries:
        for parent in Path(path).parents:
            ancestor = entries.get(parent.as_posix())
            if ancestor is not None and not ancestor.isdir():
                fail("archive file collides with a directory")
    if any(path not in entries or not entries[path].isfile() for path in REQUIRED):
        fail("archive is missing required stack files")
    return entries


def extract_archive(source, target):
    # Apply limits to the full input stream, including tar headers and padding.
    with tempfile.TemporaryFile() as compressed, tempfile.TemporaryFile() as expanded:
        if hasattr(signal, "SIGALRM"):
            signal.signal(signal.SIGALRM, interrupt)
            signal.alarm(INPUT_TIMEOUT)
        try:
            bounded_copy(source, compressed, ARCHIVE_LIMIT, "compressed archive")
        finally:
            if hasattr(signal, "SIGALRM"):
                signal.alarm(0)
        compressed.seek(0)
        with gzip.GzipFile(fileobj=compressed) as archive:
            bounded_copy(archive, expanded, TAR_LIMIT, "expanded archive")
        expanded.seek(0)
        with tarfile.open(fileobj=expanded, mode="r:") as archive:
            entries = checked_members(archive)
            for path, member in entries.items():
                destination = target / path
                directory = destination if member.isdir() else destination.parent
                directory.mkdir(mode=0o755, parents=True, exist_ok=True)
                if member.isfile():
                    with archive.extractfile(member) as content, destination.open("xb") as file:
                        shutil.copyfileobj(content, file)
                    destination.chmod(0o644)
    # Docker services run under their own UIDs. Give extracted, non-secret
    # bind-mounted directories searchable modes and avoid trusting tar modes.
    for directory, _, _ in os.walk(target / "deploy"):
        Path(directory).chmod(0o755)
    log(f"archive accepted ({len(entries)} entries)")


def trusted_file(path):
    try:
        info = path.stat()
    except OSError:
        fail(f"required server file is missing: {path.name}")
    if (
        not path.is_absolute()
        or not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.geteuid()
        or info.st_mode & 0o022
    ):
        fail(f"server file must be owned by the receiver and protected against writes: {path.name}")
    return path


def trusted_secret(path):
    path = trusted_file(path)
    info = path.stat()
    if stat.S_IMODE(info.st_mode) & 0o077:
        fail(f"server secret file must be readable only by the receiver (0600): {path.name}")
    return path


def trusted_directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        fail(f"server directory must be owned by the receiver and protected against writes: {path.name}")
    return path


def env_value(path, key):
    value = None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as error:
        fail(f"cannot read server environment file ({error.strerror or type(error).__name__})")
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].lstrip()
        name, separator, raw = stripped.partition("=")
        if not separator or name.strip() != key:
            continue
        raw = raw.strip()
        if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in {"'", '"'}:
            raw = raw[1:-1]
        value = raw
    if not value:
        fail(f"{key} is missing from the server environment file")
    return value


def site_url_for(settings):
    env_file = settings["observability"].get("env_file")
    if not env_file:
        fail("observability requires an explicit server environment file")
    return env_value(Path(env_file), "SREDA_SITE_URL")


def load_settings(root):
    settings = json.loads(trusted_file(root / "shared/deploy.json").read_text(encoding="utf-8"))
    if not isinstance(settings, dict) or set(settings) - set(STACKS) or not settings.get("observability"):
        fail("deploy.json must configure observability and optionally uptime-kuma")

    for stack, config in settings.items():
        if config is None and stack == "uptime-kuma":
            continue
        if (
            not isinstance(config, dict)
            or set(config) - {"project", "profiles", "compose_sha256", "env_file", "overrides"}
            or not isinstance(config.get("project"), str)
            or not PROJECT.fullmatch(config["project"])
        ):
            fail(f"invalid project configuration for {stack}")
        profiles = config.get("profiles", [])
        if not isinstance(profiles, list) or not all(
            isinstance(profile, str) and COMPONENT.fullmatch(profile) for profile in profiles
        ):
            fail(f"invalid Compose profiles for {stack}")
        digests = config.get("compose_sha256")
        if not isinstance(digests, list) or not digests or not all(
            isinstance(digest, str) and SHA256.fullmatch(digest) for digest in digests
        ):
            fail(f"invalid Compose SHA256 allowlist for {stack}")
        env_file = config.get("env_file")
        if env_file is None and stack == "observability":
            fail("observability requires an explicit server environment file")
        if env_file is not None:
            if not isinstance(env_file, str):
                fail(f"invalid environment file for {stack}")
            trusted_secret(Path(env_file))
        overrides = config.get("overrides", [])
        if not isinstance(overrides, list) or not all(isinstance(item, str) for item in overrides):
            fail(f"invalid Compose overrides for {stack}")
        for override in overrides:
            trusted_file(Path(override))

    active = {stack: config for stack, config in settings.items() if config is not None}
    if len({config["project"] for config in active.values()}) != len(active):
        fail("the two Compose projects must have distinct names")
    return active


def subprocess_env(root):
    import pwd

    return {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": pwd.getpwuid(os.geteuid()).pw_dir,
        "LANG": "C.UTF-8",
        "SREDA_OBSERVABILITY_ROOT": str(root),
    }


def run(command, root, label, timeout=600, capture=False, show=False, extra_env=None):
    environment = subprocess_env(root)
    if extra_env:
        environment.update(extra_env)
    try:
        result = subprocess.run(
            command,
            cwd=root,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=None if show else (subprocess.PIPE if capture else subprocess.DEVNULL),
            stderr=None if show else subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        fail(f"{label} could not complete within its limits")
    if result.returncode:
        fail(f"{label} failed (exit {result.returncode})")
    return result.stdout


def compose_command(config, directory):
    config_path = directory / "docker-compose.yml"
    if not config_path.is_file():
        fail(f"missing Compose file for {directory.name}")
    digest = hashlib.sha256(config_path.read_bytes()).hexdigest()
    if digest not in config["compose_sha256"]:
        fail(f"Compose SHA256 not approved for {directory.name}: {digest}")
    command = [
        "docker", "compose",
        "--project-directory", str(directory),
        "--project-name", config["project"],
        "--env-file", config.get("env_file") or "/dev/null",
        "-f", str(config_path),
    ]
    for override in config.get("overrides", []):
        command.extend(["-f", override])
    for profile in config.get("profiles", []):
        command.extend(["--profile", profile])
    return command


def check_compose(root, settings, release):
    commands = {}
    for stack in STACKS:
        if stack not in settings:
            log(f"{stack} is not enrolled")
            continue
        directory = release / "deploy" / stack
        command = compose_command(settings[stack], directory)
        run([*command, "config", "--quiet"], root, f"{stack} Compose config")
        output = run(
            [*command, "config", "--format", "json"],
            root, f"{stack} Compose model", capture=True,
        )
        for service in json.loads(output).get("services", {}).values():
            for volume in service.get("volumes", []):
                if volume.get("type") == "bind":
                    source = Path(volume["source"])
                    if source.is_relative_to(directory) and not source.exists():
                        fail(f"missing bind source in {stack}: {source.relative_to(directory)}")
        commands[stack] = command
    return commands


def check_enrollment(root, commands):
    for stack, command in commands.items():
        service = "grafana" if stack == "observability" else "uptime-kuma"
        ids = run(
            [*command, "ps", "-a", "-q", service],
            root, f"{stack} Compose project discovery", timeout=30, capture=True,
        )
        if not ids.strip():
            fail(f"live {service} was not found in the configured project")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def healthy(url, *, grafana=False, allow_redirect=False):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        with opener.open(url, timeout=3) as response:
            if grafana:
                return json.loads(response.read(8192)).get("database") == "ok"
            return 200 <= response.status < 300
    except URLError as error:
        return allow_redirect and getattr(error, "code", 0) in {301, 302, 303, 307, 308}
    except (OSError, ValueError):
        return False


def container_ready(root, command, service, url):
    try:
        result = subprocess.run(
            [
                *command, "exec", "-T", service, "wget", "-q", "-O", "/dev/null", url,
            ],
            cwd=root,
            env=subprocess_env(root),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def healthcheck(settings, commands=None, root=ROOT):
    checks = [
        ("Grafana", lambda: healthy("http://127.0.0.1:3000/api/health", grafana=True)),
        ("Loki", lambda: healthy("http://127.0.0.1:3100/ready")),
    ]
    if "logs" in settings["observability"].get("profiles", []):
        if commands and "observability" in commands:
            checks.append(
                (
                    "Prometheus",
                    lambda command=commands["observability"]: container_ready(
                        root, command, "prometheus", "http://127.0.0.1:9090/-/ready",
                    ),
                )
            )
        else:
            checks.append(("Prometheus", lambda: healthy("http://127.0.0.1:9090/-/ready")))
    if "uptime-kuma" in settings:
        checks.append(("Uptime Kuma", lambda: healthy("http://127.0.0.1:3001/", allow_redirect=True)))
    deadline = time.monotonic() + HEALTH_TIMEOUT
    pending = checks
    while pending:
        pending = [item for item in pending if not item[1]()]
        if pending and time.monotonic() >= deadline:
            fail("healthcheck failed for " + ", ".join(item[0] for item in pending))
        if pending:
            time.sleep(2)
    log("container health checks passed")


def check_hooks(root, settings):
    trusted_directory(HERE)
    trusted_file(HERE / "observability_release.py")
    trusted_file(HERE / "check-grafana.py")
    trusted_file(HERE / "render-prometheus-config.py")
    trusted_file(HERE / "kuma-venv/bin/python")
    trusted_secret(root / "shared/grafana-read-token")
    if "uptime-kuma" in settings:
        trusted_file(HERE / "provision-uptime-kuma.sh")
        trusted_file(HERE / "sync-uptime-kuma.py")
        trusted_secret(root / "shared/kuma-sync.json")


def write_public_file(path, content):
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def prepare_server_configs(root, settings, release):
    overrides = trusted_directory(root / "shared/overrides")
    for name in ("alloy-config.alloy", "alloy-config.shared.alloy"):
        source = release / "deploy/observability" / name
        if source.is_file():
            destination = overrides / name
            content = source.read_bytes()
            if not destination.is_file() or destination.read_bytes() != content:
                write_public_file(destination, content)
            trusted_file(destination)
    if "logs" not in settings["observability"].get("profiles", []):
        return
    base = release / "deploy/observability/prometheus.yml"
    template = release / "deploy/observability/prometheus-external.yml.template"
    if not base.is_file() or not template.is_file():
        fail("release is missing Prometheus configuration or external probe template")
    output = overrides / "prometheus.yml"
    run(
        [
            str(HERE / "kuma-venv/bin/python"), "-I",
            str(HERE / "render-prometheus-config.py"),
            str(base), str(template), site_url_for(settings), str(output),
        ],
        root, "Prometheus configuration render", timeout=60,
    )
    trusted_file(output)


def check_grafana_logs(root, settings, command, since):
    if "observability" not in settings or command is None:
        return
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(since))
    output = run(
        [*command, "logs", "--since", stamp, "--no-color", "--tail", "500", "grafana"],
        root, "Grafana provisioning log check", timeout=30, capture=True,
    )
    text = output.decode("utf-8", "replace") if isinstance(output, bytes) else ""
    for line in text.splitlines():
        lowered = line.lower()
        if "provisioning" in lowered and (
            "level=error" in lowered or "failed to provision" in lowered
        ):
            fail("Grafana reported a provisioning error after deployment")


def grafana_hook(root, settings, release):
    command = [
        str(HERE / "kuma-venv/bin/python"), "-I", str(HERE / "check-grafana.py"),
        str(release / "deploy/observability"),
    ]
    if "logs" in settings["observability"].get("profiles", []):
        command.append("--require-external-probe")
    run(command, root, "Grafana provisioning verification", timeout=105, show=True)


def kuma_hook(root, settings, release):
    if "uptime-kuma" in settings:
        run(
            ["bash", str(HERE / "provision-uptime-kuma.sh"), "--apply",
             str(release / "deploy/uptime-kuma/monitors.json")],
            root, "Uptime Kuma synchronization", timeout=180, show=True,
            extra_env={"SREDA_SITE_URL": site_url_for(settings)},
        )


def refresh_container_links(root):
    link_dir = root / "shared/overrides/container-logs"
    if not link_dir.exists():
        link_dir.mkdir(mode=0o755, parents=True)
        os.chmod(link_dir, 0o755)
    link_dir = trusted_directory(link_dir)
    ids = run(
        ["docker", "ps", "-q", "--filter", "name=sreda-"],
        root, "container discovery for logs", timeout=30, capture=True,
    ).decode("ascii", "strict").split()
    links = []
    for short_id in ids:
        if not re.fullmatch(r"[0-9a-f]{12,64}", short_id):
            fail("unexpected Docker container id")
        info = run(
            ["docker", "inspect", "-f", "{{.Id}}|{{.Name}}", short_id],
            root, "container inspection for logs", timeout=30, capture=True,
        ).decode("utf-8", "strict").strip()
        full_id, separator, raw_name = info.partition("|")
        name = raw_name.lstrip("/").replace(":", "_")
        if (
            not separator
            or not re.fullmatch(r"[0-9a-f]{64}", full_id)
            or not COMPONENT.fullmatch(name)
        ):
            fail("unexpected Docker container metadata for logs")
        links.append((name, full_id))
    for entry in link_dir.iterdir():
        if entry.is_symlink() or entry.is_file():
            entry.unlink()
    for name, full_id in links:
        os.symlink(
            f"/var/lib/docker/containers/{full_id}/{full_id}-json.log",
            link_dir / f"{name}.log",
        )


def apply_compose(root, settings, commands):
    for stack, command in commands.items():
        run([*command, "up", "-d", "--remove-orphans", "--no-build"], root, f"{stack} Compose up")
    if "observability" in commands:
        refresh_container_links(root)
        # Effective Prometheus and Alloy configs are mounted from stable server
        # paths; recreate these containers so atomically replaced files are remounted.
        services = ["alloy"]
        if "logs" in settings["observability"].get("profiles", []):
            services.append("prometheus")
        run(
            [
                *commands["observability"], "up", "-d", "--no-build",
                "--force-recreate", "--no-deps", *services,
            ],
            root, "observability mounted config apply",
        )


def check_running(root, settings, commands):
    required = {"observability": ["grafana", "loki", "alloy"]}
    if "logs" in settings["observability"].get("profiles", []):
        required["observability"].append("prometheus")
    if "uptime-kuma" in commands:
        required["uptime-kuma"] = ["uptime-kuma"]
    for stack, services in required.items():
        if stack not in commands:
            continue
        for service in services:
            output = run(
                [*commands[stack], "ps", "--status", "running", "-q", service],
                root, f"{stack} container state check", timeout=30, capture=True,
            )
            if not output.strip():
                fail(f"{service} container is not running")


def switch_current(root, release):
    with tempfile.TemporaryDirectory(prefix=".switch-", dir=root) as work:
        link = Path(work) / "current"
        link.symlink_to(release, target_is_directory=True)
        link.replace(root / "current")


def write_state(path, data):
    with tempfile.TemporaryDirectory(prefix=".write-", dir=path.parent) as work:
        staged = Path(work) / path.name
        staged.write_text(json.dumps(data) + "\n", encoding="utf-8")
        staged.replace(path)


def release_path(root, name):
    if not isinstance(name, str) or not COMPONENT.fullmatch(name) or name in {".", ".."}:
        fail("invalid release state")
    return trusted_directory(root / "releases" / name)


def current_release(root):
    current = root / "current"
    if not current.is_symlink() or current.resolve().parent != root / "releases":
        fail("current must point to an enrolled baseline inside releases/")
    return release_path(root, current.resolve().name)


def file_inventory(directory):
    return {
        file.relative_to(directory).as_posix(): hashlib.sha256(file.read_bytes()).hexdigest()
        for file in directory.rglob("*")
        if file.is_file()
    }


def describe_changes(before, after):
    changed = sorted(
        path for path in set(before) | set(after)
        if before.get(path) != after.get(path)
    )
    actions = []
    for path in changed:
        stack, _, relative = path.partition("/")
        if stack == "observability":
            if relative.startswith("grafana-provisioning/"):
                action = "recreate Grafana and verify provisioning"
            elif relative.startswith("telegram/"):
                action = "recreate Grafana and verify contact points"
            elif relative.startswith("grafana-dashboards/"):
                action = "reload Grafana dashboards and verify availability"
            elif relative == "prometheus.yml":
                action = "apply Prometheus config with sreda-external probe"
            elif relative == "loki-config.yml":
                action = "reapply Loki config and check readiness"
            elif relative.startswith("alloy-config"):
                action = "reapply Alloy config"
            elif relative == "blackbox.yml":
                action = "reapply blackbox-exporter config"
            elif relative == "docker-compose.yml":
                action = "reapply allowed Compose configuration"
            else:
                action = "reapply observability release files"
        elif stack == "uptime-kuma":
            if relative == "monitors.json":
                action = "synchronize Uptime Kuma monitors"
            elif relative == "docker-compose.yml":
                action = "reapply allowed Compose configuration"
            else:
                action = "reapply uptime-kuma release files"
        else:
            action = "reapply release files"
        if action not in actions:
            actions.append(action)
    return changed, actions


def rollback(root, settings, release, commands, *, sync_monitors=False):
    log(f"restoring {release.name}")
    prepare_server_configs(root, settings, release)
    started = time.time()
    apply_compose(root, settings, commands)
    healthcheck(settings, commands, root=root)
    check_running(root, settings, commands)
    grafana_hook(root, settings, release)
    check_grafana_logs(root, settings, commands.get("observability"), started)
    if sync_monitors:
        kuma_hook(root, settings, release)
    switch_current(root, release)
    log("rollback health checks passed")


def prune(root, current, previous):
    releases = root / "releases"
    older = sorted(
        (path for path in releases.glob("release-*") if path.is_dir() and not path.is_symlink()),
        key=lambda path: path.stat().st_mtime_ns,
        reverse=True,
    )
    keep = {current, previous}
    keep.update(path for path in older if path not in keep and len(keep) < 3)
    for path in older:
        if path not in keep:
            shutil.rmtree(path)


@contextmanager
def locked(state):
    import fcntl

    with (state / "deploy.lock").open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            fail("another deployment is already running")
        yield


def deploy(root, *, dry_run=False, manual_rollback=False):
    trusted_directory(root)
    trusted_directory(root / "shared")
    releases = trusted_directory(root / "releases")
    state = trusted_directory(root / "state")
    settings = load_settings(root)
    pending = state / "pending.json"
    previous_marker = state / "previous.json"

    with locked(state):
        previous = current_release(root)
        if manual_rollback:
            check_hooks(root, settings)
            journal = pending if pending.exists() else previous_marker
            rollback_name = json.loads(trusted_file(journal).read_text(encoding="utf-8"))["previous"]
            target = release_path(root, rollback_name)
            commands = check_compose(root, settings, target)
            if not pending.exists():
                write_state(pending, {"previous": target.name, "candidate": previous.name})
            rollback(root, settings, target, commands, sync_monitors=True)
            pending.unlink()
            if previous_marker.exists():
                previous_marker.unlink()
            return
        if pending.exists():
            fail("previous deployment was interrupted, run the local --rollback command first")

        with tempfile.TemporaryDirectory(prefix=".candidate-", dir=releases) as work:
            candidate = Path(work)
            extract_archive(sys.stdin.buffer, candidate)
            check_compose(root, settings, candidate)
            if dry_run:
                log("dry-run passed, running containers and current release were untouched")
                return

            check_hooks(root, settings)
            previous_commands = check_compose(root, settings, previous)
            check_enrollment(root, previous_commands)
            previous_inventory = file_inventory(previous / "deploy")
            candidate_inventory = file_inventory(candidate / "deploy")
            if previous_marker.exists() and candidate_inventory == previous_inventory:
                healthcheck(settings, previous_commands, root=root)
                grafana_hook(root, settings, previous)
                kuma_hook(root, settings, previous)
                log("configuration already applied")
                return
            changed, actions = describe_changes(previous_inventory, candidate_inventory)
            if changed:
                log(f"changed files: {len(changed)}; actions: " + "; ".join(actions))

            release = releases / f"release-{time.time_ns()}"
            candidate.rename(release)
            commands = check_compose(root, settings, release)
            write_state(pending, {"previous": previous.name, "candidate": release.name})
            kuma_synced = False
            try:
                switch_current(root, release)
                prepare_server_configs(root, settings, release)
                started = time.time()
                apply_compose(root, settings, commands)
                healthcheck(settings, commands, root=root)
                check_running(root, settings, commands)
                grafana_hook(root, settings, release)
                check_grafana_logs(root, settings, commands.get("observability"), started)
                kuma_hook(root, settings, release)
                kuma_synced = True
                write_state(previous_marker, {"previous": previous.name})
                pending.unlink()
            except BaseException:
                try:
                    rollback(
                        root, settings, previous, previous_commands,
                        sync_monitors=kuma_synced,
                    )
                except Exception:
                    log("rollback failed, recover with the local --rollback command")
                    raise
                pending.unlink()
                shutil.rmtree(release)
                raise
            try:
                prune(root, release, previous)
            except OSError:
                log("unable to prune old releases")
            log(f"deployed {release.name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-archive", action="store_true", help="offline archive validation from stdin")
    mode.add_argument("--dry-run", action="store_true", help="validate staged Compose on the authorized host")
    mode.add_argument("--rollback", action="store_true", help="restore the previous release as the host administrator")
    parser.add_argument("--root", type=Path, default=ROOT)
    args = parser.parse_args()
    try:
        if args.check_archive:
            with tempfile.TemporaryDirectory(prefix="observability-archive-") as work:
                extract_archive(sys.stdin.buffer, Path(work))
        else:
            signal.signal(signal.SIGTERM, interrupt)
            os.umask(0o077)
            deploy(args.root.resolve(), dry_run=args.dry_run, manual_rollback=args.rollback)
    except DeployError as error:
        print(f"observability: {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, tarfile.TarError, EOFError, KeyError) as error:
        # A YAML, Docker, or settings error can contain interpolated secrets.
        print(f"observability: invalid input or filesystem error ({type(error).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
