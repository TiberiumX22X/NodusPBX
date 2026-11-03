#!/usr/bin/env bash
# Сборка и установка Asterisk 22 из исходников (для систем, где в репозитории нет Asterisk 22:
# Debian 13, Ubuntu 24.04). Запуск от root (sudo не нужен):  ./deploy/build-asterisk.sh [--version 22.5.2] [--jobs N] [--force]
# Нужен интернет (пакеты apt, исходники с GitHub, pjproject при сборке). Время: 15-30 минут.
# Без интернета для исходников: архив Asterisk и pjproject/jansson лежат в deploy/asterisk-src
# (скрипт берёт их сам). Свой архив: ASTERISK_TARBALL=/путь/asterisk-22.x.y.tar.gz,
# свой каталог внешних модулей: ASTERISK_EXTERNALS_CACHE=/путь (pjproject-*.tar.bz2, jansson-*.tar.bz2).
# Ставит: /usr/sbin/asterisk, модули в /usr/lib/asterisk, службу systemd asterisk (пользователь asterisk).
# Конфигурацию Asterisk записывает не этот скрипт, а install.sh/update.sh (asterisk-setup.sh).
set -euo pipefail

VERSION=${ASTERISK_VERSION:-22.5.2}
JOBS=$(nproc 2>/dev/null || echo 2)
SRCDIR=/usr/src
FORCE=0
while [ $# -gt 0 ]; do
  case "$1" in
    --version) VERSION=$2; shift 2 ;;
    --jobs) JOBS=$2; shift 2 ;;
    --src) SRCDIR=$2; shift 2 ;;
    --force) FORCE=1; shift ;;
    -h|--help) sed -n 2,8p "$0"; exit 0 ;;
    *) echo "Неизвестный параметр: $1" >&2; exit 2 ;;
  esac
done

HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
# shellcheck source=deploy/asterisk-common.sh
. "$HERE/asterisk-common.sh"
die() { echo "ОШИБКА: $*" >&2; exit 1; }
say() { echo "== $*"; }
[ "$(id -u)" -eq 0 ] || die "запускать от root"
MAJOR=${VERSION%%.*}

if [ "$FORCE" -eq 0 ] && command -v asterisk >/dev/null 2>&1; then
  have=$(asterisk -V 2>/dev/null | awk '{print $2}')
  if [ "${have%%.*}" = "$MAJOR" ]; then
    say "Asterisk $have уже установлен, сборка не нужна"
    exit 0
  fi
  say "Найден Asterisk ${have:-неизвестной версии}, будет установлен $VERSION поверх"
fi

command -v apt-get >/dev/null 2>&1 || die "нужен apt-get (Debian/Ubuntu); на другой системе соберите Asterisk вручную"

say "Пакеты для сборки"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q "${AST_BUILD_PKGS[@]}"

say "Пользователь asterisk"
id asterisk >/dev/null 2>&1 || useradd --system --home-dir /var/lib/asterisk --shell /usr/sbin/nologin \
  --user-group asterisk

mkdir -p "$SRCDIR"
if [ -z "${ASTERISK_TARBALL:-}" ] && [ -s "$HERE/asterisk-src/asterisk-$VERSION.tar.gz" ]; then
  ASTERISK_TARBALL=$HERE/asterisk-src/asterisk-$VERSION.tar.gz
fi
EXT=${ASTERISK_EXTERNALS_CACHE:-}
if [ -z "$EXT" ] && [ -d "$HERE/asterisk-src" ]; then EXT=$HERE/asterisk-src; fi
TARBALL=${ASTERISK_TARBALL:-$SRCDIR/asterisk-$VERSION.tar.gz}
if [ -z "${ASTERISK_TARBALL:-}" ] && [ ! -s "$TARBALL" ]; then
  say "Скачивание Asterisk $VERSION"
  curl -fL --retry 3 -o "$TARBALL.part" \
    "https://github.com/asterisk/asterisk/releases/download/$VERSION/asterisk-$VERSION.tar.gz"
  mv "$TARBALL.part" "$TARBALL"
