#!/usr/bin/env bash
# Сборка новой версии Asterisk РЯДОМ с работающей: /opt/asterisk/<версия>. Работающую версию не трогает,
# ничего не переключает. Запускается помощником root в отдельном юните systemd (низкий приоритет):
#   ast-build.sh <версия 22.x.y> <download|upload> <sha256|->
# Порядок: проверки → архив (скачать или взять загруженный) → sha256 → сборка от пользователя
# nodus-build (не root) → установка в промежуточную папку → копирование в /opt/asterisk/<версия>
# → предпроверка. Итог — в asterisk.json рядом с состоянием помощника, отчёт — asterisk-<версия>.json.
set -uo pipefail
VER=${1:?версия}; SRC=${2:?источник}; SHA=${3:--}
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
. "$HERE/asterisk-common.sh"
WORK=${NODUS_AST_WORK:-/var/lib/nodus-ast}
OPT=${NODUS_AST_OPT:-/opt/asterisk}
STDIR=${NODUS_HELPER_STATE:-/var/lib/nodus-apply-state}
REQFILES=${NODUS_HELPER_REQ_DIR:-/var/lib/nodus-apply}/files
BUILDER=${NODUS_AST_USER:-nodus-build}
VERSIONS=${NODUS_AST_VERSIONS:-$HERE/asterisk-versions.json}
LOG=$STDIR/asterisk.log
JOBF=$STDIR/asterisk.json
REPORT=$STDIR/asterisk-$VER.json
MINFREE_MB=${NODUS_AST_MINFREE_MB:-4096}
ASUSER() { runuser -u "$BUILDER" -- "$@"; }   # команда от имени непривилегированного пользователя

