#!/bin/sh
set -eu
umask 077

backup_dir="$HOME/.local/share/sreda-cms-backup"
PATH="$backup_dir/venv/bin:/usr/local/bin:/usr/bin:/bin"
export PATH
. "$HOME/.config/sreda-cms-backup/local.env"
export SREDA_BACKUP_AGE_RECIPIENT
exec systemd-cat --identifier=sreda-cms-backup-local timeout 30m \
    "$backup_dir/venv/bin/python" "$backup_dir/cms_backup.py" local
