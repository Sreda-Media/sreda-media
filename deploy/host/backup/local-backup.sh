#!/bin/sh
set -eu
umask 077

backup_dir="$HOME/.local/share/sreda-cms-backup"
PATH="$backup_dir/venv/bin:/usr/local/bin:/usr/bin:/bin"
export PATH
# Экспортируем все переменные из local.env: age recipient и, если задан,
# CMS_BACKUP_PING_URL для внешнего heartbeat.
set -a
. "$HOME/.config/sreda-cms-backup/local.env"
set +a
exec systemd-cat --identifier=sreda-cms-backup-local timeout 30m \
    "$backup_dir/venv/bin/python" "$backup_dir/cms_backup.py" local
