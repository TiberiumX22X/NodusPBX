#!/usr/bin/env bash
# Обновление NodusPBX из папки с откатом. Запуск от root из НОВОЙ папки:
#   ./deploy/update.sh            обновить
#   ./deploy/update.sh --list     показать копии для отката
#   ./deploy/update.sh --rollback [МЕТКА]   вернуть программу и базу (по умолчанию — последняя копия)
# Перед обновлением снимается копия программы и дамп базы; если после обновления служба не
# отвечает, всё возвращается назад автоматически.
set -euo pipefail

PREFIX=/opt/nodus
ETC=/etc/nodus
KEEP=5
SYSTEMD=1
WITH_ASTERISK=1
MODE=update
STAMP=""
HEALTH_WAIT=40
PYTHON=${PYTHON:-python3}

while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) PREFIX=$2; shift 2 ;;
    --etc) ETC=$2; shift 2 ;;
    --keep) KEEP=$2; shift 2 ;;
    --no-systemd) SYSTEMD=0; shift ;;
    --no-asterisk) WITH_ASTERISK=0; shift ;;
    --health-wait) HEALTH_WAIT=$2; shift 2 ;;
    --list) MODE=list; shift ;;
    --rollback) MODE=rollback; STAMP=${2:-}; [ -n "$STAMP" ] && shift; shift ;;
    -h|--help) sed -n 2,8p "$0"; exit 0 ;;
    *) echo "Неизвестный параметр: $1" >&2; exit 2 ;;
  esac
done

SRC=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
. "$SRC/deploy/lib.sh"
require_root

ENV_FILE="$ETC/nodus.env"
BACKUPS="$PREFIX/backups"
[ -f "$ENV_FILE" ] && [ -d "$PREFIX/app" ] || die "NodusPBX не установлена (нет $ENV_FILE или $PREFIX/app): сначала install.sh"
load_env "$ENV_FILE"
PG_URL=${NODUS_MIGRATE_URL/+psycopg/}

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
wait_health() {
  local i
  for i in $(seq 1 "$HEALTH_WAIT"); do
    web_services_healthy "$ETC" "$PREFIX" 2>/dev/null && return 0
    sleep 1
  done
  return 1
}

list_backups() { ls -1 "$BACKUPS" 2>/dev/null | grep -E '^[0-9]{8}-[0-9]{6}$' | sort || true; }

restore_from() {  # $1 метка копии
  local b="$BACKUPS/$1"
  [ -f "$b/db.dump" ] && [ -d "$b/app" ] || die "копия $1 неполная или не найдена"
  step 10 "Откат: остановка службы"
  svc_stop
  step 25 "Откат: возврат базы данных"
  # схема очищается целиком: иначе таблицы, появившиеся после копии, остались бы в базе
  PGOPTIONS='-c client_min_messages=warning' psql -q -v ON_ERROR_STOP=1 -d "$PG_URL" -c 'DROP SCHEMA public CASCADE' -c 'CREATE SCHEMA public'
  pg_restore --no-owner --exit-on-error -d "$PG_URL" "$b/db.dump"
  step 60 "Откат: возврат программы"
  rm -rf "$PREFIX/app"
  cp -a "$b/app" "$PREFIX/app"
  step 70 "Откат: установка пакетов Python"
  install_python "$PREFIX" "$PREFIX/app/deploy/wheels"
  "$PREFIX/venv/bin/python" -m nodus.dbsetup grants --url "$NODUS_MIGRATE_URL"
  install_apply_helper "$PREFIX" "$ETC"
  if [ -f "$b/web-firewall.json" ]; then
    NODUS_FW_DIR="$ETC" "$PREFIX/venv/bin/python" - "$b/web-firewall.json" <<'PY'
import json,sys
from nodus import fw_apply as fw
d=json.load(open(sys.argv[1]))
fw._restore(d['live'])
fw.keep_file().write_text(d['keep'])
fw.keep_file().chmod(0o600)
fw.write_state(**d['state'])
PY
  fi
  step 85 "Откат: запуск службы"
  svc_start
  if wait_health; then
    step 100 "Откат выполнен"
    echo "$(date -Is) откат к $1 выполнен" >> "$BACKUPS/history.log"
    say "Откат выполнен, служба отвечает"
  else
    die "после отката служба не отвечает: смотрите journalctl -u nodus"
  fi
}

case "$MODE" in
  list)
    list_backups
    exit 0 ;;
  rollback)
    [ -n "$STAMP" ] || STAMP=$(list_backups | tail -n 1)
    [ -n "$STAMP" ] || die "нет копий для отката"
    restore_from "$STAMP"
    exit 0 ;;
esac

