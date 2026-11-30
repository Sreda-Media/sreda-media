#!/usr/bin/env python3
"""Проверить JSONL-примеры логов по ADR 0005 и контракту CMS."""

import json
import math
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "docs" / "examples" / "logs"
CMS_EXAMPLE = EXAMPLES / "cms-request-finished.jsonl"
REQUIRED = ("event", "component", "operation", "outcome", "timestamp", "environment", "release")
EVENT_RE = re.compile(r"[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?")
REQUEST_ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[47][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
CORRELATION_ID_RE = re.compile(r"[a-zA-Z0-9_-]{8,64}")
TRACE_ID_RE = re.compile(r"[0-9a-f]{32}")
LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
SENSITIVE = (
    "token", "password", "secret", "authorization", "cookie", "dsn",
    "telegram_id", "username", "email", "phone", "api_key", "apikey",
)


def sensitive_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if any(word in key.lower() for word in SENSITIVE):
                yield key
            yield from sensitive_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from sensitive_keys(item)


def check_record(record, *, cms):
    for field in REQUIRED:
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            yield f"{field}: требуется непустая строка"

    event = record.get("event")
    if isinstance(event, str) and event and not EVENT_RE.fullmatch(event):
        yield "event: ожидается стабильное имя события"

    timestamp = record.get("timestamp")
    if isinstance(timestamp, str) and timestamp:
        try:
            parsed = datetime.fromisoformat(timestamp)
        except ValueError:
            yield "timestamp: ожидается время ISO 8601"
        else:
            if parsed.tzinfo is None or (cms and not timestamp.endswith("Z")):
                yield "timestamp: ожидается UTC с Z" if cms else "timestamp: требуется часовой пояс"

    level = record.get("level")
    if level is not None and (not isinstance(level, str) or level not in LEVELS):
        yield "level: неизвестный уровень"

    for key in sensitive_keys(record):
        yield f"{key}: поле может содержать персональные данные или секрет"

    if cms:
        yield from check_cms_record(record)


def check_cms_record(record):
    for field, expected in (
        ("event", "request_finished"),
        ("component", "cms-api"),
        ("operation", "http_request"),
    ):
        if record.get(field) != expected:
            yield f"{field}: ожидается {expected}"

    request_id = record.get("request_id")
    if not isinstance(request_id, str) or REQUEST_ID_RE.fullmatch(request_id) is None:
        yield "request_id: ожидается UUIDv4 или UUIDv7 в нижнем регистре"

    if "correlation_id" in record:
        correlation_id = record["correlation_id"]
        if not isinstance(correlation_id, str) or CORRELATION_ID_RE.fullmatch(correlation_id) is None:
            yield "correlation_id: ожидается 8–64 символа из [a-zA-Z0-9_-]"

    if "trace_id" in record:
        trace_id = record["trace_id"]
        if not isinstance(trace_id, str) or TRACE_ID_RE.fullmatch(trace_id) is None or trace_id == "0" * 32:
            yield "trace_id: ожидается ненулевой идентификатор из 32 строчных hex-символов"

    if type(record.get("status_code")) is not int:
        yield "status_code: ожидается целое число"

    if "problem_type" in record:
        problem_type = record["problem_type"]
        if not isinstance(problem_type, str) or not re.fullmatch(r"urn:cms:error:[a-z][a-z0-9]*(?:-[a-z0-9]+)*", problem_type):
            yield "problem_type: ожидается URN типа ошибки CMS"
        if record.get("level") not in ("INFO", "WARNING", "ERROR"):
            yield "level: требуется уровень события ошибки"
        status = record.get("status_code")
        if type(status) is not int or not 400 <= status <= 599:
            yield "status_code: ожидается 4xx или 5xx для problem_type"
        elif status >= 500 and record.get("level") != "ERROR":
            yield "level: для серверной ошибки требуется ERROR"
        elif problem_type in (
            "urn:cms:error:csrf-failed",
            "urn:cms:error:permission-denied",
            "urn:cms:error:role-assignment-forbidden",
            "urn:cms:error:username-already-exists",
        ) and record.get("level") != "WARNING":
            yield "level: для отказа в правах или конфликта username требуется WARNING"
        if problem_type == "urn:cms:error:csrf-failed" and record.get("security_event") is not True:
            yield "security_event: требуется true при отказе CSRF"
    if "error_frames" in record:
        frames = record["error_frames"]
        if record.get("problem_type") != "urn:cms:error:internal-error" or not isinstance(frames, list) or not all(
            isinstance(frame, str) and re.fullmatch(r"[\w.<>]+:[0-9]+", frame) for frame in frames
        ):
            yield "error_frames: ожидаются только имена функций с номерами строк для internal-error"
    if "security_event" in record and type(record["security_event"]) is not bool:
        yield "security_event: ожидается boolean"

    elapsed = record.get("elapsed_ms")
    if type(elapsed) is float:
        valid_elapsed = math.isfinite(elapsed) and elapsed >= 0
    else:
        valid_elapsed = type(elapsed) is int and elapsed >= 0
    if not valid_elapsed:
        yield "elapsed_ms: ожидается конечное неотрицательное число"


def reject_constant(_value):
    raise ValueError("некорректная JSON-константа")


def main():
    errors = []
    checked = 0
    for path in sorted({CMS_EXAMPLE, *EXAMPLES.glob("*.jsonl")}):
        name = path.relative_to(ROOT)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeError):
            errors.append(f"{name}: требуется доступный JSONL-файл в UTF-8")
            continue

        if path == CMS_EXAMPLE and not any(line.strip() for line in lines):
            errors.append(f"{name}: требуется хотя бы одна запись")
        for lineno, line in enumerate(lines, 1):
            if not line.strip():
                continue
            checked += 1
            where = f"{name}:{lineno}"
            try:
                record = json.loads(line, parse_constant=reject_constant)
            except ValueError:
                errors.append(f"{where}: некорректный JSON")
                continue
            if not isinstance(record, dict):
                errors.append(f"{where}: ожидался JSON-объект")
                continue
            errors.extend(f"{where}: {error}" for error in check_record(record, cms=path == CMS_EXAMPLE))

    for error in errors:
        print(f"FAIL: {error}", file=sys.stderr)
    if errors:
        return 1
    print(f"ok: проверено записей JSONL: {checked}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
