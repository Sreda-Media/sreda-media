#!/usr/bin/env bash
# Validate configuration on a runner without production env files or secrets.
set -euo pipefail

script_list=(
    scripts/check-observability-deploy.sh
    scripts/deploy-observability.sh
    scripts/package-observability.sh
    scripts/provision-uptime-kuma.sh
    scripts/tests/test_kuma_integration.sh
)
for script in "${script_list[@]}"; do
    bash -n "$script"
done
shellcheck "${script_list[@]}"

python3 -m unittest discover -s scripts/tests -p test_observability_release.py
python3 -m unittest discover -s scripts/tests -p test_sync_uptime_kuma.py
uv run --no-project --with pyyaml==6.0.4 python -m unittest discover -s scripts/tests -p test_check_grafana.py
uv run --no-project --with pyyaml==6.0.4 python -m unittest discover -s scripts/tests -p test_render_prometheus.py

uv run --no-project --with pyyaml==6.0.4 python - <<'PY'
from pathlib import Path
import yaml

base = Path("deploy/observability")
for directory in (base / "grafana-provisioning", base / "telegram"):
    files = sorted((*directory.rglob("*.yml"), *directory.rglob("*.yaml")))
    if not files:
        raise SystemExit(f"No provisioning YAML found in {directory}")
    for path in files:
        with path.open(encoding="utf-8") as file:
            data = yaml.safe_load(file)
        if not isinstance(data, dict):
            raise SystemExit(f"{path}: expected a YAML mapping")
print("ok: Grafana provisioning and Telegram YAML")
PY

bash scripts/provision-uptime-kuma.sh --validate deploy/uptime-kuma/monitors.json

archive=${OBSERVABILITY_ARCHIVE:-}
if [[ -z "$archive" ]]; then
    temporary=$(mktemp -d)
    trap 'rm -rf -- "$temporary"' EXIT
    archive="$temporary/observability.tar.gz"
fi
bash scripts/package-observability.sh "$archive"
