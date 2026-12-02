#!/usr/bin/env bash
# Помощник с правами root для портала. Портал кладёт файл-запрос в /var/lib/nodus-apply, systemd
# (nodus-apply.path) запускает этот скрипт. Выполняются только действия из белого списка:
#   apply-network  пересобрать конфигурацию Asterisk и перезапустить его
#   update         обновить из загруженного архива (подпись, распаковка, update.sh с автооткатом)
#   rollback       вернуть программу и базу к копии (метка вида 20261005-201500)
#   restore        восстановить базу из загруженной резервной копии
#   list           обновить список версий для отката
#   service-restart перезапустить службу из списка: nodus, nodus-agi, asterisk, postgresql, keepalived
#   reboot         перезагрузить сервер (через несколько секунд после ответа)
#   os-network     сменить IP/шлюз/DNS узла с автооткатом по таймеру (параметры files/os.json)
#   os-system      часовой пояс, имя хоста, серверы времени (параметры files/os.json)
#   os-confirm     подтвердить сетевую смену («всё работает»), отключить автооткат
#   os-revert      вернуть прежние сетевые настройки сейчас
#   fw-apply       загрузить правила сетевой защиты (nftables) с автооткатом (files/fw.nft, fw.json)
#   fw-confirm     подтвердить правила; fw-revert — снять их сейчас; fw-disable — выключить защиту
#   ast-build      собрать Asterisk новой версии рядом с работающим (/opt/asterisk/<версия>), в отдельном юните;
#   ast-switch     включить собранную версию Asterisk (ver, wait) с проверками и автооткатом; ast-confirm — подтвердить;
#                  ast-revert — вернуть прежнюю версию; ast-prepare — резервный узел пары: записать версию без
#                  перезапуска (nodus.ast_switch)
#   peer-ast       команда соседнему узлу пары по защищённому каналу (nodus.peer_channel, закрытый список)
#                  ast-drop — удалить собранную версию (не ту, на которую указывает /opt/asterisk/current)
#   cores-on       включить сбор дампов падений Asterisk (cores-off — выключить): nodus.cores_apply
#   tls-apply      сертификат из базы: записать на диск, включить/выключить HTTPS портала с проверкой
#                  (при неудаче возвращается прежнее состояние), обновить сертификат SIP TLS
#   archive-mount  подключить хранилище архива (SMB/NFS): fstab, учётные данные, проверка записи
#   archive-unmount отключить хранилище и убрать его из fstab
#   ha-create      главный узел: настроить пару (nodus-ha init + prepare), параметры из files/ha.json
#   ha-join        второй узел: ключи и пароли с главного, init, prepare, копия базы, keepalived
#   ha-start       включить keepalived (общий адрес) на этом узле
#   ha-switchover  плановое переключение (nodus-ha switchover)
#   ha-follow      бывший главный после переключения: следовать за новым главным и включить keepalived
#   ha-rejoin      вернуть узел в резерв: база узла стирается и заменяется копией (нужно wipe=true)
# Запрос не исполняется: из него берутся только проверенные поля (action, fp, stamp, restore_key).
# Файлы от портала (/var/lib/nodus-apply/files) копируются во временную папку root до использования,
# ссылки отвергаются. Итог — в /var/lib/nodus-apply-state/status.json (папка root, портал читает).
set -uo pipefail
ETC=${1:?etc}; PREFIX=${2:?prefix}
if [ -z "${NODUS_HELPER_COPY:-}" ]; then
  # update.sh заменяет программу целиком, поэтому помощник работает из своей копии
  SELF=$(mktemp /var/tmp/nodus-helper.XXXXXX); cp "$0" "$SELF"
  NODUS_HELPER_COPY=1 exec bash "$SELF" "$@"
fi
trap 'rm -f "$0"' EXIT

