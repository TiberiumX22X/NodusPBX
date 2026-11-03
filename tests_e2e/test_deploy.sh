#!/usr/bin/env bash
# Проверка install.sh и update.sh на этой машине (нужны root, PostgreSQL, Python 3.13).
# Ставит копию в /tmp/nodus_deploy_test, обновляет, ломает обновление и проверяет откат.
set -euo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
W=/tmp/nodus_deploy_test
PORT=${PORT:-8772}
DB=nodus_deploy_test
export PREFIX=$W/opt ETC=$W/etc
fail() { echo "ПРОВАЛ: $*" >&2; exit 1; }
sql() { su postgres -c "psql -tAq -d $DB -c \"$1\""; }
cleanup() {
  fuser -k "$PORT/tcp" >/dev/null 2>&1 || true
  su postgres -c "psql -q -c 'drop database if exists $DB with (force)'" >/dev/null 2>&1 || true
  rm -rf "$W"
}
trap cleanup EXIT
cleanup
mkdir -p "$W"

copy_tree() { mkdir -p "$1"; tar -C "$ROOT" --exclude=.venv --exclude=node_modules --exclude=__pycache__ \
  --exclude=tests_e2e/out --exclude='*.egg-info' --exclude=server/build --exclude=dist/NodusPBX.tar.gz -cf - . | tar -C "$1" -xf -; }
add_migration() {  # $1 дерево, $2 номер, $3 предыдущий, $4 таблица
  cat > "$1/migrations/versions/${2}_probe.py" <<PY
"""probe"""
import sqlalchemy as sa
from alembic import op
revision = "$2"
down_revision = "$3"
branch_labels = None
depends_on = None
def upgrade():
    op.create_table("$4", sa.Column("id", sa.Integer(), primary_key=True))
def downgrade():
    op.drop_table("$4")
PY
}

HEAD=$(ls "$ROOT/migrations/versions" | grep -E "^[0-9]{4}_" | sort | tail -n 1 | cut -c1-4)
export NODUS_STOP_CMD="fuser -k $PORT/tcp >/dev/null 2>&1 || true; sleep 1"
export NODUS_START_CMD="(runuser -u nodus -- bash -c 'set -a; . $ETC/nodus.env; set +a; cd $PREFIX/app; exec $PREFIX/venv/bin/uvicorn nodus.main:app --host \$NODUS_HOST --port \$NODUS_PORT' > $W/uv.log 2>&1 &)"
HEALTH="curl -fsS localhost:$PORT/api/health"

echo "--- установка"
bash "$ROOT/deploy/install.sh" --prefix "$PREFIX" --etc "$ETC" --db "$DB" --port "$PORT" --no-systemd > "$W/install.log"
eval "$NODUS_START_CMD"; sleep 4
$HEALTH >/dev/null || fail "после установки нет ответа"
CODE=$(sed -n 's/.*КЛЮЧ УСТАНОВКИ: *//p' "$W/install.log" | head -n 1)
[ -n "$CODE" ] || fail "установщик не напечатал ключ установки"
for d in stt voicemail firmware backups; do  # служба работает от nodus и сама эти папки создать не может
  [ "$(stat -c %U /var/lib/nodus/$d)" = nodus ] || fail "папка данных /var/lib/nodus/$d не создана для пользователя nodus"
done
# пакет стоит в venv (не из исходников): файлы программы и список поясов должны находиться
( cd "$PREFIX/app" && runuser -u nodus -- "$PREFIX/venv/bin/python" -I -c '
from nodus import asterisk_versions as a, peer_channel as p, provisioning as v
import pathlib
assert a.catalog_path().is_file(), a.catalog_path()
assert pathlib.Path(p.gate_path()).is_file(), p.gate_path()
assert any(z[0] == "Asia/Vladivostok" for z in v.TIMEZONES)
' ) || fail "установленная станция не находит файлы программы (каталог версий, шлюз, часовые пояса)"
[ "$(curl -s localhost:$PORT/api/setup/status)" = '{"open":true}' ] || fail "мастер не открыт"
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'X-Setup-Token: WRONG' localhost:$PORT/api/setup/check)" = 401 ] || fail "неверный код принят"
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "X-Setup-Token: $CODE" localhost:$PORT/api/setup/check)" = 204 ] || fail "ключ установки не подошёл"
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "X-Setup-Token: $CODE" -H 'Content-Type: application/json' \
  -d '{"login":"admin","password":"Initial-Secret-Pass-1"}' localhost:$PORT/api/setup/finish)" = 201 ] || fail "мастер не создал администратора"
[ "$(sql "select count(*) from users")" = 1 ] || fail "нет администратора"
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST -H "X-Setup-Token: $CODE" localhost:$PORT/api/setup/check)" = 410 ] || fail "мастер не закрылся"
[ "$("$PREFIX/nodus-cli" setup-code >/dev/null 2>&1; echo $?)" != 0 ] || fail "код выдан закрытой станции"

echo "--- удачное обновление"
copy_tree "$W/v2"; add_migration "$W/v2" 9001 "$HEAD" zz_probe
bash "$W/v2/deploy/update.sh" --prefix "$PREFIX" --etc "$ETC" --no-systemd >/dev/null || fail "обновление v2"
$HEALTH >/dev/null || fail "v2 не отвечает"
[ "$(sql "select to_regclass('zz_probe') is not null")" = t ] || fail "миграция v2 не применилась"
[ "$(bash "$W/v2/deploy/update.sh" --prefix "$PREFIX" --etc "$ETC" --no-systemd --list | wc -l)" = 1 ] || fail "нет копии"
sleep 1

