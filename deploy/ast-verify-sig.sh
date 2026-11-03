#!/usr/bin/env bash
# Проверка подписи GPG архива Asterisk: ast-verify-sig.sh <ключ.asc> <отпечаток> <архив> <подпись.asc>
# Ключ вносит владелец в портале; отпечаток он берёт из доверенного источника (сайт Asterisk).
# Подпись принимается только если она верна И сделана ключом с этим отпечатком. Код 0 — верна.
set -uo pipefail
KEY=${1:?ключ}; FPR=$(printf '%s' "${2:?отпечаток}" | tr -d ' \n' | tr 'a-f' 'A-F'); TAR=${3:?архив}; SIG=${4:?подпись}
[[ "$FPR" =~ ^[0-9A-F]{40}$ ]] || { echo "Отпечаток ключа: 40 символов 0-9 A-F"; exit 2; }
command -v gpg >/dev/null || { echo "Не установлен gpg (пакет gnupg)"; exit 2; }
GH=$(mktemp -d); chmod 700 "$GH"; trap 'rm -rf "$GH"' EXIT
gpg --homedir "$GH" --batch --quiet --import "$KEY" 2>&1 || { echo "Ключ подписи не импортирован"; exit 3; }
gpg --homedir "$GH" --batch --with-colons --list-keys 2>/dev/null | awk -F: '$1=="fpr"{print $10}' | grep -qx "$FPR" \
  || { echo "Отпечаток загруженного ключа не совпал с указанным"; exit 3; }
VALID=$(gpg --homedir "$GH" --batch --status-fd 1 --verify "$SIG" "$TAR" 2>/dev/null | awk '$2=="VALIDSIG"{print $NF}')
[ "$VALID" = "$FPR" ] || { echo "Подпись GPG архива неверна или сделана другим ключом"; exit 4; }
echo "Подпись GPG верна (ключ $FPR)"