REQDIR=${NODUS_HELPER_REQ_DIR:-/var/lib/nodus-apply}
STDIR=${NODUS_HELPER_STATE:-/var/lib/nodus-apply-state}
REQ=$REQDIR/request
FILES=$REQDIR/files
LOG=$STDIR/last.log
PY=$PREFIX/venv/bin/python
HA=${NODUS_HELPER_HA:-$PREFIX/nodus-ha}   # команда управления парой узлов
read -r -a XARGS <<< "${NODUS_HELPER_UPDATE_ARGS:-}"   # дополнительные ключи update.sh/restore.sh (для проверок)
mkdir -p "$STDIR"; chmod 755 "$STDIR"

# ---- запрос: только проверенные поля ---------------------------------------------------------
read -r ACTION FP STAMP RKEY KSTA WIPE TLSON SVC AVER ASRC ASHA AWAIT PCMD VPARAM < <(python3 - "$REQ" <<'P'
import json, re, sys
try:
    d = json.load(open(sys.argv[1]))
except Exception:
    d = {}
def pick(key, rx):
    v = str(d.get(key, ""))
    return v if re.fullmatch(rx, v) else ""
action = pick("action", r"apply-network|update|rollback|restore|list|ha-create|ha-join|ha-start|ha-switchover|ha-follow|ha-rejoin|archive-mount|archive-unmount|tls-apply|service-restart|reboot|os-network|os-system|os-confirm|os-revert|vip-save|vip-activate|vip-deactivate|vip-confirm|vip-revert|fw-apply|fw-confirm|fw-revert|fw-disable|cores-on|cores-off|ast-build|ast-drop|ast-switch|ast-confirm|ast-revert|ast-prepare|peer-ast") or ("apply-network" if "fp" in d and "action" not in d else "")
vip = json.dumps(d.get("vip"), ensure_ascii=True).encode().hex()
vip = vip if isinstance(d.get("vip"), dict) and len(vip) <= 4096 else "-"
print(action or "-", pick("fp", r"[0-9a-f]{16}") or "-", pick("stamp", r"[0-9]{8}-[0-9]{6}") or "-",
      "1" if d.get("restore_key") is True else "0", "1" if d.get("keep_station") is True else "0", "1" if d.get("wipe") is True else "0",
      "on" if d.get("enable") is True else "off", pick("unit", r"nodus|nodus-agi|asterisk|postgresql|keepalived") or "-",
      pick("ver", r"22\.[0-9]{1,3}\.[0-9]{1,3}|legacy") or "-", pick("src", r"download|upload") or "-",
      pick("sha", r"[0-9a-f]{64}") or "-", pick("wait", r"[0-9]{3,4}") or "300",
      pick("pcmd", r"(build|prepare|drop)_22\.[0-9]{1,3}\.[0-9]{1,3}|confirm|revert|follow") or "-", vip)
P
)
rm -f "$REQ"   # символьная ссылка вместо файла просто удаляется
[ "$FP" = "-" ] && FP=""; [ "$STAMP" = "-" ] && STAMP=""

state() {  # $1 состояние, $2 сообщение
  python3 - "$STDIR/status.json" "$1" "$2" "$ACTION" "$FP" <<'P'
import json, os, sys, time
path, st, msg, action, fp = sys.argv[1:6]
d = {"state": st, "action": action, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "message": msg[-400:]}
old = {}
if os.path.exists(path):
    try:
        old = json.load(open(path))
    except Exception:
        old = {}
if action == "apply-network" and st == "ok" and fp:
    d["applied"] = fp
elif old.get("applied"):
    d["applied"] = old["applied"]
tmp = path + ".tmp"
open(tmp, "w").write(json.dumps(d, ensure_ascii=False))
os.replace(tmp, path)
P
  chmod 644 "$STDIR/status.json"
}

