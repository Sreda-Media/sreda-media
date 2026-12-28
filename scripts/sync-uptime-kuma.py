#!/usr/bin/env python3
"""Synchronize declared HTTP monitors with an Uptime Kuma instance.

The script talks to the same Socket.IO interface as the Kuma v1 web client.
It never writes to the SQLite database directly.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import stat
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

LEGACY_DOMAIN = "sr3da.ru"
DEFAULT_INTERVAL = 60
MIN_INTERVAL = 30
DEFAULT_ROOT = Path("/srv/sreda/observability-cd")
MONITOR_FIELDS = (
    "name",
    "type",
    "url",
    "interval",
    "timeout",
    "accepted_statuscodes",
    "notificationIDList",
    "active",
)
MONITOR_DEFAULTS = {
    "type": "http",
    "name": "",
    "parent": None,
    "url": "https://",
    "method": "GET",
    "interval": 60,
    "retryInterval": 60,
    "resendInterval": 0,
    "maxretries": 0,
    "timeout": 48,
    "notificationIDList": {},
    "ignoreTls": False,
    "upsideDown": False,
    "packetSize": 56,
    "expiryNotification": False,
    "maxredirects": 10,
    "accepted_statuscodes": ["200-299"],
    "dns_resolve_type": "A",
    "dns_resolve_server": "1.1.1.1",
    "docker_container": "",
    "docker_host": None,
    "proxyId": None,
    "mqttUsername": "",
    "mqttPassword": "",
    "mqttTopic": "",
    "mqttSuccessMessage": "",
    "authMethod": None,
    "oauth_auth_method": "client_secret_basic",
    "httpBodyEncoding": "json",
    "kafkaProducerBrokers": [],
    "kafkaProducerSaslOptions": {"mechanism": "None"},
    "kafkaProducerSsl": False,
    "kafkaProducerAllowAutoTopicCreation": False,
    "gamedigGivenPortOnly": True,
}


class SyncError(Exception):
    """Error whose message is safe to expose in deployment logs."""


class KumaError(SyncError):
    """Uptime Kuma rejected an operation."""


def fail(message: str) -> None:
    raise SyncError(message)


def reject(message: str) -> None:
    raise KumaError(message)


def _int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def validate_declaration(data: object) -> dict:
    if not isinstance(data, dict):
        fail("monitors declaration must be a JSON object")
    unknown = set(data) - {"notification", "interval_seconds", "monitors"}
    if unknown:
        fail("monitors declaration has unknown keys: " + ", ".join(sorted(unknown)))
    notification = data.get("notification")
    if not isinstance(notification, str) or not notification.strip():
        fail("monitors declaration requires a notification name")
    if any(ord(char) < 32 for char in notification):
        fail("notification name contains control characters")
    default_interval = data.get("interval_seconds", DEFAULT_INTERVAL)
    if not _int(default_interval) or default_interval < MIN_INTERVAL:
        fail("interval_seconds must be an integer of at least 30 seconds")
    raw_monitors = data.get("monitors")
    if not isinstance(raw_monitors, list) or not raw_monitors:
        fail("monitors declaration requires a non-empty monitors list")
    allowed = {"name", "type", "url", "expected_status", "timeout", "interval_seconds"}
    names = set()
    monitors = []
    for item in raw_monitors:
        if not isinstance(item, dict):
            fail("every monitor must be a JSON object")
        extra = set(item) - allowed
        if extra:
            fail("monitor has unknown keys: " + ", ".join(sorted(extra)))
        name = item.get("name")
        if not isinstance(name, str) or not name.strip() or len(name) > 128:
            fail("monitor name must be a non-empty string up to 128 characters")
        if any(ord(char) < 32 for char in name):
            fail(f"monitor name contains control characters: {name!r}")
        if name in names:
            fail(f"duplicate monitor name in declaration: {name}")
        names.add(name)
        if item.get("type") != "http":
            fail(f"monitor {name}: only http monitors are supported")
        url = item.get("url")
        if not isinstance(url, str) or not url.strip() or any(ord(char) < 32 for char in url):
            fail(f"monitor {name}: url must be a non-empty string")
        expected = item.get("expected_status")
        if not _int(expected) or not 100 <= expected <= 599:
            fail(f"monitor {name}: expected_status must be an HTTP status code")
        interval = item.get("interval_seconds", default_interval)
        if not _int(interval) or interval < MIN_INTERVAL:
            fail(f"monitor {name}: interval_seconds must be an integer of at least 30")
        timeout = item.get("timeout")
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
            fail(f"monitor {name}: timeout must be a positive number of seconds")
        monitors.append(
            {
                "name": name,
                "type": "http",
                "url": url.strip(),
                "expected_status": expected,
                "timeout": timeout,
                "interval_seconds": interval,
            }
        )
    return {
        "notification": notification,
        "interval_seconds": default_interval,
        "monitors": monitors,
    }


def load_declaration(path: Path) -> dict:
    try:
        return validate_declaration(json.loads(path.read_text(encoding="utf-8")))
    except OSError as error:
        fail(f"cannot read monitors declaration: {error.strerror or type(error).__name__}")
    except json.JSONDecodeError:
        fail("monitors declaration is not valid JSON")


def resolve_site_url(site_url: str) -> str:
    if not isinstance(site_url, str) or not site_url.strip():
        fail("SREDA_SITE_URL is not configured")
    value = site_url.strip()
    if any(ord(char) < 32 for char in value):
        fail("SREDA_SITE_URL contains control characters")
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname:
        fail("SREDA_SITE_URL must be an absolute https URL")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        fail("SREDA_SITE_URL must not contain credentials, query or fragment")
    if parsed.path not in {"", "/"}:
        fail("SREDA_SITE_URL must be an origin without a path")
    hostname = parsed.hostname.rstrip(".").lower()
    if LEGACY_DOMAIN in hostname or hostname == "cms.sr3da.ru" or LEGACY_DOMAIN in value.lower():
        fail("SREDA_SITE_URL must not use the retired sr3da.ru domain")
    return f"https://{parsed.netloc.lower()}"


def render_monitors(declaration: dict, site_url: str) -> list[dict]:
    resolved_site = resolve_site_url(site_url)
    result = []
    for monitor in declaration["monitors"]:
        url = monitor["url"].replace("${SREDA_SITE_URL}", resolved_site)
        if "${" in url or "}" in url:
            fail(f"monitor {monitor['name']}: unresolved variable in url")
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            fail(f"monitor {monitor['name']}: url must be absolute")
        if LEGACY_DOMAIN in url.lower():
            fail(f"monitor {monitor['name']}: retired sr3da.ru domain is forbidden")
        result.append(
            {
                "name": monitor["name"],
                "type": monitor["type"],
                "url": url,
                "interval": monitor["interval_seconds"],
                "timeout": monitor["timeout"],
                "accepted_statuscodes": [str(monitor["expected_status"])],
            }
        )
    return result


def notification_id_for(notifications: object, name: str) -> int:
    if not isinstance(notifications, list):
        fail("Uptime Kuma did not return a notification list")
    matches = [
        item for item in notifications
        if isinstance(item, dict) and item.get("name") == name
    ]
    if not matches:
        fail(f"notification {name!r} is not configured in Uptime Kuma")
    if len(matches) > 1:
        fail(f"notification name {name!r} is ambiguous in Uptime Kuma")
    item = matches[0]
    notification_id = item.get("id")
    if isinstance(notification_id, str) and notification_id.isdigit():
        notification_id = int(notification_id)
    if not _int(notification_id):
        fail(f"notification {name!r} has no usable id")
    config = item.get("config")
    if isinstance(config, str):
        try:
            config = json.loads(config)
        except json.JSONDecodeError:
            fail(f"notification {name!r} has an unreadable config")
    if not isinstance(config, dict) or config.get("type") != "telegram":
        fail(f"notification {name!r} must be a Telegram notification")
    return notification_id


def normalize_notifications(value: object) -> dict:
    if not isinstance(value, dict):
        return {}
    return {str(key): True for key, enabled in value.items() if enabled}


def managed_snapshot(monitor: dict) -> dict:
    return {
        "name": monitor.get("name"),
        "type": monitor.get("type"),
        "url": monitor.get("url"),
        "interval": monitor.get("interval"),
        "timeout": monitor.get("timeout"),
        "accepted_statuscodes": list(monitor.get("accepted_statuscodes") or []),
        "notificationIDList": normalize_notifications(monitor.get("notificationIDList")),
        "active": bool(monitor.get("active")),
    }


def desired_managed(desired: dict, notification_id: int) -> dict:
    return {
        "name": desired["name"],
        "type": desired["type"],
        "url": desired["url"],
        "interval": desired["interval"],
        "timeout": desired["timeout"],
        "accepted_statuscodes": list(desired["accepted_statuscodes"]),
        "notificationIDList": {str(notification_id): True},
        "active": True,
    }


def apply_managed(payload: dict, managed: dict) -> dict:
    updated = copy.deepcopy(payload)
    for key in ("name", "type", "url", "interval", "timeout", "accepted_statuscodes"):
        updated[key] = managed[key]
    updated["notificationIDList"] = dict(managed["notificationIDList"])
    return updated


def differences(current: dict, desired: dict) -> list[str]:
    return [field for field in MONITOR_FIELDS if current.get(field) != desired.get(field)]


def load_state(path: Path) -> dict:
    if not path.exists():
        return {"version": 1, "monitors": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        fail("Uptime Kuma synchronization state is unreadable")
    if not isinstance(data, dict) or not isinstance(data.get("monitors", {}), dict):
        fail("Uptime Kuma synchronization state has an invalid format")
    monitors = {}
    for name, entry in data.get("monitors", {}).items():
        if not isinstance(name, str):
            fail("Uptime Kuma synchronization state has an invalid name")
        monitor_id = entry.get("id") if isinstance(entry, dict) else entry
        if not _int(monitor_id):
            fail(f"Uptime Kuma synchronization state has an invalid id for {name!r}")
        monitors[name] = {"id": monitor_id}
    return {"version": 1, "monitors": monitors}


def write_json(path: Path, data: dict, *, secret: bool = True) -> None:
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
                handle.write("\n")
            os.chmod(temporary, 0o600 if secret else 0o644)
            os.replace(temporary, path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
    except OSError as error:
        fail(f"cannot write synchronization file {path.name}: {error.strerror or type(error).__name__}")


def load_config(path: Path) -> dict:
    try:
        info = path.stat()
        raw = path.read_text(encoding="utf-8")
    except OSError as error:
        fail(f"cannot read Kuma sync config {path.name}: {error.strerror or type(error).__name__}")
    if os.name == "posix" and stat.S_IMODE(info.st_mode) & 0o077:
        fail(f"Kuma sync config {path.name} must not be readable by other users (use 0600)")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        fail(f"Kuma sync config {path.name} is not valid JSON")
    if not isinstance(data, dict):
        fail("Kuma sync config must be a JSON object")
    unknown = set(data) - {
        "url", "token", "username", "password", "twofa_token", "site_url", "timeout_seconds",
    }
    if unknown:
        fail("Kuma sync config has unknown keys: " + ", ".join(sorted(unknown)))
    url = str(data.get("url", "http://127.0.0.1:3001")).rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or parsed.hostname not in {"127.0.0.1", "::1", "localhost"}:
        fail("Kuma sync url must point to the local Kuma instance")
    if parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
        fail("Kuma sync url must be a loopback origin")
    timeout = data.get("timeout_seconds", 15)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        fail("timeout_seconds must be a positive number")
    token = data.get("token")
    username = data.get("username")
    password = data.get("password")
    if token is not None:
        if not isinstance(token, str) or not token.strip():
            fail("Kuma sync token must be a non-empty string")
    else:
        if not isinstance(username, str) or not username.strip():
            fail("Kuma sync config requires token or username and password")
        if not isinstance(password, str) or not password:
            fail("Kuma sync config requires token or username and password")
    twofa = data.get("twofa_token")
    if twofa is not None and not isinstance(twofa, str):
        fail("twofa_token must be a string")
    site_url = data.get("site_url")
    if site_url is not None and not isinstance(site_url, str):
        fail("site_url must be a string")
    return {
        "url": url,
        "token": token,
        "username": username,
        "password": password,
        "twofa_token": twofa,
        "site_url": site_url,
        "timeout_seconds": float(timeout),
    }


class KumaClient:
    """Small synchronous Socket.IO client for the Kuma v1 web interface."""

    def __init__(self, url: str, timeout: float = 15.0):
        self.url = url
        self.timeout = timeout
        self.sio = None
        self._session = None
        self._monitors = None
        self._notifications = None
        self._monitor_event = threading.Event()
        self._notification_event = threading.Event()

    def connect(self) -> None:
        try:
            import requests
            import socketio
        except ImportError:
            fail("python-socketio and requests are required for Kuma synchronization")
        self._session = requests.Session()
        self._session.trust_env = False
        self.sio = socketio.Client(
            reconnection=False,
            logger=False,
            engineio_logger=False,
            http_session=self._session,
            request_timeout=self.timeout,
            handle_sigint=False,
        )

        @self.sio.on("monitorList")
        def _monitor_list(data):
            self._monitors = data
            self._monitor_event.set()

        @self.sio.on("notificationList")
        def _notification_list(data):
            self._notifications = data
            self._notification_event.set()

        try:
            self.sio.connect(
                self.url,
                transports=["polling"],
                wait_timeout=self.timeout,
            )
        except Exception as error:
            fail(f"cannot connect to Uptime Kuma ({type(error).__name__})")

    def login(self, config: dict) -> None:
        try:
            if config.get("token"):
                response = self.sio.call("loginByToken", config["token"], timeout=self.timeout)
            else:
                payload = {
                    "username": config["username"],
                    "password": config["password"],
                    "token": config.get("twofa_token") or "",
                }
                response = self.sio.call("login", payload, timeout=self.timeout)
        except Exception as error:
            fail(f"Uptime Kuma authentication failed ({type(error).__name__})")
        if not isinstance(response, dict) or response.get("ok") is not True:
            message = response.get("msg") if isinstance(response, dict) else None
            fail(f"Uptime Kuma authentication rejected: {message or 'unknown error'}")
        if not self._monitor_event.wait(self.timeout):
            fail("Uptime Kuma did not return the monitor list after login")
        if not self._notification_event.wait(self.timeout):
            fail("Uptime Kuma did not return the notification list after login")

    def close(self) -> None:
        try:
            if self.sio is not None and self.sio.connected:
                self.sio.disconnect()
        except Exception:
            pass
        if self._session is not None:
            try:
                self._session.close()
            except Exception:
                pass

    def notifications(self):
        return self._notifications

    def monitors(self) -> dict:
        return self._monitors

    def refresh_monitors(self) -> dict:
        self._monitor_event.clear()
        try:
            response = self.sio.call("getMonitorList", timeout=self.timeout)
        except Exception as error:
            fail(f"cannot refresh Uptime Kuma monitors ({type(error).__name__})")
        if not isinstance(response, dict) or response.get("ok") is not True:
            fail("Uptime Kuma rejected monitor list request")
        if not self._monitor_event.wait(self.timeout):
            fail("Uptime Kuma did not return the refreshed monitor list")
        return self._monitors

    def _call(self, event: str, data, operation: str):
        try:
            response = self.sio.call(event, data, timeout=self.timeout)
        except Exception as error:
            reject(f"Uptime Kuma {operation} failed ({type(error).__name__})")
        if not isinstance(response, dict) or response.get("ok") is not True:
            message = response.get("msg") if isinstance(response, dict) else None
            reject(f"Uptime Kuma {operation} rejected: {message or 'unknown error'}")
        return response

    def get_monitor(self, monitor_id: int) -> dict:
        response = self._call("getMonitor", monitor_id, "monitor lookup")
        monitor = response.get("monitor")
        if not isinstance(monitor, dict):
            reject(f"Uptime Kuma returned no monitor for id {monitor_id}")
        return monitor

    def add_monitor(self, payload: dict) -> int:
        response = self._call("add", payload, "monitor creation")
        monitor_id = response.get("monitorID")
        if not _int(monitor_id):
            reject("Uptime Kuma returned no id for the created monitor")
        return monitor_id

    def edit_monitor(self, payload: dict) -> None:
        self._call("editMonitor", payload, "monitor update")

    def resume_monitor(self, monitor_id: int) -> None:
        self._call("resumeMonitor", monitor_id, "monitor resume")

    def pause_monitor(self, monitor_id: int) -> None:
        self._call("pauseMonitor", monitor_id, "monitor pause")


def _live_by_id(monitors: object) -> dict[int, dict]:
    if not isinstance(monitors, dict):
        fail("Uptime Kuma returned an invalid monitor list")
    result = {}
    for key, monitor in monitors.items():
        if not isinstance(monitor, dict):
            fail("Uptime Kuma returned an invalid monitor entry")
        raw_id = monitor.get("id", key)
        if isinstance(raw_id, str) and raw_id.isdigit():
            raw_id = int(raw_id)
        if not _int(raw_id):
            fail("Uptime Kuma returned a monitor without a numeric id")
        result[raw_id] = monitor
    return result


def build_plan(
    desired_monitors: list[dict],
    notification_id: int,
    live: dict[int, dict],
    state: dict,
) -> tuple[list[dict], dict[str, int]]:
    state_monitors = state.get("monitors", {})
    state_ids = {}
    for name, entry in state_monitors.items():
        monitor_id = entry["id"]
        if monitor_id in state_ids.values():
            fail("Uptime Kuma state maps multiple names to one monitor id")
        state_ids[name] = monitor_id

    matched: dict[str, int] = {}
    claimed: set[int] = set()
    for item in desired_monitors:
        name = item["name"]
        target = None
        saved_id = state_ids.get(name)
        if saved_id is not None and saved_id in live and saved_id not in claimed:
            target = saved_id
        else:
            by_name = [
                monitor_id for monitor_id, monitor in live.items()
                if monitor.get("name") == name and monitor_id not in claimed
            ]
            if len(by_name) > 1:
                fail(f"ambiguous matching: multiple Uptime Kuma monitors are named {name!r}")
            if by_name:
                target = by_name[0]
        if target is not None:
            if target in claimed:
                fail(f"ambiguous Uptime Kuma monitor matching for {name!r}")
            matched[name] = target
            claimed.add(target)

    for item in desired_monitors:
        name = item["name"]
        target = matched.get(name)
        if target is None:
            continue
        other_same_name = [
            monitor_id for monitor_id, monitor in live.items()
            if monitor.get("name") == name and monitor_id != target
        ]
        if other_same_name:
            fail(f"renaming monitor {target} to {name!r} conflicts with another monitor")

    plan = []
    for item in desired_monitors:
        name = item["name"]
        desired = desired_managed(item, notification_id)
        if name not in matched:
            payload = dict(MONITOR_DEFAULTS)
            payload["notificationIDList"] = {}
            payload["accepted_statuscodes"] = []
            payload["kafkaProducerBrokers"] = []
            payload["kafkaProducerSaslOptions"] = {"mechanism": "None"}
            payload = apply_managed(payload, desired)
            plan.append(
                {
                    "kind": "create",
                    "name": name,
                    "desired": desired,
                    "payload": payload,
                    "previous": None,
                }
            )
            continue
        monitor_id = matched[name]
        current_monitor = live[monitor_id]
        previous = managed_snapshot(current_monitor)
        current = dict(previous)
        changes = differences(current, desired)
        if changes:
            payload = apply_managed(current_monitor, desired)
            payload["id"] = monitor_id
            plan.append(
                {
                    "kind": "update",
                    "name": name,
                    "id": monitor_id,
                    "desired": desired,
                    "payload": payload,
                    "previous": previous,
                    "changes": changes,
                    "resume": not previous["active"],
                }
            )
        elif not previous["active"]:
            plan.append(
                {
                    "kind": "resume",
                    "name": name,
                    "id": monitor_id,
                    "desired": desired,
                    "previous": previous,
                }
            )
        else:
            plan.append(
                {
                    "kind": "unchanged",
                    "name": name,
                    "id": monitor_id,
                    "desired": desired,
                    "previous": previous,
                }
            )
    return plan, matched


def _print_plan(plan: list[dict], log) -> None:
    for action in plan:
        if action["kind"] == "create":
            log(f"plan: create {action['name']}")
        elif action["kind"] == "update":
            log(f"plan: update {action['name']} ({', '.join(action['changes'])})")
        elif action["kind"] == "resume":
            log(f"plan: resume {action['name']}")
        else:
            log(f"plan: unchanged {action['name']}")


def _verify(client: KumaClient, desired_monitors: list[dict], notification_id: int, mapping: dict[str, int]) -> None:
    live = _live_by_id(client.refresh_monitors())
    for item in desired_monitors:
        name = item["name"]
        monitor_id = mapping.get(name)
        if monitor_id is None or monitor_id not in live:
            fail(f"verification failed: monitor {name!r} is missing after synchronization")
        monitor = live[monitor_id]
        expected = desired_managed(item, notification_id)
        actual = managed_snapshot(monitor)
        changed = differences(actual, expected)
        if changed:
            fail(f"verification failed for {name!r}: " + ", ".join(changed))
        same_name = [mid for mid, entry in live.items() if entry.get("name") == name]
        if same_name != [monitor_id]:
            fail(f"verification failed: monitor name {name!r} is not unique")
    for item in desired_monitors:
        monitor_id = mapping.get(item["name"])
        client.get_monitor(monitor_id)


def synchronize(
    client: KumaClient,
    declaration: dict,
    site_url: str,
    state_path: Path,
    journal_path: Path,
    failures_path: Path,
    *,
    dry_run: bool,
    log=print,
) -> None:
    desired_monitors = render_monitors(declaration, site_url)
    notifications = client.notifications()
    notification_name = declaration["notification"]
    notification_id = notification_id_for(notifications, notification_name)
    live = _live_by_id(client.refresh_monitors())
    state = load_state(state_path)
    plan, matched = build_plan(desired_monitors, notification_id, live, state)
    _print_plan(plan, log)
    log(
        f"notification {notification_name!r} (id {notification_id}) will be attached "
        "to managed monitors"
    )
    if dry_run:
        log("dry run: no changes were written to Uptime Kuma")
        return

    mapping = dict(matched)
    merged_state = {
        "version": 1,
        "monitors": {
            name: {"id": entry["id"]}
            for name, entry in state.get("monitors", {}).items()
        },
    }
    for name, monitor_id in mapping.items():
        merged_state["monitors"][name] = {"id": monitor_id}

    pre_run_ids = set(live)
    operations: list[dict] = []
    journal = {
        "status": "running",
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "operations": operations,
    }
    started_mutation = False

    def persist_journal() -> None:
        write_json(journal_path, journal)

    def save_mapping() -> None:
        state_payload = copy.deepcopy(merged_state)
        state_payload["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        write_json(state_path, state_payload)

    def record_attempt(entry: dict) -> dict:
        nonlocal started_mutation
        started_mutation = True
        operations.append(entry)
        persist_journal()
        return entry

    try:
        for action in plan:
            kind = action["kind"]
            if kind in {"unchanged"}:
                continue
            if kind == "create":
                operation = record_attempt(
                    {
                        "action": "create",
                        "name": action["name"],
                        "id": None,
                        "status": "attempted",
                    }
                )
                monitor_id = client.add_monitor(action["payload"])
                operation["id"] = monitor_id
                operation["status"] = "applied"
                mapping[action["name"]] = monitor_id
                merged_state["monitors"][action["name"]] = {"id": monitor_id}
                persist_journal()
                log(f"created {action['name']} (id {monitor_id})")
            elif kind == "update":
                operation = record_attempt(
                    {
                        "action": "update",
                        "name": action["name"],
                        "id": action["id"],
                        "previous": action["previous"],
                        "status": "attempted",
                    }
                )
                client.edit_monitor(action["payload"])
                if action.get("resume"):
                    client.resume_monitor(action["id"])
                operation["status"] = "applied"
                persist_journal()
                log(f"updated {action['name']} (id {action['id']})")
            elif kind == "resume":
                operation = record_attempt(
                    {
                        "action": "resume",
                        "name": action["name"],
                        "id": action["id"],
                        "previous": action["previous"],
                        "status": "attempted",
                    }
                )
                client.resume_monitor(action["id"])
                operation["status"] = "applied"
                persist_journal()
                log(f"resumed {action['name']} (id {action['id']})")

        _verify(client, desired_monitors, notification_id, mapping)
        save_mapping()
        if journal_path.exists():
            try:
                journal_path.unlink()
            except OSError:
                fail("cannot remove completed synchronization journal")
        log("monitors verified and synchronization state saved")
    except BaseException as caught:
        reason = str(caught) if isinstance(caught, (SyncError, KumaError)) else type(caught).__name__
        if not started_mutation:
            raise SyncError(reason) from caught
        log(f"failure: {reason}; rolling back applied operations")
        rollback_failures = []
        try:
            refreshed = _live_by_id(client.refresh_monitors())
        except Exception:
            refreshed = {}
        for operation in reversed(operations):
            if operation["status"] not in {"applied", "attempted"}:
                continue
            action = operation["action"]
            try:
                if action == "create":
                    monitor_id = operation.get("id")
                    if monitor_id is None:
                        candidates = [
                            mid for mid, monitor in refreshed.items()
                            if monitor.get("name") == operation["name"] and mid not in pre_run_ids
                        ]
                        if len(candidates) == 1:
                            monitor_id = candidates[0]
                            operation["id"] = monitor_id
                            mapping[operation["name"]] = monitor_id
                            merged_state["monitors"][operation["name"]] = {"id": monitor_id}
                    if monitor_id is not None:
                        client.pause_monitor(monitor_id)
                        operation["status"] = "rolled_back"
                        log(f"rollback: paused new monitor {operation['name']} (id {monitor_id})")
                    else:
                        operation["status"] = "not_applied"
                elif action == "update":
                    monitor_id = operation["id"]
                    current = client.get_monitor(monitor_id)
                    previous = operation["previous"]
                    payload = apply_managed(current, previous)
                    payload["id"] = monitor_id
                    client.edit_monitor(payload)
                    if previous["active"] and not bool(current.get("active")):
                        client.resume_monitor(monitor_id)
                    elif not previous["active"]:
                        client.pause_monitor(monitor_id)
                    operation["status"] = "rolled_back"
                    log(f"rollback: restored {operation['name']} (id {monitor_id})")
                elif action == "resume":
                    client.pause_monitor(operation["id"])
                    operation["status"] = "rolled_back"
                    log(f"rollback: paused {operation['name']} (id {operation['id']})")
            except Exception as rollback_error:
                safe = (
                    str(rollback_error)
                    if isinstance(rollback_error, SyncError)
                    else type(rollback_error).__name__
                )
                operation["status"] = "rollback_failed"
                operation["rollback_error"] = safe
                rollback_failures.append(operation["name"])
                log(f"rollback: failed for {operation['name']} ({safe})")
        journal["status"] = "rollback_failed" if rollback_failures else "rolled_back"
        journal["error"] = reason
        journal["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            persist_journal()
        except SyncError:
            log("rollback: unable to update the synchronization journal")
        try:
            save_mapping()
        except SyncError:
            log("rollback: unable to save monitor ids")
        try:
            failures_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with failures_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(journal, ensure_ascii=False, sort_keys=True) + "\n")
            if os.name == "posix":
                os.chmod(failures_path, 0o600)
        except OSError:
            log("rollback: unable to append the failure log")
        if rollback_failures:
            raise SyncError(
                f"synchronization failed: {reason}; rollback incomplete for "
                + ", ".join(rollback_failures)
            ) from caught
        raise SyncError(f"synchronization failed: {reason}; previous settings restored") from caught


def failure_paths(root: Path) -> tuple[Path, Path, Path]:
    return (
        root / "state/kuma-sync.json",
        root / "state/kuma-sync-journal.json",
        root / "state/kuma-sync-failures.jsonl",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "monitors",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "deploy/uptime-kuma/monitors.json",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="show the plan without writing to Kuma")
    mode.add_argument("--apply", action="store_true", help="apply changes to Uptime Kuma")
    parser.add_argument("--validate-only", action="store_true", help="validate the declaration and exit")
    parser.add_argument("--site-url", default=None)
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--state", type=Path, default=None)
    parser.add_argument("--journal", type=Path, default=None)
    parser.add_argument("--failures-log", type=Path, default=None)
    args = parser.parse_args()

    try:
        declaration = load_declaration(args.monitors)
        if args.validate_only:
            print(f"ok: Uptime Kuma declaration {args.monitors.name} is valid")
            return 0
        root = Path(os.environ.get("SREDA_OBSERVABILITY_ROOT", DEFAULT_ROOT))
        config_path = args.config or root / "shared/kuma-sync.json"
        site_url = args.site_url or os.environ.get("SREDA_SITE_URL") or ""
        config = load_config(config_path)
        if not site_url:
            site_url = config.get("site_url") or ""
        resolve_site_url(site_url)
        default_state, default_journal, default_failures = failure_paths(root)
        state_path = args.state or default_state
        journal_path = args.journal or default_journal
        failures_path = args.failures_log or default_failures
        dry_run = not args.apply
        client = KumaClient(config["url"], config["timeout_seconds"])
        try:
            client.connect()
            client.login(config)
            synchronize(
                client,
                declaration,
                site_url,
                state_path,
                journal_path,
                failures_path,
                dry_run=dry_run,
                log=lambda message: print(f"kuma-sync: {message}", flush=True),
            )
        finally:
            client.close()
    except SyncError as error:
        print(f"kuma-sync: {error}", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as error:
        print(f"kuma-sync: synchronization error ({type(error).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