[ -d "$SRC/server/nodus" ] && [ -f "$SRC/alembic.ini" ] || die "не найден проект рядом со скриптом: $SRC"
[ "$SRC" != "$PREFIX/app" ] || die "запускайте update.sh из новой папки (например /tmp/NodusPBX), а не из $PREFIX/app"

ensure_optional_packages

# Два узла: на резервном база только для чтения, поэтому меняется одна программа (без копии базы,
# миграций и запуска служб). Сначала обновляют резервный, потом главный.
if [ -f "$ETC/ha.conf" ] && [ "$(psql -At -d "$PG_URL" -c 'SELECT pg_is_in_recovery()' 2>/dev/null)" = "t" ]; then
  say "Резервный узел: обновляется только программа"
  rm -rf "$PREFIX/app"
  copy_app "$SRC" "$PREFIX"
  install_python "$PREFIX" "$SRC/deploy/wheels" || die "не поставились пакеты Python"
  install_ha_tool "$PREFIX"
  chown -R root:root "$PREFIX/app"
  if asterisk_present; then NODUS_STANDBY=1 setup_asterisk "$PREFIX" "$ETC" || true; fi
  # описания служб (nodus, помощник, откат версии) обновляются и здесь: после переключения
  # этот узел станет главным с теми же правами, что у основного пути обновления
  install_apply_helper "$PREFIX" "$ETC" || true
  systemctl stop asterisk nodus-agi nodus-provision nodus 2>/dev/null || true  # на резервном службы не работают
  # setup_asterisk включает автозапуск nodus-agi; на резервном его держит выключенным nodus-ha
  systemctl disable asterisk nodus-agi nodus-provision nodus >/dev/null 2>&1 || true
  say "Готово. Миграции выполнит главный узел; после его обновления службы здесь запустит nodus-ha при переключении"
  exit 0
fi

STAMP=$(date +%Y%m%d-%H%M%S)
B="$BACKUPS/$STAMP"
mkdir -p "$B"
chmod 700 "$BACKUPS"

step 10 "Остановка службы и копия базы $STAMP"
svc_stop
pg_dump -Fc -d "$PG_URL" -f "$B/db.dump"
PREVIOUS_REV=$(psql -At -d "$PG_URL" -c 'SELECT version_num FROM alembic_version')
chmod 600 "$B/db.dump"
cp -a "$PREFIX/app" "$B/app"
cp -a "$ENV_FILE" "$B/nodus.env"

step 30 "Установка новой программы"
fail() {
  echo "ОШИБКА: $1" >&2
  echo "$(date -Is) обновление $STAMP не удалось: $1" >> "$BACKUPS/history.log"
  restore_from "$STAMP"
  exit 1
}
rm -rf "$PREFIX/app"
copy_app "$SRC" "$PREFIX"
step 45 "Установка пакетов Python"
install_python "$PREFIX" "$SRC/deploy/wheels" || fail "не поставились пакеты Python"
step 60 "Обновление базы данных (миграции)"
(migrate_and_grant "$PREFIX") || fail "миграции не прошли"
step 70 "Служба применения, права на журналы"
install_ha_tool "$PREFIX" || true
ensure_data_dirs || true
install_apply_helper "$PREFIX" "$ETC" || true
grant_log_access || true
install_log_rotation || true
harden_permissions "$BACKUPS" || true
disable_unneeded_services || true
prepare_backup_dir "$ENV_FILE" || true
chown -R root:root "$PREFIX/app"

step 80 "Запуск службы"
if [ "$SYSTEMD" -eq 1 ] && [[ "$PREVIOUS_REV" < "0068" ]]; then
  NODUS_ENV_FILE="$ENV_FILE" NODUS_FW_DIR="$ETC" "$PREFIX/venv/bin/python" -m nodus.cli web-fw-migrate "$B" || fail "не удалось перенести порты сетевой защиты"
fi
svc_start || fail "не удалось запустить службы портала и автонастройки"
if asterisk_present; then
  step 88 "Настройка Asterisk и службы AGI"
  setup_asterisk "$PREFIX" "$ETC" || fail "не удалось обновить настройку Asterisk"
fi
# в паре службами управляет nodus-ha (через keepalived): автозапуск при загрузке должен быть выключен
if [ -f "$ETC/ha.conf" ]; then
  systemctl disable asterisk nodus-agi nodus-provision nodus >/dev/null 2>&1 || true
fi
step 94 "Ожидание ответа портала"
wait_health || fail "служба не отвечает после обновления"
echo "$(date -Is) обновление $STAMP выполнено" >> "$BACKUPS/history.log"

# храним последние $KEEP копий
list_backups | head -n -"$KEEP" | while read -r old; do rm -rf "${BACKUPS:?}/$old"; done
step 100 "Готово. Копия для отката: $STAMP (update.sh --rollback)"