redact() { sed -E 's#(://[^:/@ ]+:)[^@ ]+@#\1***@#g'; }
run_logged() {  # выполняет команду, вывод — в журнал без паролей; код возврата — в $RC
  "$@" 2>&1 | redact >> "$LOG"; RC=${PIPESTATUS[0]}
}
finish() {  # $1 ok|failed, $2 сообщение
  [ "$1" = failed ] && set -- failed "$2 $(tail -n 3 "$LOG" 2>/dev/null | tr '\n' ' ')"
  state "$1" "$2"
  rm -rf "$W" "$FILES"/update.tar.gz "$FILES"/update.sig "$FILES"/restore.tar.gz "$FILES"/ha.json "$FILES"/archive.json "$FILES"/os.json "$FILES"/fw.nft "$FILES"/fw.json 2>/dev/null
  chmod 644 "$LOG" 2>/dev/null
  write_versions
  exit 0
}
stage_copy() {  # $1 имя в files/, $2 куда; ссылки и не-файлы отвергаются
  local src="$FILES/$1"
  [ -f "$src" ] && [ ! -L "$src" ] || return 1
  cp --no-dereference "$src" "$2" 2>/dev/null || return 1
  [ -f "$2" ] && [ ! -L "$2" ]
}
write_versions() {
  python3 - "$PREFIX" "$STDIR/versions.json" <<'P'
import json, os, re, sys
prefix, out = sys.argv[1:3]
b = os.path.join(prefix, "backups")
items = []
if os.path.isdir(b):
    for s in sorted(os.listdir(b)):
        if not re.fullmatch(r"\d{8}-\d{6}", s):
            continue
        app = os.path.join(b, s, "app")
        ver = build = None
        try:
            m = re.search(r'__version__\s*=\s*"([^"]+)"', open(os.path.join(app, "server/nodus/__init__.py")).read(4096))
            ver = m.group(1) if m else None
        except OSError:
            pass
        try:
            build = open(os.path.join(app, "BUILD")).read(100).strip() or None
        except OSError:
            pass
        items.append({"stamp": s, "version": ver, "build": build, "complete": os.path.isfile(os.path.join(b, s, "db.dump"))})
hist = []
try:
    hist = open(os.path.join(b, "history.log")).read().splitlines()[-20:]
except OSError:
    pass
tmp = out + ".tmp"
open(tmp, "w").write(json.dumps({"versions": items, "history": hist}, ensure_ascii=False))
os.replace(tmp, out)
os.chmod(out, 0o644)
P
}

os_apply() {  # модуль root-настроек ОС (в проверках — заглушка NODUS_HELPER_OS)
  export NODUS_ENV_FILE="$ETC/nodus.env"
  if [ -n "${NODUS_HELPER_OS:-}" ]; then "$NODUS_HELPER_OS" "$@"; return; fi
  ( cd "$PREFIX/app/server" 2>/dev/null || cd "$PREFIX/app"; PYTHONPATH="$PWD" "$PY" -m nodus.os_apply "$@" )
}

vip_cmd() {
  export NODUS_OS_STATE="$STDIR" NODUS_HA_CONF="$ETC/ha.conf"
  if [ -n "${NODUS_HELPER_VIP:-}" ]; then "$NODUS_HELPER_VIP" "$@"; return; fi
  ( cd "$PREFIX/app/server" 2>/dev/null || cd "$PREFIX/app"; PYTHONPATH="$PWD" "$PY" -m nodus.vip_apply "$@" )
}

fw_cmd() {  # модуль сетевой защиты от root (в проверках — заглушка NODUS_HELPER_FW)
  export NODUS_ENV_FILE="$ETC/nodus.env" NODUS_FW_DIR="$ETC"
  if [ -n "${NODUS_HELPER_FW:-}" ]; then "$NODUS_HELPER_FW" "$@"; return; fi
  ( cd "$PREFIX/app/server" 2>/dev/null || cd "$PREFIX/app"; PYTHONPATH="$PWD" "$PY" -m nodus.fw_apply "$@" )
}

cores_cmd() {  # дампы падений Asterisk от root (в проверках — заглушка NODUS_HELPER_CORES)
  if [ -n "${NODUS_HELPER_CORES:-}" ]; then "$NODUS_HELPER_CORES" "$@"; return; fi
  ( cd "$PREFIX/app/server" 2>/dev/null || cd "$PREFIX/app"; PYTHONPATH="$PWD" "$PY" -m nodus.cores_apply "$@" )
}