echo "--- сломанное обновление откатывается само"
copy_tree "$W/v3"; add_migration "$W/v3" 9001 "$HEAD" zz_probe; add_migration "$W/v3" 9002 9001 zz_probe2
echo "this is not python (" >> "$W/v3/server/nodus/main.py"
if bash "$W/v3/deploy/update.sh" --prefix "$PREFIX" --etc "$ETC" --no-systemd --health-wait 8 >/dev/null 2>&1; then
  fail "сломанное обновление прошло"
fi
$HEALTH >/dev/null || fail "после автоотката нет ответа"
[ "$(sql "select to_regclass('zz_probe2') is null")" = t ] || fail "база не откатилась"
[ "$(sql "select to_regclass('zz_probe') is not null")" = t ] || fail "потеряно состояние v2"
[ "$(sql "select count(*) from users")" = 1 ] || fail "пропал администратор"

echo "--- ручной откат к версии до v2"
FIRST=$(bash "$W/v2/deploy/update.sh" --prefix "$PREFIX" --etc "$ETC" --no-systemd --list | head -n 1)
bash "$W/v2/deploy/update.sh" --prefix "$PREFIX" --etc "$ETC" --no-systemd --rollback "$FIRST" >/dev/null
$HEALTH >/dev/null || fail "после отката нет ответа"
[ "$(sql "select to_regclass('zz_probe') is null")" = t ] || fail "ручной откат не вернул базу"
echo "--- резервная копия и восстановление"
sql "update settings set value = to_jsonb('$W/bk'::text) where key = 'backup.dir'" >/dev/null
sql "update settings set value = to_jsonb('Станция до копии'::text) where key = 'station.name'" >/dev/null
ARCH=$("$PREFIX/nodus-cli" backup --kind manual) || fail "копия не сделана"
[ -f "$ARCH" ] && [ "$(stat -c %a "$ARCH")" = 600 ] || fail "копия без прав 600"
"$PREFIX/nodus-cli" backup-verify "$ARCH" >/dev/null || fail "копия не проходит проверку"
tar tzf "$ARCH" | grep -q '^nodus.env$' || fail "в копии нет nodus.env"
sql "update settings set value = to_jsonb('Испорчено'::text) where key = 'station.name'" >/dev/null
OLDKEY=$(grep '^NODUS_SECRET_KEY=' "$ETC/nodus.env")
sed -i 's/^NODUS_SECRET_KEY=.*/NODUS_SECRET_KEY=ИСПОРЧЕННЫЙ/' "$ETC/nodus.env"
bash "$ROOT/deploy/restore.sh" "$ARCH" --prefix "$PREFIX" --etc "$ETC" --no-systemd --restore-key --keep-station >/dev/null || fail "восстановление"
$HEALTH >/dev/null || fail "после восстановления нет ответа"
[ "$(sql "select value #>> '{}' from settings where key = 'station.name'")" = "Станция до копии" ] || fail "база не восстановилась"
[ "$(grep '^NODUS_SECRET_KEY=' "$ETC/nodus.env")" = "$OLDKEY" ] || fail "ключ не восстановлен"
ls "$PREFIX"/backups/pre-restore-*.dump >/dev/null 2>&1 || fail "нет страховочной копии перед восстановлением"
echo "--- помощник от root (как из портала): обновление, откат, восстановление"
HD=$W/h-req; HS=$W/h-state; mkdir -p "$HD/files"
export NODUS_HELPER_REQ_DIR=$HD NODUS_HELPER_STATE=$HS NODUS_HELPER_UPDATE_ARGS="--no-systemd --no-asterisk"
helper() { echo "$1" > "$HD/request"; bash "$ROOT/deploy/root-helper.sh" "$ETC" "$PREFIX" || fail "помощник упал"; [ ! -e "$HD/request" ] || fail "запрос не удалён"; }
hstate() { python3 -c "import json;print(json.load(open('$HS/status.json'))['state'])"; }
copy_tree "$W/v4"; add_migration "$W/v4" 9001 "$HEAD" zz_helper
tar -C "$W" -czf "$HD/files/update.tar.gz" v4
helper '{"action":"update"}'
[ "$(hstate)" = ok ] || { cat "$HS/last.log" >&2; fail "обновление помощником: $(cat "$HS/status.json")"; }
$HEALTH >/dev/null || fail "после обновления помощником нет ответа"
[ "$(sql "select to_regclass('zz_helper') is not null")" = t ] || fail "миграция из архива не применилась"
[ ! -e "$HD/files/update.tar.gz" ] || fail "загруженный файл не удалён"
STAMP=$(python3 -c "import json;print(json.load(open('$HS/versions.json'))['versions'][-1]['stamp'])") || fail "нет списка версий"
helper "{\"action\":\"rollback\",\"stamp\":\"$STAMP\"}"
[ "$(hstate)" = ok ] || { cat "$HS/last.log" >&2; fail "откат помощником"; }
[ "$(sql "select to_regclass('zz_helper') is null")" = t ] || fail "откат помощником не вернул базу"
sql "update settings set value = to_jsonb('Испорчено ещё раз'::text) where key = 'station.name'" >/dev/null
cp "$ARCH" "$HD/files/restore.tar.gz"
helper '{"action":"restore"}'
[ "$(hstate)" = ok ] || { cat "$HS/last.log" >&2; fail "восстановление помощником"; }
[ "$(sql "select value #>> '{}' from settings where key = 'station.name'")" = "Станция до копии" ] || fail "помощник не восстановил базу"
helper '{"action":"format-disk"}'
[ "$(hstate)" = failed ] || fail "недопустимое действие не отклонено"
echo "$ARCH" | grep -q "nodus-.*-manual.tar.gz" || fail "имя копии"
echo "OK: установка, обновление, автооткат, ручной откат, резервная копия и восстановление работают"
