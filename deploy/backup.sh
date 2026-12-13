#!/usr/bin/env bash
# DB 를 안전하게 복사해 Google Drive 에 올리고, 로컬 사본은 7일치만 보관.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/backups
snap="data/backups/nt-$(date +%F).db"
sqlite3 data/nt.db ".backup '$snap'"
rclone copy "$snap" gdrive:narrative-tracker/backups/
find data/backups -name 'nt-*.db' -mtime +7 -delete
echo "$(date -Is) backup ok: $snap"