ast_cmd() {  # переключение версии Asterisk от root (в проверках — заглушка NODUS_HELPER_AST_SWITCH)
  export NODUS_OS_STATE="$STDIR"
  if [ -n "${NODUS_HELPER_AST_SWITCH:-}" ]; then "$NODUS_HELPER_AST_SWITCH" "$@"; return; fi
  ( cd "$PREFIX/app/server" 2>/dev/null || cd "$PREFIX/app"; PYTHONPATH="$PWD" "$PY" -m nodus.ast_switch "$@" )
}

peer_cmd() {  # канал управления соседним узлом (в проверках — заглушка NODUS_HELPER_PEER)
  if [ -n "${NODUS_HELPER_PEER:-}" ]; then "$NODUS_HELPER_PEER" "$@"; return; fi
  ( cd "$PREFIX/app/server" 2>/dev/null || cd "$PREFIX/app"; PYTHONPATH="$PWD" "$PY" -m nodus.peer_channel "$@" )
}

nodus_cli() {  # служебные команды nodus.cli с окружением службы (в проверках — заглушка)
  if [ -n "${NODUS_HELPER_CLI:-}" ]; then "$NODUS_HELPER_CLI" "$@"; return; fi
  ( set -a; . "$ETC/nodus.env"; set +a; export NODUS_ENV_FILE="$ETC/nodus.env"; cd "$PREFIX/app" && "$PY" -m nodus.cli "$@" )
}

ka_enable() {  # конфигурация keepalived из ha.conf и запуск; код возврата — в $RC
  local conf=${NODUS_HELPER_KEEPALIVED:-/etc/keepalived/keepalived.conf}
  if $HA keepalived-conf > "$conf.new" 2>>"$LOG" && mv "$conf.new" "$conf"; then
    run_logged systemctl enable --now keepalived
  else
    rm -f "$conf.new"; RC=1
  fi
}

MP=${NODUS_HELPER_MOUNTPOINT:-/mnt/nodus-archive}
FSTAB=${NODUS_HELPER_FSTAB:-/etc/fstab}
ACRED=${NODUS_HELPER_CRED:-$ETC/archive.cred}
fstab_drop() {  # убрать наши строки (маркер и следующая строка) из fstab
  [ -f "$FSTAB" ] || return 0
  awk '/^# nodus-archive$/ {skip=1; next} skip {skip=0; next} {print}' "$FSTAB" > "$FSTAB.new" && cat "$FSTAB.new" > "$FSTAB"
  rm -f "$FSTAB.new"
}
umount_mp() { if mountpoint -q "$MP" 2>/dev/null; then run_logged umount "$MP"; fi; }

W=$(mktemp -d /var/tmp/nodus-job.XXXXXX)
: > "$LOG"
[ "$ACTION" = "-" ] && ACTION=""
[ -n "$ACTION" ] || { ACTION=unknown; finish failed "Недопустимое действие в запросе"; }

