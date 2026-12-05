#!/usr/bin/env bash
# Подготовка хэша и keyless-подписи статического артефакта через cosign (issue #7/#14).
# site-build вызывает с --no-sign: tar и sha256 блокирующие, подпись там не нужна.
# provenance вызывает без флага и подписывает артефакт.
# Без cosign/OIDC честно пропускает. Использование: scripts/sign-artifact.sh [--no-sign] dist/
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

NO_SIGN=0
ARTIFACT="dist"
for arg in "$@"; do
    case "$arg" in
        --no-sign) NO_SIGN=1 ;;
        -*)
            printf '[sign] ОШИБКА: неизвестный флаг %s\n' "$arg" >&2
            exit 2
            ;;
        *) ARTIFACT="$arg" ;;
    esac
done

[ -d "$ARTIFACT" ] || { printf '[sign] ОШИБКА: нет каталога %s\n' "$ARTIFACT" >&2; exit 1; }

# Хэш готовится всегда: verify-artifact должен работать и без cosign/OIDC.
# Архив собирается во временном каталоге: если писать tarball внутрь dist/,
# GNU tar меняет mtime самого каталога во время чтения и падает с
# «file changed as we read it» (код 1).
TARBALL="$ARTIFACT/artifact.tar.gz"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT
tar czf "$TMP_DIR/artifact.tar.gz" -C "$ARTIFACT" --exclude='artifact.tar.gz' --exclude='artifact.sha256' \
    --exclude='cosign.sig' --exclude='cosign.pem' .
mv -f "$TMP_DIR/artifact.tar.gz" "$TARBALL"
(
    cd "$ARTIFACT"
    sha256sum artifact.tar.gz > artifact.sha256
)
printf '[sign] SHA256 подготовлен: %s/artifact.sha256\n' "$ARTIFACT"

if [ "$NO_SIGN" = "1" ]; then
    printf '[sign] --no-sign: подпись пропущена, хэш и архив готовы\n'
    exit 0
fi

if ! command -v cosign >/dev/null 2>&1; then
    printf '[sign] cosign не установлен: подпись пропущена, хэш остался\n'
    exit 0
fi

cosign sign-blob --yes --output-signature "$ARTIFACT/cosign.sig" \
    --output-certificate "$ARTIFACT/cosign.pem" "$TARBALL"
printf '[sign] подпись подготовлена: %s/cosign.sig, %s/cosign.pem\n' \
    "$ARTIFACT" "$ARTIFACT"
