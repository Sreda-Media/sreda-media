#!/usr/bin/env python3
"""Read-only проверка: образы в deploy и Dockerfile зафиксированы по тегу или digest."""
import re
import sys
from pathlib import Path

ROOT = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
IMAGE = re.compile(r"^\s*image:\s*([^\s#]+)")
FROM = re.compile(r"^\s*FROM\s+(?:--[^\s]+\s+)*([^\s#]+)(?:\s+AS\s+([^\s#]+))?", re.I)


def fail_all(errors):
    for error in errors:
        print(f"FAIL: {error}", file=sys.stderr)
    raise SystemExit(1)


def is_pinned(image: str) -> bool:
    if "@sha256:" in image:
        return True
    return ":" in image and image.rsplit(":", 1)[1] != "latest"


def check_compose(base: Path, errors: list[str]) -> int:
    checked = 0
    paths = {
        path
        for pattern in ("*.yml", "*.yaml")
        for path in base.rglob(pattern)
    }
    for path in sorted(paths):
        rel = path.relative_to(ROOT)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            match = IMAGE.match(line)
            if not match:
                continue
            image = match.group(1).strip("\"'")
            if image.startswith("${"):
                continue
            checked += 1
            if not is_pinned(image):
                errors.append(f"{rel}:{number}: образ без фиксированной версии: {image}")
    return checked


def check_dockerfiles(errors: list[str]) -> int:
    checked = 0
    skip_dirs = {".git", "node_modules", ".venv", "__pycache__", "dist", "build"}
    paths = [
        path
        for path in ROOT.rglob("Dockerfile")
        if path.is_file() and not skip_dirs.intersection(path.parts)
    ]
    for path in sorted(paths):
        rel = path.relative_to(ROOT)
        stages: set[str] = set()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            match = FROM.match(line)
            if not match:
                continue
            image = match.group(1).strip("\"'")
            alias = match.group(2)
            if image.lower() == "scratch" or image.lower() in stages:
                if alias:
                    stages.add(alias.lower())
                continue
            checked += 1
            if not is_pinned(image):
                errors.append(f"{rel}:{number}: базовый образ без фиксированной версии: {image}")
            if alias:
                stages.add(alias.lower())
    return checked


def main():
    base = ROOT / "deploy"
    if not base.is_dir():
        fail_all(["нет каталога deploy"])
    errors: list[str] = []
    checked = check_compose(base, errors)
    checked += check_dockerfiles(errors)
    if errors:
        fail_all(errors)
    print(f"ok: image pins — {checked} образов зафиксированы")


if __name__ == "__main__":
    main()
