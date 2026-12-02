#!/usr/bin/env bash
# Установка NodusPBX из папки. Запуск от root (sudo не нужен):  ./deploy/install.sh
# Нужны: python 3.13, PostgreSQL 16 на этом же сервере, systemd.
# Если Asterisk не установлен, он ставится из репозитория дистрибутива (apt); отключить: --no-asterisk.
# Ничего не скачивается, кроме пакетов Python (или берутся из deploy/wheels, если папка есть).
set -euo pipefail

PREFIX=/opt/nodus
ETC=/etc/nodus
DB_NAME=nodus
HOST=127.0.0.1
PORT=8000
PG_PORT=5432
SYSTEMD=1
WITH_ASTERISK=1
PYTHON=${PYTHON:-python3}

usage() {
  cat <<USAGE
Использование: install.sh [--prefix DIR] [--etc DIR] [--db NAME] [--host ADDR] [--port N]
                          [--pg-port N] [--no-systemd] [--no-asterisk]
USAGE
}
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) PREFIX=$2; shift 2 ;;
    --etc) ETC=$2; shift 2 ;;
    --db) DB_NAME=$2; shift 2 ;;
    --host) HOST=$2; shift 2 ;;
    --port) PORT=$2; shift 2 ;;
    --pg-port) PG_PORT=$2; shift 2 ;;
    --no-systemd) SYSTEMD=0; shift ;;
    --no-asterisk) WITH_ASTERISK=0; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Неизвестный параметр: $1" >&2; usage >&2; exit 2 ;;
  esac
done

SRC=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
. "$SRC/deploy/lib.sh"
require_root
[ -f "$SRC/alembic.ini" ] && [ -d "$SRC/server/nodus" ] || die "не найден проект рядом со скриптом: $SRC"

command -v "$PYTHON" >/dev/null || die "не найден $PYTHON"
ensure_base_packages
ensure_optional_packages
"$PYTHON" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 13) else 1)' \
  || die "нужен Python 3.13 или новее (можно задать PYTHON=python3.13)"
command -v psql >/dev/null || die "не найден psql: установите PostgreSQL 16 или новее"
command -v runuser >/dev/null || die "не найден runuser"
pg_isready -q -p "$PG_PORT" || die "PostgreSQL не отвечает на порту $PG_PORT"
[ -d "$SRC/web/dist" ] || echo "ПРЕДУПРЕЖДЕНИЕ: нет web/dist, будет только API без интерфейса"

say "Пользователь и папки"
id nodus >/dev/null 2>&1 || useradd --system --home-dir "$PREFIX" --shell /usr/sbin/nologin nodus
mkdir -p "$PREFIX/app" "$ETC"
chmod 755 "$PREFIX"
ensure_data_dirs

say "Копирование программы в $PREFIX/app"
copy_app "$SRC" "$PREFIX"

say "Окружение Python"
[ -d "$PREFIX/venv" ] || "$PYTHON" -m venv "$PREFIX/venv"
install_python "$PREFIX" "$SRC/deploy/wheels"

ENV_FILE="$ETC/nodus.env"
if [ -f "$ENV_FILE" ]; then
  say "Файл $ENV_FILE уже есть: роли и ключи не трогаю"
else
  say "Роли и база PostgreSQL"
  TMP=$(mktemp)
  chmod 600 "$TMP"
  runuser -u postgres -- "$PREFIX/venv/bin/python" -m nodus.dbsetup provision \
    --admin-url "postgresql+psycopg:///postgres?port=$PG_PORT" --db "$DB_NAME" \
    --host 127.0.0.1 --port "$PG_PORT" > "$TMP"
  {
    cat "$TMP"
    echo "NODUS_SECRET_KEY=$("$PREFIX/venv/bin/python" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"
    echo "NODUS_WEB_DIR=$PREFIX/app/web/dist"
    echo "NODUS_HOST=$HOST"
    echo "NODUS_PORT=$PORT"
  } > "$ENV_FILE"
  rm -f "$TMP"
  chown root:nodus "$ENV_FILE"
  chmod 640 "$ENV_FILE"
fi

say "Миграции"
(load_env "$ENV_FILE"; migrate_and_grant "$PREFIX")

prepare_backup_dir "$ENV_FILE"

say "Команда nodus-cli"
sed "s|@ETC@|$ETC|g; s|@PREFIX@|$PREFIX|g" "$SRC/deploy/nodus-cli" > "$PREFIX/nodus-cli"
chmod 755 "$PREFIX/nodus-cli"
ln -sf "$PREFIX/nodus-cli" /usr/local/bin/nodus-cli 2>/dev/null || true

install_ha_tool "$PREFIX"
chown -R root:root "$PREFIX/app" "$PREFIX/venv"
if [ "$SYSTEMD" -eq 1 ]; then
  say "Служба systemd"
  sed "s|@ETC@|$ETC|g; s|@PREFIX@|$PREFIX|g" "$SRC/deploy/nodus.service" > /etc/systemd/system/nodus.service
  systemctl daemon-reload
  systemctl enable --now nodus.service
  install_apply_helper "$PREFIX" "$ETC"
  systemctl start nodus-provision.service
  ensure_asterisk
  if asterisk_present; then
    say "Asterisk: конфигурация и служба AGI"
    (load_env "$ENV_FILE"; setup_asterisk "$PREFIX" "$ETC")
  fi
  grant_log_access || true
  install_log_rotation || true
  harden_permissions || true
  disable_unneeded_services || true
  systemctl restart nodus.service >/dev/null 2>&1 || true   # группы журналов вступают в силу при запуске службы
fi

SHOW_HOST=$HOST   # 0.0.0.0 — адрес прослушивания, а не адрес для браузера: показываем настоящий адрес сервера
if [ "$HOST" = 0.0.0.0 ]; then SHOW_HOST=$(hostname -I 2>/dev/null | awk '{print $1}'); SHOW_HOST=${SHOW_HOST:-АДРЕС-ЭТОГО-СЕРВЕРА}; fi
SETUP_CODE=$("$PREFIX/nodus-cli" setup-code 2>/dev/null || true)
if [ -n "$SETUP_CODE" ]; then
cat <<DONE

Готово. Дальше:
  1. Открыть:                     http://$SHOW_HOST:$PORT (по http или за HTTPS: это выбирается в мастере)
     Откроется мастер первоначальной настройки (он же создаст администратора).
     КЛЮЧ УСТАНОВКИ:               $SETUP_CODE
     (потеряли — выполните: nodus-cli setup-code; старый ключ перестанет действовать)
  2. СОХРАНИТЕ ключ NODUS_SECRET_KEY из $ENV_FILE отдельно от сервера:
     без него не расшифровать пароли SIP и секреты второго фактора.
DONE
else
cat <<DONE

Готово (администратор на станции уже есть, мастер не нужен). Дальше:
  1. Открыть:                     http://$SHOW_HOST:$PORT (для рабочей станции поставьте перед ним HTTPS)
  2. Нужен ещё администратор:     nodus-cli create-admin <логин>
  3. СОХРАНИТЕ ключ NODUS_SECRET_KEY из $ENV_FILE отдельно от сервера:
     без него не расшифровать пароли SIP и секреты второго фактора.
DONE
fi
