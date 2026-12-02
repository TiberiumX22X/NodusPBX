# Общие функции install.sh и update.sh (подключается через source).

die() { echo "ОШИБКА: $*" >&2; exit 1; }
say() { echo "== $*"; }
# Этап с процентом: портал по строке «== [N%] текст» рисует полосу хода обновления
step() { local n=$1; shift; echo "== [${n}%] $*"; }

require_root() { [ "$(id -u)" -eq 0 ] || die "запускать от root"; }

# Копирует проект $1 в $2/app (без кэшей и виртуальных окружений).
copy_app() {
  mkdir -p "$2/app"
  tar -C "$1" --exclude=.venv --exclude=node_modules --exclude=__pycache__ \
    --exclude=.pytest_cache --exclude=.ruff_cache --exclude=tests_e2e/out \
    --exclude=dist/NodusPBX.tar.gz --exclude='*.egg-info' --exclude=server/build -cf - . \
    | tar -C "$2/app" -xf -
}

# Ставит зависимости и сам пакет. Номер версии у пакета не меняется между срезами,
# поэтому пакет ставится принудительно, иначе pip пропустил бы новый код.
install_python() {  # $1 prefix, $2 папка с wheels (может не существовать)
  local pip="$1/venv/bin/pip" opts=()
  [ -d "$2" ] && opts=(--no-index --find-links "$2")
  "$pip" install -q "${opts[@]}" "$1/app/server"
  "$pip" install -q --force-reinstall --no-deps "${opts[@]}" "$1/app/server"
  # распознавание речи (необязательно): без пакета расшифровка записей просто недоступна
  "$pip" install -q "${opts[@]}" "vosk>=0.3.45" || echo "vosk не установлен: расшифровка записей недоступна"
}

load_env() { set -a; . "$1"; set +a; }

# Read after every service start: an update/rollback/restore can change TLS mode.
# The same file is materialized by tls-sync and read by nodus.service.
portal_health_url() {  # $1 directory containing nodus.env and tls/uvicorn.env
  local host=${NODUS_HOST:-127.0.0.1} scheme=http port=${NODUS_PORT:-8000} saved_port
  saved_port=$(sed -n 's/^NODUS_PORT=\([0-9][0-9]*\)$/\1/p' "$1/tls/uvicorn.env" 2>/dev/null | head -n1) || true
  [ -z "$saved_port" ] || port=$saved_port
  case "$host" in
    0.0.0.0) host=127.0.0.1 ;;
    ::) host='[::1]' ;;
    \[*\]) ;;
    *:*) host="[$host]" ;;
  esac
  if grep -Eq '^NODUS_SSL_ARGS=.*--ssl-certfile([[:space:]]|=)' "$1/tls/uvicorn.env" 2>/dev/null; then
    scheme=https
  fi
  printf '%s://%s:%s/api/health' "$scheme" "$host" "$port"
}

portal_healthy() {
  local url tls=()
  url=$(portal_health_url "$1")
  # Internal readiness probe must also work with the station's self-signed cert.
  # Browser/phone certificate verification is not changed by this probe.
  case "$url" in https:*) tls=(--insecure) ;; esac
  curl --noproxy '*' --connect-timeout 2 --max-time 4 -fsS "${tls[@]}" \
    -o /dev/null "$url"
}

# The separate phone listener is always plaintext HTTP, even with portal TLS enabled.
provision_healthy() {
  local host=${NODUS_HOST:-127.0.0.1} port
  port=$(sed -n 's/^NODUS_PROVISION_PORT=\([0-9][0-9]*\)$/\1/p' "$1/provision.env" 2>/dev/null | head -n1) || true
  [ -n "$port" ] || return 1
  case "$host" in
    0.0.0.0) host=127.0.0.1 ;;
    ::) host='[::1]' ;;
    \[*\]) ;;
    *:*) host="[$host]" ;;
  esac
  curl --noproxy '*' --connect-timeout 2 --max-time 4 -fsS -o /dev/null "http://$host:$port/health"
}

web_services_healthy() {  # $1 config directory, $2 installed prefix
  portal_healthy "$1" || return 1
  if [ "${SYSTEMD:-1}" -eq 1 ] && [ -f "$2/app/deploy/nodus-provision.service" ]; then
    provision_healthy "$1" || return 1
  fi
}

