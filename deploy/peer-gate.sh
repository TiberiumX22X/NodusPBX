#!/usr/bin/env bash
# Шлюз канала управления соседним узлом: в authorized_keys root стоит `command="…/peer-gate.sh",restrict,
# from="адрес соседа"`, поэтому по этому ключу выполняется только эта программа. Команда соседа
# (SSH_ORIGINAL_COMMAND) проверяется строго и передаётся модулю nodus.peer_channel (он проверяет ещё раз):
#   status | request build <версия> | request prepare <версия> | request drop <версия> | request confirm | request revert | request follow
# Ничего другого (оболочка, копирование файлов, переадресация портов) этот ключ не даёт.
set -u
CMD=${SSH_ORIGINAL_COMMAND:-}
RX='^(status|request (build|prepare|drop) 22\.[0-9]{1,3}\.[0-9]{1,3}|request (confirm|revert|follow))$'
[[ "$CMD" =~ $RX ]] || { echo "Команда не из списка допустимых" >&2; exit 2; }
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
PREFIX=${NODUS_PREFIX:-$(cd "$HERE/../.." && pwd)}
PY=${NODUS_PEER_PY:-$PREFIX/venv/bin/python}
cd "$PREFIX/app/server" 2>/dev/null || cd "$PREFIX/app" || exit 1
# shellcheck disable=SC2086  # слова команды проверены регулярным выражением выше
PYTHONPATH="$PWD" exec "$PY" -m nodus.peer_channel gate $CMD