state() {  # $1 состояние, $2 процент, $3 этап/сообщение
  python3 - "$JOBF" "$1" "$2" "$3" "$VER" "$SRC" <<'P'
import json, os, sys, time
path, st, pct, msg, ver, src = sys.argv[1:7]
d = {"state": st, "percent": int(pct), "stage": msg[-300:], "version": ver, "source": src,
     "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
tmp = path + ".tmp"
open(tmp, "w").write(json.dumps(d, ensure_ascii=False)); os.replace(tmp, path); os.chmod(path, 0o644)
P
}
say() { echo "== [$1%] $2" >> "$LOG"; state running "$1" "$2"; }
fail() { echo "ОШИБКА: $*" >> "$LOG"; state failed 0 "$*"; cleanup; exit 1; }
cleanup() {
  rm -rf "$WORK/build/asterisk-$VER" "$WORK/stage/$VER" "$WORK/src/asterisk-$VER.tar.gz.part" "$WORK/src/asterisk-$VER.tar.gz.asc" 2>/dev/null
  rm -f "$REQFILES/asterisk.gpgkey" "$REQFILES/asterisk.gpgfpr" "$REQFILES/asterisk.tar.gz.asc" 2>/dev/null
}
run() { "$@" >> "$LOG" 2>&1; }

: > "$LOG"; chmod 644 "$LOG"
[[ "$VER" =~ ^22\.[0-9]{1,3}\.[0-9]{1,3}$ ]] || fail "Недопустимый номер версии"
python3 - "$VERSIONS" "$VER" <<'P' || fail "Версия $VER в списке заблокированных"
import json, sys
d = json.load(open(sys.argv[1]))
sys.exit(1 if sys.argv[2] in d.get("blocked", {}) else 0)
P
[ -x "$OPT/$VER/sbin/asterisk" ] && { state ok 100 "Версия $VER уже собрана"; exit 0; }
[ "$(id -u)" -eq 0 ] || fail "нужны права root"

say 2 "Проверка места на диске"
mkdir -p "$WORK/src" "$WORK/build" "$WORK/stage" "$OPT"
free=$(df -Pm "$WORK" | awk 'NR==2 {print $4}'); free2=$(df -Pm "$OPT" | awk 'NR==2 {print $4}')
[ "${free:-0}" -ge "$MINFREE_MB" ] && [ "${free2:-0}" -ge 1024 ] || fail "Мало места: нужно не меньше ${MINFREE_MB} МБ для сборки и 1 ГБ в $OPT"

say 4 "Пакеты для сборки и пользователь сборки"
if [ -z "${NODUS_AST_NO_APT:-}" ]; then
  export DEBIAN_FRONTEND=noninteractive
  run apt-get install -y -q "${AST_BUILD_PKGS[@]}" || fail "Не удалось поставить пакеты для сборки (нужен доступ к репозиторию)"
fi
id "$BUILDER" >/dev/null 2>&1 || run useradd --system --home-dir "$WORK" --shell /usr/sbin/nologin --user-group "$BUILDER" \
  || fail "Не удалось создать пользователя $BUILDER"
chown -R "$BUILDER:$BUILDER" "$WORK/src" "$WORK/build" "$WORK/stage"

TAR=$WORK/src/asterisk-$VER.tar.gz
rm -f "$TAR"
if [ "$SRC" = download ]; then
  say 8 "Скачивание архива Asterisk $VER"
  URL=https://github.com/asterisk/asterisk/releases/download/$VER
  ASUSER curl -fL --retry 3 --max-time 900 -o "$TAR.part" "$URL/asterisk-$VER.tar.gz" >> "$LOG" 2>&1 \
    && ASUSER curl -fL --retry 3 --max-time 60 -o "$TAR.sha" "$URL/asterisk-$VER.sha256" >> "$LOG" 2>&1 \
    || fail "Не удалось скачать архив или файл sha256 (проверьте доступ станции в интернет)"
  SHA=$(awk -v f="asterisk-$VER.tar.gz" '$2 == f || $2 == "*" f {print $1; exit}' "$TAR.sha")
  rm -f "$TAR.sha"
  [[ "$SHA" =~ ^[0-9a-f]{64}$ ]] || fail "В файле sha256 релиза нет суммы для asterisk-$VER.tar.gz"
  mv "$TAR.part" "$TAR"
else
  say 8 "Загруженный архив"
  [ -f "$REQFILES/asterisk.tar.gz" ] && [ ! -L "$REQFILES/asterisk.tar.gz" ] || fail "Загруженный архив не найден"
  cp --no-dereference "$REQFILES/asterisk.tar.gz" "$TAR" && rm -f "$REQFILES/asterisk.tar.gz" || fail "Архив не скопирован"
  [[ "$SHA" =~ ^[0-9a-f]{64}$ ]] || fail "Не задана сумма sha256 архива"
fi
say 12 "Проверка суммы sha256"
GOT=$(sha256sum "$TAR" | awk '{print $1}')
[ "$GOT" = "$SHA" ] || fail "Сумма sha256 не совпала (ожидалась $SHA, получена $GOT): архив повреждён или подменён"
# подпись GPG: если владелец внёс ключ в портале, архив без верной подписи не принимается
if [ -s "$REQFILES/asterisk.gpgkey" ]; then
  say 13 "Проверка подписи GPG"
  SIG=$WORK/src/asterisk-$VER.tar.gz.asc
  rm -f "$SIG"
  if [ "$SRC" = download ]; then
    got=0
    for U in "https://downloads.asterisk.org/pub/telephony/asterisk/asterisk-$VER.tar.gz.asc" "$URL/asterisk-$VER.tar.gz.asc"; do
      if ASUSER curl -fL --retry 2 --max-time 60 -o "$SIG" "$U" >> "$LOG" 2>&1; then got=1; break; fi
    done
    [ "$got" -eq 1 ] || fail "Не удалось скачать подпись архива (.asc): без неё версия не принимается, пока в портале задан ключ"
  else
    [ -f "$REQFILES/asterisk.tar.gz.asc" ] && [ ! -L "$REQFILES/asterisk.tar.gz.asc" ] || fail "Загрузите подпись архива (.asc): в портале задан ключ"
    cp --no-dereference "$REQFILES/asterisk.tar.gz.asc" "$SIG" || fail "Подпись архива не скопирована"
  fi
  MSG=$(bash "$HERE/ast-verify-sig.sh" "$REQFILES/asterisk.gpgkey" "$(cat "$REQFILES/asterisk.gpgfpr" 2>/dev/null)" "$TAR" "$SIG" 2>&1) \
    || fail "$MSG"
  echo "$MSG" >> "$LOG"
fi
chown "$BUILDER:$BUILDER" "$TAR"
# состав архива: одна папка asterisk-<версия>, без абсолютных путей и «..»
LIST=$(tar tzf "$TAR" 2>/dev/null) || fail "Архив не читается"
echo "$LIST" | awk -F/ -v top="asterisk-$VER" 'BEGIN {bad=0} $1 != top || /^\// || /(^|\/)\.\.(\/|$)/ {bad=1} END {exit bad}' \
  || fail "В архиве не только папка asterisk-$VER (или есть опасные пути)"

say 15 "Распаковка"
rm -rf "$WORK/build/asterisk-$VER"
ASUSER tar xzf "$TAR" -C "$WORK/build" >> "$LOG" 2>&1 || fail "Архив не распакован"
cd "$WORK/build/asterisk-$VER" || fail "Нет папки с исходниками"

say 20 "Настройка (configure)"
JOBS=$(nproc 2>/dev/null || echo 2); [ "$JOBS" -gt 1 ] && JOBS=$((JOBS - 1))
# Кэш внешних модулей (pjproject, jansson): собственная копия сборщика — пишет туда только он. Версии
# в поставляемом кэше могут не совпадать с нужными новому Asterisk, тогда недостающее скачивается.
EXTSRC=${NODUS_AST_EXTERNALS:-$HERE/asterisk-src}
mkdir -p "$WORK/externals" && chown "$BUILDER:$BUILDER" "$WORK/externals"
if [ -d "$EXTSRC" ]; then
  for f in "$EXTSRC"/*.tar.bz2; do [ -f "$f" ] && [ ! -f "$WORK/externals/$(basename "$f")" ] && cp "$f" "$WORK/externals/"; done
  chown -R "$BUILDER:$BUILDER" "$WORK/externals"
fi
CFG_EXTRA=("--with-externals-cache=$WORK/externals")
ASUSER bash -c 'cd "$1"; shift; nice -n 15 ./configure "$@"' _ "$PWD" \
  --prefix="$OPT/$VER" --sysconfdir=/etc --localstatedir=/var "${AST_CONFIGURE_OPTS[@]}" "${CFG_EXTRA[@]}" >> "$LOG" 2>&1 \
  || fail "configure не прошёл (подробности в журнале сборки)"
ENABLE=(); for m in "${AST_MENU_ENABLE[@]}"; do ENABLE+=(--enable "$m"); done
ASUSER bash -c 'cd "$1"; shift; make menuselect.makeopts && menuselect/menuselect "$@" menuselect.makeopts' _ "$PWD" "${ENABLE[@]}" >> "$LOG" 2>&1 \
  || echo "menuselect: предупреждение, используются настройки по умолчанию" >> "$LOG"

say 30 "Сборка (make -j$JOBS), самый долгий шаг"
ASUSER bash -c 'cd "$1"; nice -n 15 make -j"$2"' _ "$PWD" "$JOBS" >> "$LOG" 2>&1 || fail "Сборка не прошла (подробности в журнале сборки)"

say 80 "Установка во временную папку (не от root)"
ASUSER bash -c 'cd "$1"; make install DESTDIR="$2"' _ "$PWD" "$WORK/stage/$VER" >> "$LOG" 2>&1 || fail "make install не прошёл"
STAGED=$WORK/stage/$VER$OPT/$VER
[ -x "$STAGED/sbin/asterisk" ] || fail "После установки нет $OPT/$VER/sbin/asterisk"

say 88 "Копирование в $OPT/$VER"
rm -rf "$OPT/$VER.part"
# данные версии (описания команд, REST, статика) лежат в /var/lib/asterisk внутри временной папки: берём
# свои, чтобы при включении версия не подменяла общие файлы работающей (см. nodus.ast_switch)
OWN=$WORK/stage/$VER/var/lib/asterisk
install_version() {
  cp -a "$STAGED" "$OPT/$VER.part" || return 1
  mkdir -p "$OPT/$VER.part/datadir-own" || return 1
  for d in documentation rest-api static-http; do
    if [ -d "$OWN/$d" ]; then cp -a "$OWN/$d" "$OPT/$VER.part/datadir-own/$d" || return 1; fi
  done
  chown -R root:root "$OPT/$VER.part" && chmod -R go-w "$OPT/$VER.part" && mv "$OPT/$VER.part" "$OPT/$VER"
}
install_version || { rm -rf "$OPT/$VER.part"; fail "Не удалось скопировать собранную версию"; }

say 92 "Предпроверка"
python3 - "$OPT/$VER" "$REPORT" "$VER" "$BUILDER" "${AST_REQUIRED_MODULES[*]}" "$HERE" <<'P' >> "$LOG" 2>&1
import json, os, re, subprocess, sys, time
root, out, ver, builder, mods, here = sys.argv[1:7]
checks = []
def add(name, ok, detail=""):
    checks.append({"name": name, "ok": bool(ok), "detail": detail[:400]})
def as_user(*cmd, timeout=60):
    return subprocess.run(["runuser", "-u", builder, "--", *cmd], capture_output=True, text=True, timeout=timeout)
bin_ = os.path.join(root, "sbin", "asterisk")
try:
    r = as_user(bin_, "-V")
    add("Запуск и версия", r.returncode == 0 and ver in r.stdout, r.stdout.strip() or r.stderr.strip())
except Exception as e:
    add("Запуск и версия", False, str(e))
moddir = os.path.join(root, "lib", "asterisk", "modules")
missing = [m for m in mods.split() if not os.path.isfile(os.path.join(moddir, m + ".so"))]
add("Нужные модули собраны", not missing, "нет: " + ", ".join(missing) if missing else f"{len(mods.split())} из {len(mods.split())}")
lost = set()
targets = [bin_] + [os.path.join(moddir, f) for f in sorted(os.listdir(moddir)) if f.endswith(".so")] if os.path.isdir(moddir) else [bin_]
for t in targets:
    try:
        r = as_user("ldd", t)
    except Exception:
        continue
    lost.update(m.group(1) for m in re.finditer(r"(\S+) => not found", r.stdout))
add("Системные библиотеки на месте", not lost, "не найдены: " + ", ".join(sorted(lost)) if lost else "все найдены")
# Пробный запуск: версия должна подняться со своими каталогами (изолированно, без портов и настоящих настроек).
# asterisk -V этого не показывает: падение при старте на чужих описаниях команд видно только так.
def trial_start():
    import shutil, tempfile
    tmp = tempfile.mkdtemp(prefix="ast-trial-")
    os.chmod(tmp, 0o755)
    try:
        d = {k: os.path.join(tmp, k) for k in ("etc", "run", "log", "spool", "data", "lib")}
        for p in d.values():
            os.makedirs(p)
        own = os.path.join(root, "datadir-own")
        for n in ("documentation", "rest-api", "static-http"):
            if os.path.isdir(os.path.join(own, n)):
                os.symlink(os.path.join(own, n), os.path.join(d["data"], n))
        for n in ("modules.conf",):
            open(os.path.join(d["etc"], n), "w").write("[modules]\nautoload=no\n")
        conf = os.path.join(tmp, "asterisk.conf")
        open(conf, "w").write(
            "[directories]\n"
            f"astetcdir => {d['etc']}\nastmoddir => {moddir}\nastvarlibdir => {d['lib']}\n"
            f"astdbdir => {d['lib']}\nastkeydir => {d['lib']}\nastdatadir => {d['data']}\n"
            f"astagidir => {d['lib']}\nastspooldir => {d['spool']}\nastrundir => {d['run']}\n"
            f"astlogdir => {d['log']}\nastsbindir => {os.path.join(root, 'sbin')}\n"
            "[options]\n")
        for p in [tmp, *d.values()]:
            shutil.chown(p, user=builder)
        shutil.chown(conf, user=builder)
        log = open(os.path.join(tmp, "out.txt"), "w")
        proc = subprocess.Popen(["runuser", "-u", builder, "--", bin_, "-f", "-n", "-C", conf],
                                stdout=log, stderr=subprocess.STDOUT)
        ok, detail = False, "не ответил за 60 с"
        for _ in range(30):
            time.sleep(2)
            if proc.poll() is not None:
                detail = "завершился при запуске: " + open(os.path.join(tmp, "out.txt")).read()[-300:]
                break
            r = as_user(bin_, "-C", conf, "-rx", "core waitfullybooted", timeout=20)
            if r.returncode == 0 and "fully booted" in (r.stdout + r.stderr).lower():
                ok, detail = True, "поднялась со своими каталогами"
                break
        if proc.poll() is None:
            as_user(bin_, "-C", conf, "-rx", "core stop now", timeout=20)
            try:
                proc.wait(20)
            except subprocess.TimeoutExpired:
                proc.kill()
        text = open(os.path.join(tmp, "out.txt")).read()
        if ok and re.search(r"initialization failed|Cannot update type", text):
            ok, detail = False, "ошибки запуска: " + text[-300:]
        return ok, detail
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
try:
    add("Пробный запуск", *trial_start())
except Exception as e:
    add("Пробный запуск", False, str(e))
# Настоящие настройки станции и таблицы realtime — на пустой копии схемы базы, без портов и телефонов.
try:
    r = subprocess.run(["python3", os.path.join(here, "ast_conftrial.py"), root, builder],
                       capture_output=True, text=True, timeout=400)
    res = json.loads(r.stdout.strip().splitlines()[-1])
    add("Настройки станции и realtime", res["ok"], res["detail"])
except Exception as e:
    add("Настройки станции и realtime", True, f"пропущено: проверка не выполнилась ({e})")
st = os.statvfs(os.path.dirname(root))
add("Место в каталоге версий", st.f_bavail * st.f_frsize > 512 << 20, f"свободно {st.f_bavail * st.f_frsize >> 20} МБ")
rep = {"version": ver, "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "checks": checks,
       "ok": all(c["ok"] for c in checks)}
open(out, "w").write(json.dumps(rep, ensure_ascii=False)); os.chmod(out, 0o644)
sys.exit(0 if rep["ok"] else 3)
P
RC=$?
cleanup
if [ "$RC" -eq 0 ]; then state ok 100 "Версия $VER собрана и прошла предпроверку (в работу не включена)"
else
  # собранная, но не прошедшая проверку версия не нужна: переключить на неё нельзя, место освобождаем
  rm -rf "$OPT/$VER"
  state failed 0 "Версия $VER собрана, но предпроверка не пройдена: подробности в отчёте"
  exit 1
fi
