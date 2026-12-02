#!/usr/bin/env bash
# Восстановление NodusPBX из резервной копии. Запуск от root из папки проекта:
#   ./deploy/restore.sh АРХИВ.tar.gz [--restore-key]
# База заменяется содержимым копии (перед этим текущая сохраняется в $PREFIX/backups/pre-restore-*.dump).
# --keep-station: после восстановления оставить узлы, сеть, порты SIP и ID станции, какими были до него.
# --restore-key: взять из копии ключ шифрования NODUS_SECRET_KEY (нужен на новом сервере: без него не
# расшифровать пароли SIP и секреты второго фактора). Остальные настройки окружения не трогаются.
# На резервном узле двух узлов не запускается: восстанавливают на главном.
set -euo pipefail

PREFIX=/opt/nodus
ETC=/etc/nodus
SYSTEMD=1
WITH_ASTERISK=1
HEALTH_WAIT=40
RESTORE_KEY=0
KEEP_STATION=0
ARCHIVE=""
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) PREFIX=$2; shift 2 ;;
    --etc) ETC=$2; shift 2 ;;
    --no-systemd) SYSTEMD=0; shift ;;
    --no-asterisk) WITH_ASTERISK=0; shift ;;
    --health-wait) HEALTH_WAIT=$2; shift 2 ;;
    --restore-key) RESTORE_KEY=1; shift ;;
    --keep-station) KEEP_STATION=1; shift ;;
    -h|--help) sed -n 2,8p "$0"; exit 0 ;;
    -*) echo "Неизвестный параметр: $1" >&2; exit 2 ;;
    *) ARCHIVE=$1; shift ;;
  esac
done

SRC=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
. "$SRC/deploy/lib.sh"
require_root
[ -n "$ARCHIVE" ] && [ -f "$ARCHIVE" ] || die "укажите файл копии: restore.sh АРХИВ.tar.gz"
ENV_FILE="$ETC/nodus.env"
[ -f "$ENV_FILE" ] && [ -d "$PREFIX/app" ] || die "NodusPBX не установлена: сначала install.sh"
load_env "$ENV_FILE"
PG_URL=${NODUS_MIGRATE_URL/+psycopg/}

if [ -f "$ETC/ha.conf" ] && [ "$(psql -At -d "$PG_URL" -c 'SELECT pg_is_in_recovery()' 2>/dev/null)" = "t" ]; then
  die "это резервный узел: восстанавливайте на главном, база дойдёт до резервного по репликации"
fi

say "Проверка копии"
"$PREFIX/venv/bin/python" -m nodus.cli backup-verify "$ARCHIVE"
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
tar -C "$W" --no-same-owner -xzf "$ARCHIVE" db.dump manifest.json
tar -C "$W" --no-same-owner -xzf "$ARCHIVE" nodus.env 2>/dev/null || true
chmod 600 "$W"/* 2>/dev/null || true

svc_stop() { if [ "$SYSTEMD" -eq 1 ]; then systemctl stop nodus.service; systemctl stop nodus-provision.service 2>/dev/null || true; systemctl stop nodus-agi.service 2>/dev/null || true; else eval "${NODUS_STOP_CMD:-true}"; fi; }
svc_start() {
  if [ "$SYSTEMD" -eq 1 ]; then
    systemctl start nodus.service || return 1
    if [ -f "$PREFIX/app/deploy/nodus-provision.service" ]; then
      systemctl start nodus-provision.service || return 1
    fi
    systemctl start nodus-agi.service 2>/dev/null || true
  else
    eval "${NODUS_START_CMD:-true}"
  fi
}

say "Остановка и копия текущей базы"
svc_stop
STAMP=$(date +%Y%m%d-%H%M%S)
mkdir -p "$PREFIX/backups"
chmod 700 "$PREFIX/backups"
pg_dump -Fc -d "$PG_URL" -f "$PREFIX/backups/pre-restore-$STAMP.dump"
if [ "$KEEP_STATION" -eq 1 ]; then
  "$PREFIX/venv/bin/python" -m nodus.cli station-save "$W/station.json" || die "не удалось запомнить узлы и сеть этой станции"
fi

say "Замена базы"
PGOPTIONS='-c client_min_messages=warning' psql -q -v ON_ERROR_STOP=1 -d "$PG_URL" -c 'DROP SCHEMA public CASCADE' -c 'CREATE SCHEMA public'
pg_restore --no-owner --exit-on-error -d "$PG_URL" "$W/db.dump"

if [ "$RESTORE_KEY" -eq 1 ]; then
  [ -f "$W/nodus.env" ] || die "в копии нет nodus.env"
  KEY=$(grep '^NODUS_SECRET_KEY=' "$W/nodus.env" | head -n 1)
  [ -n "$KEY" ] || die "в копии нет NODUS_SECRET_KEY"
  cp -a "$ENV_FILE" "$ENV_FILE.pre-restore-$STAMP"
  grep -v '^NODUS_SECRET_KEY=' "$ENV_FILE.pre-restore-$STAMP" > "$ENV_FILE"
  echo "$KEY" >> "$ENV_FILE"
  say "Ключ шифрования взят из копии (прежний файл: $ENV_FILE.pre-restore-$STAMP)"
  load_env "$ENV_FILE"
fi

say "Миграции и права (на случай, если программа новее копии)"
(migrate_and_grant "$PREFIX")
if [ "$KEEP_STATION" -eq 1 ]; then
  "$PREFIX/venv/bin/python" -m nodus.cli station-load "$W/station.json" || die "не удалось вернуть узлы и сеть этой станции; прежняя база: $PREFIX/backups/pre-restore-$STAMP.dump"
  say "Узлы, сеть, порты SIP и идентификатор станции оставлены прежними"
fi
if asterisk_present; then setup_asterisk "$PREFIX" "$ETC"; fi

say "Запуск"
svc_start
for _ in $(seq 1 "$HEALTH_WAIT"); do
  web_services_healthy "$ETC" "$PREFIX" 2>/dev/null && { say "Восстановлено, служба отвечает"; exit 0; }
  sleep 1
done
die "служба не отвечает после восстановления; прежняя база: $PREFIX/backups/pre-restore-$STAMP.dump"
