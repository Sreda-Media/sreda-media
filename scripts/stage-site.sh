#!/usr/bin/env bash
set -euo pipefail

mode=${1:?expected dry-run, deploy or rollback}
site=$HOME/sreda-cms-staging/site
deploy_script=$(dirname "$(realpath "$0")")/deploy-static.sh
cd "$site"
exec 9>.deploy.lock
flock -x 9
[[ -s current/index.html && -s current/404.html ]]
case "$mode" in
  rollback)
    bash "$deploy_script" rollback releases current
    ;;
  deploy|dry-run)
    incoming=$(cd "${2:?}" && pwd)
    (cd "$incoming" && sha256sum -c artifact.sha256)
    mkdir "$incoming/site"
    tar -xzf "$incoming/artifact.tar.gz" -C "$incoming/site"
    [[ -s "$incoming/site/index.html" && -s "$incoming/site/404.html" ]]
    if [[ "$mode" == deploy ]]; then
      bash "$deploy_script" deploy "$incoming/site" releases current
    fi
    ;;
  *) exit 2 ;;
esac
readlink current
