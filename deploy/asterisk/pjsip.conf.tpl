; Транспорты. Учётные записи (добавочные, транки) читаются из PostgreSQL.
; Порты, DSCP и выключение TCP задаются в портале (Настройки → SIP); файл пересобирает asterisk-setup.sh.
[global]
type=global
user_agent=NodusPBX

[transport-udp]
type=transport
protocol=udp
bind=@SIP_BIND@:@UDP_PORT@
@NET@
@TOS@

@TCP@
@TLS@

; WebSocket для софтфона в браузере (сам сервер — http.conf, только localhost)
[transport-ws]
type=transport
protocol=ws
bind=127.0.0.1

; Заблокированные адреса (подбор пароля SIP): файл ведёт портал, раздел Антифрод → Защита SIP
#include pjsip_bans.conf