fi
[ -s "$TARBALL" ] || die "нет архива $TARBALL"
tar tzf "$TARBALL" >/dev/null || die "архив $TARBALL повреждён (удалите его и запустите снова)"

say "Распаковка"
TOP=$(tar tzf "$TARBALL" | awk -F/ 'NR==1 {print $1}')
rm -rf "${SRCDIR:?}/$TOP"
tar xzf "$TARBALL" -C "$SRCDIR"
cd "$SRCDIR/$TOP"

say "Настройка (configure)"
CFG_EXTRA=()
[ -n "$EXT" ] && CFG_EXTRA+=("--with-externals-cache=$EXT")
./configure "${AST_CONFIGURE_OPTS[@]}" "${CFG_EXTRA[@]}" > "$SRCDIR/asterisk-configure.log" 2>&1 \
  || { tail -30 "$SRCDIR/asterisk-configure.log"; die "configure не прошёл (журнал $SRCDIR/asterisk-configure.log)"; }

say "Выбор модулей"
make menuselect.makeopts > /dev/null 2>&1
ENABLE=(); for m in "${AST_MENU_ENABLE[@]}"; do ENABLE+=(--enable "$m"); done
menuselect/menuselect "${ENABLE[@]}" menuselect.makeopts > /dev/null 2>&1 || true

say "Сборка (make -j$JOBS), это самый долгий шаг"
make -j"$JOBS" > "$SRCDIR/asterisk-build.log" 2>&1 \
  || { tail -40 "$SRCDIR/asterisk-build.log"; die "сборка не прошла (журнал $SRCDIR/asterisk-build.log)"; }

say "Установка"
make install > "$SRCDIR/asterisk-install.log" 2>&1 \
  || { tail -30 "$SRCDIR/asterisk-install.log"; die "make install не прошёл (журнал $SRCDIR/asterisk-install.log)"; }
ldconfig

# образцы конфигурации (cdr.conf, queues.conf, pjsip_notify.conf …) для asterisk-setup.sh
mkdir -p /usr/share/asterisk-samples
for f in configs/samples/*.sample; do cp "$f" "/usr/share/asterisk-samples/$(basename "$f" .sample)"; done

# Нужные для NodusPBX модули должны быть на месте.
MODS=/usr/lib/asterisk/modules
missing=()
for m in "${AST_REQUIRED_MODULES[@]}"; do
  [ -f "$MODS/$m.so" ] || missing+=("$m")
done
[ ${#missing[@]} -eq 0 ] || die "не собраны модули: ${missing[*]} (смотрите $SRCDIR/asterisk-build.log)"

say "Папки и права"
mkdir -p /etc/asterisk /var/lib/asterisk /var/log/asterisk /var/spool/asterisk /var/run/asterisk
chown -R asterisk:asterisk /var/lib/asterisk /var/log/asterisk /var/spool/asterisk
chown root:asterisk /etc/asterisk
chmod 755 /etc/asterisk
[ -f /etc/asterisk/logger.conf ] || cat > /etc/asterisk/logger.conf <<'LOG'
[general]

[logfiles]
console => notice,warning,error
messages => notice,warning,error
LOG

say "Служба systemd"
cat > /etc/systemd/system/asterisk.service <<'UNIT'
[Unit]
Description=Asterisk PBX
After=network.target postgresql.service

[Service]
Type=simple
User=asterisk
Group=asterisk
RuntimeDirectory=asterisk
ExecStart=/usr/sbin/asterisk -f -C /etc/asterisk/asterisk.conf
ExecReload=/usr/sbin/asterisk -rx 'core reload'
Restart=on-failure
LimitNOFILE=65536
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable asterisk.service >/dev/null 2>&1 || true

say "Готово: $(asterisk -V)"