state running "Выполняется"
case "$ACTION" in
  apply-network)
    run_logged systemctl restart nodus-provision.service
    [ "$RC" -eq 0 ] || finish failed "Не удалось перезапустить HTTP-автонастройку:"
    AEC=${NODUS_AST_ETC:-/etc/asterisk}
    ast_sum() { cat "$AEC"/*.conf "$AEC"/keys/* /etc/odbc.ini 2>/dev/null | sha256sum; }
    BEFORE=$(ast_sum)
    run_logged bash "$PREFIX/app/deploy/asterisk-setup.sh" --env "$ETC/nodus.env"
    if [ "$RC" -eq 0 ]; then
      # Asterisk перезапускается только если файлы изменились (или он не работает): звонки не рвём зря
      if [ "$BEFORE" != "$(ast_sum)" ] || ! systemctl is-active --quiet asterisk.service; then
        run_logged systemctl restart asterisk.service
      else
        echo "== Настройки Asterisk не изменились: перезапуск не нужен" >> "$LOG"
      fi
    fi
    if [ "$RC" -eq 0 ]; then finish ok "Применено"; else finish failed "Не удалось применить:"; fi ;;

  update)
    stage_copy update.tar.gz "$W/u.tar.gz" || finish failed "Файл обновления не найден"
    PUB="$PREFIX/app/deploy/release.pub"
    echo "== [3%] Проверка подписи и файла обновления" >> "$LOG"
    if [ -s "$PUB" ]; then
      stage_copy update.sig "$W/u.sig" || finish failed "Нужна подпись обновления (.sig)"
      run_logged "$PY" -m nodus.release verify "$PUB" "$W/u.tar.gz" "$W/u.sig"
      [ "$RC" -eq 0 ] || finish failed "Проверка подписи не пройдена:"
    fi
    echo "== [6%] Распаковка архива" >> "$LOG"
    SRC=$("$PY" -m nodus.release extract "$W/u.tar.gz" "$W/src" 2>>"$LOG") || finish failed "Архив не распакован:"
    [ -f "$SRC/deploy/update.sh" ] || finish failed "В архиве нет deploy/update.sh"
    run_logged bash "$SRC/deploy/update.sh" --prefix "$PREFIX" --etc "$ETC" "${XARGS[@]}"
    if [ "$RC" -eq 0 ]; then
      # архив нужен для второго узла пары: помощник стирает файлы запроса, поэтому копия хранится здесь
      cp "$W/u.tar.gz" "$STDIR/kept-update.tar.gz" 2>/dev/null && chmod 644 "$STDIR/kept-update.tar.gz"
      if [ -f "$W/u.sig" ]; then cp "$W/u.sig" "$STDIR/kept-update.sig" && chmod 644 "$STDIR/kept-update.sig"
      else rm -f "$STDIR/kept-update.sig"; fi
      finish ok "Обновление выполнено"
    else finish failed "Обновление не удалось (выполнен автооткат):"; fi ;;

  rollback)
    [ -n "$STAMP" ] || finish failed "Не указана копия для отката"
    cp -a "$PREFIX/app" "$W/app" || finish failed "Не удалось подготовить откат"
    run_logged bash "$W/app/deploy/update.sh" --rollback "$STAMP" --prefix "$PREFIX" --etc "$ETC" "${XARGS[@]}"
    if [ "$RC" -eq 0 ]; then finish ok "Откат выполнен"; else finish failed "Откат не удался:"; fi ;;

  restore)
    stage_copy restore.tar.gz "$W/r.tar.gz" || finish failed "Файл копии не найден"
    cp -a "$PREFIX/app" "$W/app" || finish failed "Не удалось подготовить восстановление"
    OPTS=(); [ "$RKEY" = 1 ] && OPTS=(--restore-key); [ "$KSTA" = 1 ] && OPTS+=(--keep-station)
    run_logged bash "$W/app/deploy/restore.sh" "$W/r.tar.gz" "${OPTS[@]}" --prefix "$PREFIX" --etc "$ETC" "${XARGS[@]}"
    if [ "$RC" -eq 0 ]; then finish ok "База восстановлена из копии"; else finish failed "Восстановление не удалось:"; fi ;;

  list)
    finish ok "Список версий обновлён" ;;

  service-restart)
    [ "$SVC" != "-" ] || finish failed "Служба не из списка допустимых"
    run_logged systemctl restart "$SVC.service"
    if [ "$RC" -eq 0 ]; then
      sleep "${NODUS_HELPER_SVC_WAIT:-2}"
      run_logged systemctl is-active --quiet "$SVC.service"
    fi
    if [ "$RC" -eq 0 ]; then finish ok "Служба $SVC перезапущена"; else finish failed "Служба $SVC не запустилась после перезапуска:"; fi ;;

  reboot)
    # отдельный таймер systemd: фоновая команда внутри этой службы убивается при её завершении
    if command -v systemd-run >/dev/null 2>&1 && [ -z "${NODUS_HELPER_NO_SYSTEMD_RUN:-}" ]; then
      run_logged systemd-run --quiet --on-active="${NODUS_HELPER_REBOOT_WAIT:-5}s" \
        --unit="nodus-reboot-$(date +%s)" systemctl reboot \
        || finish failed "Не удалось запланировать перезагрузку:"
    else
      ( sleep "${NODUS_HELPER_REBOOT_WAIT:-5}"; systemctl reboot ) >/dev/null 2>&1 \
        </dev/null & disown 2>/dev/null || true
    fi
    finish ok "Сервер перезагружается: портал станет доступен через 1–3 минуты" ;;

  tls-apply)
    NPORT=$(grep -m1 '^NODUS_PORT=' "$ETC/nodus.env" | cut -d= -f2-); NPORT=${NPORT:-8000}
    PRE=$(nodus_cli tls-enable "$TLSON" 2>>"$LOG") || finish failed "Не удалось записать сертификат:"
    asterisk_tls() { [ -x "$PREFIX/app/deploy/asterisk-setup.sh" ] && command -v asterisk >/dev/null 2>&1 \
      && run_logged bash "$PREFIX/app/deploy/asterisk-setup.sh" --env "$ETC/nodus.env" && run_logged systemctl restart asterisk.service; }
    run_logged systemctl restart nodus.service
    RPORT=$(sed -n 's/^NODUS_PORT=\([0-9][0-9]*\)$/\1/p' "$ETC/tls/uvicorn.env" | head -n1)
    NPORT=${RPORT:-$NPORT}
    if [ "$TLSON" = on ]; then URLS="https://127.0.0.1:$NPORT/api/health"; else URLS="http://127.0.0.1:$NPORT/api/health"; fi
    OK=0
    for _ in $(seq 1 "${NODUS_HELPER_TLS_WAIT:-20}"); do
      if curl -fsk -o /dev/null "$URLS" 2>/dev/null; then OK=1; break; fi
      sleep 1
    done
    if [ "$OK" -eq 1 ]; then
      asterisk_tls || true
      finish ok "$([ "$TLSON" = on ] && echo "HTTPS включён" || echo "HTTPS выключен")"
    fi
    # не поднялся: возвращаем прежнее состояние
    echo "Портал не ответил после смены HTTPS, возвращаю прежнее состояние" >> "$LOG"
    nodus_cli tls-enable "$PRE" >>"$LOG" 2>&1
    run_logged systemctl restart nodus.service
    finish failed "Не удалось включить HTTPS: портал не ответил, прежнее состояние возвращено." ;;

  os-network|os-system)
    stage_copy os.json "$W/os.json" || finish failed "Не найдены параметры настроек ОС"
    OSCMD=${ACTION#os-}
    OUT=$(os_apply "$OSCMD" "$W/os.json" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  os-confirm|os-revert)
    OUT=$(os_apply "${ACTION#os-}" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  vip-save|vip-activate|vip-deactivate)
    [ "$VPARAM" != "-" ] || finish failed "Не найдены параметры общего IP"
    "$PY" - "$VPARAM" "$W/vip.json" <<'P'
import sys
from pathlib import Path
Path(sys.argv[2]).write_bytes(bytes.fromhex(sys.argv[1]))
P
    [ "$?" -eq 0 ] || finish failed "Не удалось прочитать параметры общего IP"
    OUT=$(vip_cmd "${ACTION#vip-}" "$W/vip.json" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  vip-confirm|vip-revert)
    OUT=$(vip_cmd "${ACTION#vip-}" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  fw-apply)
    stage_copy fw.nft "$W/fw.nft" && stage_copy fw.json "$W/fw.json" || finish failed "Не найдены правила сетевой защиты"
    OUT=$(fw_cmd apply "$W/fw.nft" "$W/fw.json" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  fw-confirm|fw-revert|fw-disable)
    OUT=$(fw_cmd "${ACTION#fw-}" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  cores-on|cores-off)
    OUT=$(cores_cmd "${ACTION#cores-}" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  ast-build)
    [ "$AVER" != "-" ] && [ "$ASRC" != "-" ] || finish failed "Не указана версия или источник"
    ABUILD=${NODUS_HELPER_AST_BUILD:-$PREFIX/app/deploy/ast-build.sh}
    UNIT=nodus-ast-build
    # отдельный юнит: сборка идёт десятки минут и не должна задерживать остальные действия помощника
    if [ -z "${NODUS_HELPER_NO_SYSTEMD_RUN:-}" ] && command -v systemd-run >/dev/null 2>&1; then
      systemctl is-active --quiet "$UNIT.service" 2>/dev/null && finish failed "Сборка Asterisk уже идёт"
      run_logged systemd-run --quiet --unit="$UNIT" --collect --property=Nice=15 --property=IOSchedulingClass=idle \
        --setenv=NODUS_HELPER_STATE="$STDIR" --setenv=NODUS_HELPER_REQ_DIR="$REQDIR" \
        bash "$ABUILD" "$AVER" "$ASRC" "$ASHA"
      [ "$RC" -eq 0 ] || finish failed "Не удалось запустить сборку:"
    else
      run_logged bash "$ABUILD" "$AVER" "$ASRC" "$ASHA"
    fi
    finish ok "Сборка Asterisk $AVER запущена: ход виден в разделе «Asterisk»" ;;

  ast-switch)
    [ "$AVER" != "-" ] || finish failed "Не указана версия"
    OUT=$(ast_cmd switch "$AVER" "$AWAIT" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  ast-prepare)
    [ "$AVER" != "-" ] || finish failed "Не указана версия"
    OUT=$(ast_cmd prepare "$AVER" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  peer-ast)
    [ "$PCMD" != "-" ] || finish failed "Команда соседу не из списка допустимых"
    OUT=$(peer_cmd ask "request ${PCMD//_/ }" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "Соседний узел: ${PCMD//_/ } — $(echo "$OUT" | tail -n 1)"; else finish failed "Соседний узел не принял команду: $(echo "$OUT" | tail -n 1)"; fi ;;

  ast-confirm|ast-revert)
    OUT=$(ast_cmd "${ACTION#ast-}" 2>&1); RC=$?
    echo "$OUT" >> "$LOG"
    if [ "$RC" -eq 0 ]; then finish ok "$(echo "$OUT" | tail -n 1)"; else finish failed "$(echo "$OUT" | tail -n 1)"; fi ;;

  ast-drop)
    [ "$AVER" != "-" ] || finish failed "Не указана версия"
    OPTD=${NODUS_AST_OPT:-/opt/asterisk}
    CURV=$(readlink "$OPTD/current" 2>/dev/null | xargs -r basename)
    [ "$CURV" != "$AVER" ] || finish failed "Это версия, на которую указывает current: удалить её нельзя"
    PREV=$(python3 -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get("previous",""))
except Exception: pass' "$STDIR/asterisk-switch.json")
    [ "$PREV" != "$AVER" ] || finish failed "Это прежняя версия: она нужна для отката, удалить её нельзя"
    [ -d "$OPTD/$AVER" ] && [ ! -L "$OPTD/$AVER" ] || finish failed "Такой собранной версии нет"
    rm -rf "${OPTD:?}/$AVER" "$STDIR/asterisk-$AVER.json"
    finish ok "Версия $AVER удалена" ;;

  archive-mount)
    stage_copy archive.json "$W/archive.json" || finish failed "Не найдены параметры хранилища"
    ATYPE=$("$PY" -m nodus.mount_params "$W/archive.json" "$W/fstab.line" "$W/cred" "$ACRED" "$MP" 2>>"$LOG") || finish failed "Параметры хранилища не приняты:"
    if [ "$ATYPE" = smb ]; then TOOL=mount.cifs; PKG=cifs-utils; else TOOL=mount.nfs; PKG=nfs-common; fi
    if ! command -v "$TOOL" >/dev/null 2>&1; then
      run_logged env DEBIAN_FRONTEND=noninteractive apt-get install -y -q "$PKG"
      command -v "$TOOL" >/dev/null 2>&1 || finish failed "Не установлен пакет $PKG, а установить его без интернета не удалось: поставьте пакет из своего репозитория."
    fi
    umount_mp
    mkdir -p "$MP"
    cp -a "$FSTAB" "$W/fstab.bak" 2>/dev/null || : > "$W/fstab.bak"
    fstab_drop
    { echo "# nodus-archive"; cat "$W/fstab.line"; } >> "$FSTAB"
    [ -f "$W/cred" ] && install -m 600 "$W/cred" "$ACRED"
    run_logged systemctl daemon-reload
    run_logged mount "$MP"; MRC=$RC
    PUSER=${NODUS_HELPER_PROBE_USER:-nodus}   # от имени этого пользователя проверяется запись
    if [ "$MRC" -eq 0 ] && id "$PUSER" >/dev/null 2>&1; then
      PROBE="$MP/.nodus-mount-test-$$"
      run_logged runuser -u "$PUSER" -- touch "$PROBE"; MRC=$RC
      if [ "$MRC" -eq 0 ]; then rm -f "$PROBE"; else echo "Пользователь $PUSER не может писать в хранилище (права на сервере)" >> "$LOG"; fi
    fi
    if [ "$MRC" -eq 0 ]; then finish ok "Хранилище подключено: $MP"
    else
      cat "$W/fstab.bak" > "$FSTAB"; rm -f "$ACRED"; umount_mp
      finish failed "Хранилище не подключено (настройки возвращены):"
    fi ;;

  archive-unmount)
    umount_mp
    fstab_drop; rm -f "$ACRED"
    run_logged systemctl daemon-reload
    finish ok "Хранилище отключено" ;;

  ha-create|ha-join)
    OUT=$(vip_cmd ha-check 2>&1); RC=$?
    [ "$RC" -eq 0 ] || finish failed "$OUT"
    stage_copy ha.json "$W/ha.json" || finish failed "Не найдены параметры пары"
    # параметры проверяются заново, из файла берутся только допустимые значения
    "$PY" -m nodus.ha_params "$W/ha.json" "$W/init.args" "$W/env.new" 2>>"$LOG" || finish failed "Параметры пары не приняты:"
    mapfile -t INIT < "$W/init.args"
    if [ "$ACTION" = ha-join ]; then
      [ -s "$W/env.new" ] || finish failed "В пакете подключения нет ключей главного узла"
      cp -a "$ETC/nodus.env" "$ETC/nodus.env.pre-join" 2>/dev/null
      install -m 640 -o root -g nodus "$W/env.new" "$ETC/nodus.env" 2>/dev/null || install -m 640 "$W/env.new" "$ETC/nodus.env"
    fi
    run_logged $HA init "${INIT[@]}"
    [ "$RC" -eq 0 ] && run_logged $HA prepare
    if [ "$ACTION" = ha-join ] && [ "$RC" -eq 0 ]; then
      run_logged $HA make-standby --yes-wipe
    fi
    if [ "$ACTION" = ha-join ] && [ "$RC" -eq 0 ]; then
      ka_enable
    fi
    if [ "$RC" -eq 0 ]; then finish ok "$([ "$ACTION" = ha-join ] && echo "Узел подключён как резервный" || echo "Пара настроена, подключите второй узел")"
    else finish failed "Не удалось:"; fi ;;

  ha-start)
    ka_enable
    if [ "$RC" -eq 0 ]; then finish ok "Общий адрес включён"; else finish failed "Не удалось включить общий адрес:"; fi ;;

  ha-switchover)
    run_logged $HA switchover
    if [ "$RC" -eq 0 ]; then finish ok "Переключение выполнено"; else finish failed "Переключение не удалось:"; fi ;;

  ha-follow)
    run_logged $HA follow
    [ "$RC" -eq 0 ] && run_logged systemctl start keepalived
    if [ "$RC" -eq 0 ]; then finish ok "Узел следует за новым главным"; else finish failed "Не удалось:"; fi ;;

  ha-rejoin)
    [ "$WIPE" = 1 ] || finish failed "Нет подтверждения стирания базы узла"
    run_logged $HA make-standby --yes-wipe
    [ "$RC" -eq 0 ] && run_logged systemctl start keepalived
    if [ "$RC" -eq 0 ]; then finish ok "Узел возвращён в резерв"; else finish failed "Не удалось вернуть в резерв:"; fi ;;
esac
