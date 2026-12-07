#!/usr/bin/env python3
"""Сверка slo.json, docs/slo.md, дашборда и правил алертов.

Запуск: uv run --with pyyaml==6.0.4 python scripts/check_slo.py
"""
import json
from pathlib import Path

try:
    import yaml
except ImportError as exc:
    raise SystemExit(f"FAIL: нужен PyYAML (uv run --with pyyaml==6.0.4 ...): {exc}")

ROOT = Path(__file__).resolve().parent.parent
SLO = ROOT / "deploy/observability/slo.json"
DOC = ROOT / "docs/slo.md"
DASH = ROOT / "deploy/observability/grafana-dashboards/slo.json"
RULES = ROOT / "deploy/observability/grafana-provisioning/alerting/rules.yml"


def fail(msg: str) -> None:
    raise SystemExit(f"FAIL: {msg}")


def main() -> None:
    for path in (SLO, DOC, DASH, RULES):
        if not path.is_file():
            fail(f"нет файла {path.relative_to(ROOT)}")
    slo = json.loads(SLO.read_text(encoding="utf-8"))
    doc = DOC.read_text(encoding="utf-8")
    dash = json.loads(DASH.read_text(encoding="utf-8"))
    data = yaml.safe_load(RULES.read_text(encoding="utf-8"))

    if slo.get("availability", {}).get("target_percent") != 99:
        fail("slo.json: target_percent должен быть 99")
    if slo.get("availability", {}).get("window_days") != 30:
        fail("slo.json: window_days должен быть 30")
    if slo.get("latency_p95_ms") != 800:
        fail("slo.json: latency_p95_ms должен быть 800")
    if slo.get("backup_freshness_hours") != 24 or slo.get("rpo_hours") != 24:
        fail("slo.json: свежесть бэкапа и RPO должны быть 24")
    if slo.get("rto_minutes") != 15:
        fail("slo.json: rto_minutes должен быть 15")
    for token in ("99%", "30", "800", "24", "15"):
        if token not in doc:
            fail(f"docs/slo.md: нет значения {token!r}")
    if dash.get("uid") != slo.get("dashboard_uid"):
        fail("дашборд slo.json: uid не совпадает с dashboard_uid")
    if len(dash.get("panels", [])) != 4:
        fail("дашборд slo.json: ожидается 4 панели")

    rules = {r["uid"]: r for group in data["groups"] for r in group["rules"]}
    enabled_ok = {"sreda-slo-fast-burn", "sreda-slo-slow-burn", "sreda-backup-stale"}
    for uid in slo.get("rule_uids", []):
        if uid not in rules:
            fail(f"rules.yml: нет правила {uid}")
        rule = rules[uid]
        expected = "true" if uid in enabled_ok else "false"
        if rule.get("labels", {}).get("enabled") != expected:
            fail(f"{uid}: labels.enabled должен быть \"{expected}\"")
    for uid, window, threshold in (
        ("sreda-slo-fast-burn", "1h", 0.856),
        ("sreda-slo-slow-burn", "6h", 0.94),
    ):
        rule = rules[uid]
        models = {query["refId"]: query["model"] for query in rule["data"]}
        expected = f'avg_over_time(probe_success{{job="sreda-external",instance="https://sreda.sielom.ru/"}}[{window}])'
        if models["A"]["expr"] != expected or models["A"].get("instant") is not True:
            fail(f"{uid}: требуется числовая доступность за {window}")
        if models["B"].get("type") != "threshold" or rule["noDataState"] != "NoData":
            fail(f"{uid}: проверьте порог и обработку пустой выборки")
        evaluator = models["B"]["conditions"][0]["evaluator"]
        if evaluator != {"type": "lt", "params": [threshold]}:
            fail(f"{uid}: ожидается порог строго ниже {threshold}")
    external = json.loads(DASH.with_name("slo-external.json").read_text(encoding="utf-8"))
    for dashboard in (dash, external):
        probes = [
            target["expr"] for panel in dashboard["panels"] for target in panel["targets"]
            if "probe_" in target.get("expr", "")
        ]
        if not probes or any('job="sreda-external"' not in query for query in probes):
            fail(f"{dashboard['uid']}: проверьте селектор внешней пробы")
    print("ok: SLO — цели, дашборд и три активных правила (burn + backup-свежесть) согласованы")


if __name__ == "__main__":
    main()