migrate_and_grant() {  # $1 prefix; окружение уже загружено
  (cd "$1/app" && "$1/venv/bin/alembic" upgrade head)
  "$1/venv/bin/python" -m nodus.dbsetup grants --url "$NODUS_MIGRATE_URL"
}

# Необязательные пакеты, без которых отдельные функции портала недоступны: ffmpeg (расшифровка записей,
# звуки в любом формате), nftables («Защита сети»). Ставятся и при установке, и при каждом обновлении;
# неудача (нет интернета, нет apt-get) не прерывает работу, портал сам покажет, чего не хватает.
ensure_optional_packages() {
  [ "${NODUS_NO_APT:-0}" = 1 ] && return 0
  command -v apt-get >/dev/null 2>&1 || return 0
  local need=()
  command -v ffmpeg >/dev/null 2>&1 || need+=(ffmpeg)
  command -v nft >/dev/null 2>&1 || [ -x /usr/sbin/nft ] || need+=(nftables)
  command -v gdb >/dev/null 2>&1 || need+=(gdb)  # трассировка падений Asterisk
  command -v arping >/dev/null 2>&1 || need+=(iputils-arping)
  [ ${#need[@]} -eq 0 ] && return 0
  say "Установка дополнительных пакетов: ${need[*]}"
  DEBIAN_FRONTEND=noninteractive apt-get update -q >/dev/null 2>&1 || true
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q "${need[@]}" >/dev/null 2>&1 \
    || echo "ПРЕДУПРЕЖДЕНИЕ: не поставлены пакеты ${need[*]}; связанные функции портала будут недоступны"
  return 0
}

# Недостающие системные пакеты на чистом Debian/Ubuntu: PostgreSQL (сервер и psql), python3-venv, rsync, curl,
# keepalived, iputils-ping, unixodbc. Ничего не ставится, если всё есть (или нет apt-get / задано NODUS_NO_APT=1); нужен интернет.
ensure_base_packages() {
  [ "${NODUS_NO_APT:-0}" = 1 ] && return 0
  command -v apt-get >/dev/null 2>&1 || return 0
  local need=()
  command -v psql >/dev/null 2>&1 || need+=(postgresql postgresql-client)
  command -v pg_isready >/dev/null 2>&1 || need+=(postgresql-client)
  if [ -n "${PYTHON:-}" ]; then "$PYTHON" -c 'import ensurepip, venv' >/dev/null 2>&1 || need+=(python3-venv); fi
  command -v rsync >/dev/null 2>&1 || need+=(rsync)
  command -v curl >/dev/null 2>&1 || need+=(curl)
  command -v runuser >/dev/null 2>&1 || need+=(util-linux)
  # для пары узлов (общий адрес и проверка соседей из портала): без них «Включить общий адрес» не сработает
  command -v keepalived >/dev/null 2>&1 || need+=(keepalived)
  command -v ping >/dev/null 2>&1 || need+=(iputils-ping)
  command -v arping >/dev/null 2>&1 || need+=(iputils-arping)
  [ ${#need[@]} -eq 0 ] && return 0
  say "Установка недостающих пакетов: ${need[*]}"
  DEBIAN_FRONTEND=noninteractive apt-get update -q || true
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q "${need[@]}" \
    || die "не удалось поставить пакеты ${need[*]}: проверьте интернет или поставьте их вручную"
  # сервер PostgreSQL, поставленный только что, запускается сам; на всякий случай
  systemctl start postgresql >/dev/null 2>&1 || true
  sleep 3
}

# Asterisk настраивается, только если он установлен (команда asterisk) и используется systemd.
# Отключить: --no-asterisk.
asterisk_present() { [ "${WITH_ASTERISK:-1}" -eq 1 ] && [ "${SYSTEMD:-1}" -eq 1 ] && command -v asterisk >/dev/null 2>&1; }

# Если Asterisk 22 или драйвер ODBC для PostgreSQL не установлены, ставит их: драйвер ODBC из apt, Asterisk
# из apt, если там версия 22, иначе собирает из исходников (deploy/build-asterisk.sh, 15-30 минут).
# Нужен интернет. Если не вышло, установка продолжается без Asterisk (портал работает, звонков нет):
# выполните deploy/build-asterisk.sh отдельно, затем update.sh. Отключить всё это: --no-asterisk.
ensure_asterisk() {
  [ "${WITH_ASTERISK:-1}" -eq 1 ] && [ "${SYSTEMD:-1}" -eq 1 ] || return 0
  command -v apt-get >/dev/null 2>&1 || { echo "ПРЕДУПРЕЖДЕНИЕ: нет apt-get; поставьте вручную Asterisk 22, unixodbc, odbc-postgresql"; return 0; }
  local need=()
  command -v odbcinst >/dev/null 2>&1 || need+=(unixodbc)
  if command -v odbcinst >/dev/null 2>&1; then
    odbcinst -q -d 2>/dev/null | grep -qi postgres || need+=(odbc-postgresql)
  else
    need+=(odbc-postgresql)
  fi
  if [ ${#need[@]} -gt 0 ]; then
    say "Установка пакетов: ${need[*]}"
    DEBIAN_FRONTEND=noninteractive apt-get update -q || true
    DEBIAN_FRONTEND=noninteractive apt-get install -y -q "${need[@]}" \
      || echo "ПРЕДУПРЕЖДЕНИЕ: не удалось поставить ${need[*]}"
  fi
  if ! command -v asterisk >/dev/null 2>&1; then
    local cand
    cand=$(apt-cache policy asterisk 2>/dev/null | awk '/Candidate:/ {print $2}')
    cand=${cand#*:}  # без эпохи 1:
    if [ -n "$cand" ] && [ "$cand" != "(none)" ] && [ "${cand%%.*}" = "22" ]; then
      say "Установка Asterisk $cand из репозитория"
      DEBIAN_FRONTEND=noninteractive apt-get install -y -q asterisk \
        || echo "ПРЕДУПРЕЖДЕНИЕ: apt не смог поставить asterisk"
      command -v asterisk >/dev/null 2>&1 && systemctl stop asterisk.service 2>/dev/null || true
    fi
  fi
  if ! command -v asterisk >/dev/null 2>&1; then
    say "В репозитории нет Asterisk 22: собираю из исходников (15-30 минут)"
    bash "${SRC:-.}/deploy/build-asterisk.sh" \
      || echo "ПРЕДУПРЕЖДЕНИЕ: Asterisk не собран; продолжаю без него. Запустите deploy/build-asterisk.sh отдельно и затем update.sh"
  fi
  return 0
}

# $1 prefix, $2 etc. Записывает конфигурацию Asterisk и подключает службу AGI.
setup_asterisk() {
  local ast=/etc/asterisk
  if [ ! -d "$ast/.pre-nodus" ]; then  # прежние файлы сохраняются один раз
    mkdir -p "$ast/.pre-nodus"
    cp -a "$ast"/*.conf "$ast/.pre-nodus/" 2>/dev/null || true
  fi
  bash "$1/app/deploy/asterisk-setup.sh" --env "$2/nodus.env"
  sed "s|@ETC@|$2|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-agi.service" > /etc/systemd/system/nodus-agi.service
  mkdir -p /etc/systemd/system/asterisk.service.d  # записи доступны группе nodus (чистка по сроку)
  printf '[Service]\nUMask=0002\n' > /etc/systemd/system/asterisk.service.d/nodus.conf
  systemctl daemon-reload
  systemctl enable nodus-agi.service >/dev/null 2>&1
  # на резервном узле службы не работают (NODUS_STANDBY=1): запуск и сразу остановка Asterisk
  # обрывали бы его загрузку (аварийное завершение по тайм-ауту)
  [ "${NODUS_STANDBY:-0}" = 1 ] && return 0
  systemctl restart nodus-agi.service
  systemctl try-restart nodus.service 2>/dev/null || true  # портал подхватывает секрет AMI (музыка, оповещение)
  systemctl restart asterisk.service 2>/dev/null || true
}

# Папки данных портала: служба работает от пользователя nodus и не может создать их в /var/lib сама
# (модель расшифровки, голосовая почта, прошивки, копии). Вызывается из install.sh и update.sh.
ensure_data_dirs() {
  id nodus >/dev/null 2>&1 || return 0
  mkdir -p /var/lib/nodus/stt /var/lib/nodus/voicemail /var/lib/nodus/firmware /var/lib/nodus/backups
  chown nodus:nodus /var/lib/nodus /var/lib/nodus/stt /var/lib/nodus/voicemail /var/lib/nodus/firmware /var/lib/nodus/backups
  chmod 755 /var/lib/nodus  # Asterisk читает звуки из подпапки, ему нужен проход
  chmod 700 /var/lib/nodus/backups
}

# Помощник «применить сеть из портала»: $1 prefix, $2 etc. Только для systemd.
install_apply_helper() {
  [ "${SYSTEMD:-1}" -eq 1 ] || return 0
  mkdir -p /var/lib/nodus-apply /var/lib/nodus-apply-state
  chown nodus:nodus /var/lib/nodus-apply; chmod 700 /var/lib/nodus-apply
  mkdir -p /var/lib/nodus-apply/files; chown nodus:nodus /var/lib/nodus-apply/files; chmod 700 /var/lib/nodus-apply/files
  chown root:root /var/lib/nodus-apply-state; chmod 755 /var/lib/nodus-apply-state
  sed "s|@ETC@|$2|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-apply.service" > /etc/systemd/system/nodus-apply.service
  cp "$1/app/deploy/nodus-apply.path" /etc/systemd/system/nodus-apply.path
  # служба портала обновляется вместе с программой (сертификат из базы, HTTPS при запуске)
  if [ -f /etc/systemd/system/nodus.service ]; then
    sed "s|@ETC@|$2|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus.service" > /etc/systemd/system/nodus.service
  fi
  sed "s|@ETC@|$2|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-net-guard.service" > /etc/systemd/system/nodus-net-guard.service
  sed "s|@ETC@|$2|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-vip-guard.service" > /etc/systemd/system/nodus-vip-guard.service
  if [ -f "$1/app/deploy/nodus-provision.service" ]; then
    sed "s|@ETC@|$2|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-provision.service" > /etc/systemd/system/nodus-provision.service
    systemctl enable nodus-provision.service >/dev/null 2>&1 || true
  else
    systemctl disable --now nodus-provision.service >/dev/null 2>&1 || true
    rm -f "$2/web-ports.ready"
  fi
  sed "s|@ETC@|$2|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-fw.service" > /etc/systemd/system/nodus-fw.service
  # после перезагрузки: неподтверждённая версия Asterisk не висит бесконечно (откат по сроку)
  sed "s|@ETC@|$2|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-ast-boot.service" > /etc/systemd/system/nodus-ast-boot.service
  # разбор дампов падений Asterisk: путь включается из портала (действие cores-on)
  sed "s|@ETC@|$2|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-cores.service" > /etc/systemd/system/nodus-cores.service
  cp "$1/app/deploy/nodus-cores.path" /etc/systemd/system/nodus-cores.path
  systemctl daemon-reload
  systemctl enable nodus-net-guard.service >/dev/null 2>&1 || true
  systemctl enable nodus-vip-guard.service >/dev/null 2>&1 || true
  systemctl enable nodus-fw.service >/dev/null 2>&1 || true
  systemctl enable nodus-ast-boot.service >/dev/null 2>&1 || true
  systemctl enable --now nodus-apply.path >/dev/null 2>&1 || true
}

# Команда nodus-ha (два узла). $1 prefix.
install_ha_tool() {
  sed "s|@PREFIX@|$1|g" "$1/app/deploy/nodus-ha" > "$1/nodus-ha"
  chmod 755 "$1/nodus-ha"
  ln -sf "$1/nodus-ha" /usr/local/bin/nodus-ha 2>/dev/null || true
  # запуск резервным при загрузке, если сосед уже главный (работает только при наличии ha.conf)
  if [ "${SYSTEMD:-1}" -eq 1 ] && [ -d /etc/systemd/system ]; then
    sed "s|@ETC@|${ETC:-/etc/nodus}|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-ha-boot.service" > /etc/systemd/system/nodus-ha-boot.service
    mkdir -p /etc/systemd/system/postgresql@.service.d
    cp "$1/app/deploy/postgresql-ha-boot.conf" /etc/systemd/system/postgresql@.service.d/nodus-ha-boot.conf
    systemctl daemon-reload 2>/dev/null || true
    sed "s|@ETC@|${ETC:-/etc/nodus}|g; s|@PREFIX@|$1|g" "$1/app/deploy/nodus-ha-handover.service" > /etc/systemd/system/nodus-ha-handover.service
    systemctl daemon-reload 2>/dev/null || true
    systemctl enable nodus-ha-boot.service nodus-ha-handover.service >/dev/null 2>&1 || true
    systemctl start nodus-ha-handover.service >/dev/null 2>&1 || true
  fi
}

# Папка резервных копий из настройки backup.dir: владелец nodus, доступ только ему. $1 — файл nodus.env.
prepare_backup_dir() {
  local dir
  dir=$( (load_env "$1"; psql "${NODUS_MIGRATE_URL/+psycopg/}" -tAc "select value #>> '{}' from settings where key='backup.dir'") 2>/dev/null || true)
  [ -n "$dir" ] || return 0
  mkdir -p "$dir"
  id nodus >/dev/null 2>&1 && chown nodus "$dir"
  chmod 700 "$dir"
}

# Доступ службы портала к журналам (раздел «Обслуживание»): systemd-journal и группа asterisk;
# в logger.conf Asterisk добавляется файл full, который читает портал. Вступает в силу при
# перезапуске службы nodus.
grant_log_access() {
  [ "${SYSTEMD:-1}" -eq 1 ] || return 0
  id nodus >/dev/null 2>&1 || return 0
  for g in systemd-journal adm asterisk; do
    getent group "$g" >/dev/null 2>&1 && usermod -aG "$g" nodus 2>/dev/null || true
  done
  if [ -f /etc/asterisk/logger.conf ] && ! grep -Eq '^[[:space:]]*full[[:space:]]*=>' /etc/asterisk/logger.conf; then
    if grep -q '^\[logfiles\]' /etc/asterisk/logger.conf; then
      sed -i '/^\[logfiles\]/a full => notice,warning,error,verbose' /etc/asterisk/logger.conf
    else
      printf '\n[logfiles]\nfull => notice,warning,error,verbose\n' >> /etc/asterisk/logger.conf
    fi
    command -v asterisk >/dev/null 2>&1 && asterisk -rx "logger reload" >/dev/null 2>&1 || true
  fi
}

# Ротация журналов Asterisk: без неё full и messages растут бесконечно (при потоке отказов
# регистрации — сотни мегабайт за недели). Раз в сутки или при размере больше 100 МБ, хранится
# 7 архивов; после ротации Asterisk переоткрывает файлы командой «logger reload».
install_log_rotation() {
  [ "${SYSTEMD:-1}" -eq 1 ] || return 0
  [ -d /etc/logrotate.d ] || { echo "ПРЕДУПРЕЖДЕНИЕ: logrotate не установлен, журналы Asterisk не ротируются" >&2; return 0; }
  cat > /etc/logrotate.d/nodus-asterisk <<'ROT'
/var/log/asterisk/full /var/log/asterisk/messages {
    daily
    maxsize 100M
    rotate 7
    missingok
    notifempty
    compress
    delaycompress
    create 0640 asterisk asterisk
    sharedscripts
    postrotate
        /usr/sbin/asterisk -rx 'logger reload' >/dev/null 2>&1 || true
    endscript
}
ROT
  chmod 644 /etc/logrotate.d/nodus-asterisk
}

# Права по результатам проверки безопасности: каталог настроек не доступен на запись группе,
# копии базы (в них хэши паролей и зашифрованные секреты) читает только владелец.
# $1 — ДИР копий обновлений (по умолчанию /opt/nodus/backups).
harden_permissions() {
  [ -d "${ETC:-/etc/nodus}" ] && chmod 755 "${ETC:-/etc/nodus}" 2>/dev/null || true
  local d="${1:-/opt/nodus/backups}"
  [ -d "$d" ] && find "$d" -name db.dump -exec chmod 600 {} + 2>/dev/null || true
  # прежние файлы Asterisk, сохранённые при первой установке
  chmod 750 "${AST_ETC:-/etc/asterisk}/.pre-nodus" 2>/dev/null || true
  chmod g-w,o-rwx "${AST_ETC:-/etc/asterisk}"/.pre-nodus/* 2>/dev/null || true
  return 0
}

# Лишние службы, слушающие сеть: mDNS (avahi) станции не нужен.
disable_unneeded_services() {
  [ "${SYSTEMD:-1}" -eq 1 ] || return 0
  local u
  for u in avahi-daemon.socket avahi-daemon.service; do
    systemctl list-unit-files "$u" >/dev/null 2>&1 && systemctl disable --now "$u" >/dev/null 2>&1 || true
  done
  return 0
}
