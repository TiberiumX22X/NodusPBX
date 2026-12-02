#!/bin/bash
# Записывает конфигурацию Asterisk для NodusPBX.
# Параметры: --etc ДИР (/etc/asterisk) --env ФАЙЛ (/etc/nodus/nodus.env) --sip-port N (5060)
#            --agi-port N (4573) --odbc-ini ФАЙЛ (/etc/odbc.ini) --tls-cert F --tls-key F --tls-port N
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
T="$HERE/asterisk"
ETC=/etc/asterisk ENVF=/etc/nodus/nodus.env SIP=5060 AGI= ODBC=/etc/odbc.ini TLSC= TLSK= TLSP=5061
SIPSET= TLSSET=  # порт, заданный параметром, сильнее настройки портала
while [ $# -gt 0 ]; do
  case "$1" in
    --etc) ETC=$2; shift 2;; --env) ENVF=$2; shift 2;; --sip-port) SIP=$2; SIPSET=1; shift 2;;
    --agi-port) AGI=$2; shift 2;; --odbc-ini) ODBC=$2; shift 2;;
    --tls-cert) TLSC=$2; shift 2;; --tls-key) TLSK=$2; shift 2;; --tls-port) TLSP=$2; TLSSET=1; shift 2;;
    *) echo "неизвестный параметр $1" >&2; exit 2;;
  esac
done
set -a; . "$ENVF"; set +a
if [ -z "${NODUS_AMI_SECRET:-}" ]; then  # секрет AMI создаётся один раз и остаётся в nodus.env
  NODUS_AMI_SECRET=$(head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')
  printf 'NODUS_AMI_SECRET=%s\n' "$NODUS_AMI_SECRET" >> "$ENVF"
fi
AMI_PORT=${NODUS_AMI_PORT:-5038}
[ -n "${NODUS_ASTERISK_DB_PASSWORD:-}" ] || { echo "в $ENVF нет NODUS_ASTERISK_DB_PASSWORD" >&2; exit 1; }
PGURL=${NODUS_MIGRATE_URL:-$NODUS_DATABASE_URL}; PGURL=${PGURL/+psycopg/}
getset() { psql "$PGURL" -tAc "select value from settings where key='$1'" 2>/dev/null | tr -d '\r' || true; }
portset() {  # порт из настройки портала: число 1-65535 или пусто
  local v; v=$(getset "$1" | tr -d '" ')
  case "$v" in ''|*[!0-9]*) return 0;; esac
  [ "$v" -ge 1 ] && [ "$v" -le 65535 ] && printf '%s' "$v"
  return 0
}
if [ -z "$AGI" ]; then  # порт AGI — настройка asterisk.agi_port, как её видит служба
  AGI=$(psql "$PGURL" -tAc "select value from settings where key='asterisk.agi_port'" 2>/dev/null | tr -d '" ' || true)
  [ -n "$AGI" ] || AGI=4573
fi
url=${NODUS_DATABASE_URL#*@}            # host:port/db
hostport=${url%%/*}; DBNAME=${url#*/}; DBNAME=${DBNAME%%\?*}
DBHOST=${hostport%%:*}; DBPORT=5432
[ "$hostport" != "$DBHOST" ] && DBPORT=${hostport##*:}
[ -n "$DBHOST" ] || DBHOST=127.0.0.1
if [ -z "$SIPSET" ]; then UDPP=$(portset sip.udp_port); [ -n "$UDPP" ] && SIP=$UDPP; fi
if [ -z "$TLSSET" ]; then P=$(portset sip.tls_port); [ -n "$P" ] && TLSP=$P; fi
TCPV=$(getset sip.tcp_port | tr -d '" ')
if [ -n "$SIPSET" ]; then TCPP=$SIP   # проверочный запуск: один порт на UDP и TCP
elif [ "$TCPV" = "0" ]; then TCPP=0
else TCPP=$(portset sip.tcp_port); [ -n "$TCPP" ] || TCPP=$SIP; fi
mkdir -p "$ETC"
esc() { printf '%s' "$1" | sed 's/[&|\\]/\\&/g'; }
render() {  # $1 шаблон, $2 результат
  sed "s|@DBPASS@|$(esc "$NODUS_ASTERISK_DB_PASSWORD")|g; s|@DBHOST@|$DBHOST|g; s|@DBPORT@|$DBPORT|g; \
       s|@DBNAME@|$DBNAME|g; s|@SIP_PORT@|$SIP|g; s|@AGI_PORT@|$AGI|g; s|@AMI_PORT@|$AMI_PORT|g; s|@AMI_SECRET@|$NODUS_AMI_SECRET|g" "$1" > "$2"
}
for f in res_odbc sorcery extconfig confbridge modules extensions manager http; do render "$T/$f.conf.tpl" "$ETC/$f.conf"; done
render "$T/pjsip.conf.tpl" "$ETC/pjsip.conf"
if [ "$TCPP" != "0" ]; then
  sed "s|@TCP_PORT@|$TCPP|g" "$T/tcp.tpl" > "$ETC/.tcp.part"
else
  : > "$ETC/.tcp.part"
fi
python3 - "$ETC/pjsip.conf" "$ETC/.tcp.part" <<'P'
import sys
p, t = sys.argv[1:]
s = open(p).read().replace("@TCP@", open(t).read())
open(p, "w").write(s)
P
rm -f "$ETC/.tcp.part"
sed -i "s|@UDP_PORT@|$SIP|g" "$ETC/pjsip.conf"
# сертификат станции (портал, «Обслуживание → Сертификаты»): копируется туда, где его читает Asterisk
NTLS=$(dirname "$ENVF")/tls
if [ -z "$TLSC" ] && [ -s "$NTLS/cert.pem" ] && [ -s "$NTLS/key.pem" ]; then
  mkdir -p "$ETC/keys"
  cp "$NTLS/cert.pem" "$ETC/keys/nodus-cert.pem"; cp "$NTLS/key.pem" "$ETC/keys/nodus-key.pem"
  chmod 640 "$ETC/keys/nodus-cert.pem" "$ETC/keys/nodus-key.pem"
  chown asterisk:asterisk "$ETC/keys/nodus-cert.pem" "$ETC/keys/nodus-key.pem" 2>/dev/null || true
  TLSC="$ETC/keys/nodus-cert.pem"; TLSK="$ETC/keys/nodus-key.pem"
fi
if [ -n "$TLSC" ] && [ -n "$TLSK" ]; then
  sed "s|@TLS_PORT@|$TLSP|g; s|@TLS_CERT@|$TLSC|g; s|@TLS_KEY@|$TLSK|g" "$T/tls.tpl" > "$ETC/.tls.part"
  python3 - "$ETC/pjsip.conf" "$ETC/.tls.part" <<'P'
import sys
p, t = sys.argv[1:]
s = open(p).read().replace("@TLS@", open(t).read())
open(p, "w").write(s)
P
  rm -f "$ETC/.tls.part"
else
  sed -i 's|@TLS@||' "$ETC/pjsip.conf"
fi
# Сеть: адрес привязки SIP, локальные сети, внешний адрес (NAT) и диапазон RTP — настройки network.*
python3 - "$ETC" "$(getset network.sip_bind)" "$(getset network.wan_address)" "$(getset network.local_nets)" \
  "$(getset network.rtp_start)" "$(getset network.rtp_end)" "$(getset sip.dscp_signaling)" <<'P'
import ipaddress, json, sys
etc, bind, wan, nets, r1, r2, dscp = sys.argv[1:]
def val(s, d):
    try:
        return json.loads(s) if s.strip() else d
    except ValueError:
        return d
def ip(s, d):
    try:
        return str(ipaddress.IPv4Address(str(s).strip()))
    except ValueError:
        return d
bind, wan = ip(val(bind, ""), "0.0.0.0"), val(wan, "")
wan = ip(wan, "") if wan else ""
good = []
for n in val(nets, []):
    try:
        good.append(str(ipaddress.IPv4Network(n, strict=False)))
    except ValueError:
        pass
lines = ["local_net=" + n for n in good]
if wan:
    lines += ["external_signaling_address=" + wan, "external_media_address=" + wan]
net = "\n".join(lines)
dscp = str(val(dscp, "cs0"))
if dscp not in ("cs0", "cs3", "af31", "cs5", "af41", "ef"):
    dscp = "cs0"
tos = "" if dscp == "cs0" else "tos=" + dscp
path = etc + "/pjsip.conf"
s = (open(path).read().replace("@SIP_BIND@", bind).replace("@NET@", net)
     .replace("@TOS@", tos))
open(path, "w").write(s)
try:
    a, b = int(val(r1, 10000)), int(val(r2, 20000))
    if not (1024 <= a < b <= 65535):
        raise ValueError
except (ValueError, TypeError):
    a, b = 10000, 20000
open(etc + "/rtp.conf", "w").write("[general]\nrtpstart=%d\nrtpend=%d\n" % (a, b))
P
render "$T/odbc.ini.tpl" "$ODBC"
chmod 640 "$ETC/res_odbc.conf" "$ETC/manager.conf" "$ODBC"
id asterisk >/dev/null 2>&1 && chown asterisk "$ETC/res_odbc.conf" "$ETC/manager.conf" "$ODBC" 2>/dev/null || true
# Папка записей: пишет Asterisk, читает и чистит NodusPBX (общая группа nodus, setgid)
REC=$(psql "$PGURL" -tAc "select value from settings where key='recordings.dir'" 2>/dev/null | tr -d '" ' || true)
if [ -n "$REC" ] && [ "$(id -u)" -eq 0 ]; then
  mkdir -p "$REC"
  id nodus >/dev/null 2>&1 && chgrp nodus "$REC"
  id asterisk >/dev/null 2>&1 && chown asterisk "$REC"
  chmod 2775 "$REC"
fi
# Файл заблокированных адресов SIP (подбор пароля): пишет портал (nodus), читает Asterisk
BANS="$ETC/pjsip_bans.conf"
if [ ! -f "$BANS" ]; then
  printf '; Заблокированные адреса: файл ведёт портал NodusPBX\n' > "$BANS"
fi
if [ "$(id -u)" -eq 0 ]; then
  id nodus >/dev/null 2>&1 && chown nodus "$BANS"
  id asterisk >/dev/null 2>&1 && chgrp asterisk "$BANS"
  chmod 640 "$BANS"
fi
# Подсказки BLF: список «номер → состояние» для кнопок телефонов, файл ведёт портал (nodus)
HINTS="$ETC/nodus_hints.conf"
[ -f "$HINTS" ] || printf '; Подсказки BLF: файл ведёт портал NodusPBX\n' > "$HINTS"
if [ "$(id -u)" -eq 0 ]; then
  id nodus >/dev/null 2>&1 && chown nodus "$HINTS"
  id asterisk >/dev/null 2>&1 && chgrp asterisk "$HINTS"
  chmod 644 "$HINTS"
fi
# Папка голосовых сообщений: пишет Asterisk (группа asterisk), читает и чистит NodusPBX
VMD=$(psql "$PGURL" -tAc "select value from settings where key='voicemail.dir'" 2>/dev/null | tr -d '" ' || true)
if [ -n "$VMD" ] && [ "$(id -u)" -eq 0 ]; then
  mkdir -p "$VMD"
  id nodus >/dev/null 2>&1 && chown nodus "$VMD"
  id asterisk >/dev/null 2>&1 && chgrp asterisk "$VMD"
  chmod 2775 "$VMD"
fi
# Папка голосовых файлов меню: пишет NodusPBX (пользователь nodus), читает Asterisk (группа asterisk)
SND=$(psql "$PGURL" -tAc "select value from settings where key='ivr.sounds_dir'" 2>/dev/null | tr -d '" ' || true)
if [ -n "$SND" ] && [ "$(id -u)" -eq 0 ]; then
  mkdir -p "$SND"
  id nodus >/dev/null 2>&1 && chown nodus "$SND"
  id asterisk >/dev/null 2>&1 && chgrp asterisk "$SND"
  chmod 2775 "$SND"
  # языковой пакет звуков (русский): папку ведёт портал, Asterisk находит её по ссылке
  mkdir -p "$SND/lang/ru"
  id nodus >/dev/null 2>&1 && chown -R nodus "$SND/lang"
  id asterisk >/dev/null 2>&1 && chgrp -R asterisk "$SND/lang"
  chmod 2775 "$SND/lang" "$SND/lang/ru"
  if [ -d /var/lib/asterisk/sounds ] && [ ! -e /var/lib/asterisk/sounds/ru ]; then
    ln -s "$SND/lang/ru" /var/lib/asterisk/sounds/ru
  fi
  # музыка на удержании: папка со ссылками на выбранные файлы (их ведёт портал)
  mkdir -p "$SND/moh"
  id nodus >/dev/null 2>&1 && chown nodus "$SND/moh"
  id asterisk >/dev/null 2>&1 && chgrp asterisk "$SND/moh"
  chmod 2775 "$SND/moh"
  # пока музыки нет, кладём секунду тишины: пустой класс отключает res_musiconhold до перезапуска
  if ! ls "$SND"/moh/*.wav >/dev/null 2>&1; then
    python3 -c "import sys,wave; w=wave.open(sys.argv[1],'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b'\\0\\0'*8000); w.close()" "$SND/moh/00-silence.wav"
    id nodus >/dev/null 2>&1 && chown nodus "$SND/moh/00-silence.wav"
  fi
  sed "s|@MOH_DIR@|$SND/moh|g" "$T/musiconhold.conf.tpl" > "$ETC/musiconhold.conf"
fi
# Основной файл Asterisk: служба стартует с -C asterisk.conf; без него Asterisk работает на встроенных
# настройках и каждая команда asterisk -rx жалуется. Существующий файл не трогаем.
if [ ! -f "$ETC/asterisk.conf" ]; then
  cat > "$ETC/asterisk.conf" <<'AC'
[directories](!)
astetcdir => /etc/asterisk
astmoddir => /usr/lib/asterisk/modules
astvarlibdir => /var/lib/asterisk
astdbdir => /var/lib/asterisk
astkeydir => /var/lib/asterisk
astdatadir => /var/lib/asterisk
astagidir => /var/lib/asterisk/agi-bin
astspooldir => /var/spool/asterisk
astrundir => /var/run/asterisk
astlogdir => /var/log/asterisk
astsbindir => /usr/sbin

[directories]
[options]
AC
fi
# Образцы остальных файлов (cdr.conf, queues.conf, pjsip_notify.conf, indications.conf …): без них часть модулей
# не загружается и в журнале десятки ошибок. Берутся только недостающие, готовые файлы NodusPBX не заменяются.
# Образцы кладёт build-asterisk.sh в /usr/share/asterisk-samples (или лежат в исходниках в /usr/src).
for SD in ${NODUS_AST_SAMPLES:-/usr/share/asterisk-samples /usr/src/asterisk-*/configs/samples}; do
  [ -d "$SD" ] || continue
  for F in "$SD"/*; do
    N=$(basename "$F"); N=${N%.sample}
    case "$N" in *.conf) ;; *) continue;; esac
    case "$N" in asterisk.conf|users.conf|cdr_odbc.conf|cdr_adaptive_odbc.conf|cel_odbc.conf|cel_pgsql.conf|cdr_pgsql.conf|\
      cdr_tds.conf|cel_tds.conf|cdr_mysql.conf|cdr_sqlite3_custom.conf|cel_sqlite3_custom.conf) continue;; esac
    [ -e "$ETC/$N" ] || cp "$F" "$ETC/$N"
  done
  # Retire only the unchanged vendor sample; preserve configured legacy accounts.
  for U in "$SD/users.conf.sample" "$SD/users.conf"; do
    if [ -f "$ETC/users.conf" ] && [ -f "$U" ] && cmp -s "$ETC/users.conf" "$U"; then
      if [ ! -e "$ETC/users.conf.nodus-sample" ]; then
        mv "$ETC/users.conf" "$ETC/users.conf.nodus-sample"
      fi
      break
    fi
  done
  break
done
if id asterisk >/dev/null 2>&1; then
  chgrp asterisk "$ETC"/*.conf 2>/dev/null || true
  for F in "$ETC"/*.conf; do [ -s "$F" ] && [ "$(stat -c %a "$F")" -lt 640 ] && chmod 640 "$F"; done 2>/dev/null || true
  # группа asterisk читает конфигурацию, но не пишет; чужим доступа нет (ари и pjsip были 664)
  for F in "$ETC"/*.conf; do [ -e "$F" ] && chmod g-w,o-rwx "$F"; done 2>/dev/null || true
fi
echo "Конфигурация Asterisk записана в $ETC"
