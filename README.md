# NodusPBX

Текущий выпуск: **0066 — подключение и обслуживание телефонов, общий поиск**.

Готовый архив для загрузки через портал: [скачать NodusPBX.tar.gz](https://github.com/TiberiumX22X/NodusPBX/raw/refs/heads/main/updates/NodusPBX.tar.gz). [Контрольная сумма](updates/NodusPBX.tar.gz.sha256) и [протокол проверки](updates/CHECKS.md) лежат рядом. Внутри уже собран веб и включены Python-зависимости. Загрузка на станцию: «Обслуживание → Обновление».

- [Инструкция по новым функциям](docs/PHONE-WORKSPACE.md).
- [Протокол проверки выпуска](docs/navigation/PHONE_WORKSPACE_FINAL_CHECK.md).
- Для разработки начать с [AGENTS.md](AGENTS.md) и [карты проекта](docs/navigation/MEMORY.md).


Собственная АТС на Asterisk 22. Правила разработки — CLAUDE.md, состояние — STATE.md, требования — docs/SPEC.md.

Быстрый старт для разработки: `make setup && make check && make run`, затем http://localhost:8000/api/health.

Структура:
- server/ — сервер управления (FastAPI)
- web/ — веб-интерфейс (Vue 3, появится вместе с первым экраном)
- migrations/ — миграции БД (срез 0.2)
- deploy/ — установка (install.sh) и обновление из папки (update.sh с откатом); tests_e2e/ — сценарий в браузере
- scripts/ — служебные проверки
- docs/ — ссылки на спецификацию

## Первая настройка

В конце установки `install.sh` печатает **ключ установки**. Откройте портал: вместо входа
запустится мастер (станция, сеть, нумерация, первые добавочные, администратор). Код потерялся —
`nodus-cli setup-code`. Подробнее: docs/WIZARD.md. `nodus-cli create-admin` остаётся для добавления
администраторов и восстановления доступа.

## Обновление и восстановление

Из портала: «Обслуживание → Обновление» (архив, подпись, автооткат, откат) и «Копии → Восстановить».
Консоль нужна только для первой установки. Подробнее: docs/UPDATE.md.

## Asterisk

Если на сервере установлен Asterisk 22 (команда `asterisk`), `install.sh` и `update.sh` сами пишут его
конфигурацию (`deploy/asterisk-setup.sh`) и подключают службу AGI `nodus-agi`.
Если Asterisk нет, `install.sh` сначала ставит `unixodbc` и `odbc-postgresql` через apt, затем Asterisk:
из apt, если там версия 22, иначе собирает 22.5.2 из исходников (`deploy/build-asterisk.sh`, 15-30 минут,
нужен интернет; Debian 13 и Ubuntu 24.04 так и ставятся). Если не вышло, установка идёт дальше без Asterisk;
соберите его отдельно (`./deploy/build-asterisk.sh`), затем `./deploy/update.sh`. Отключить: `--no-asterisk`.
Чистый Debian 13 (проверено на ВМ): `install.sh` сам доставляет PostgreSQL, `python3-venv`, `rsync`, `curl`,
`unixodbc`, `odbc-postgresql` (нужен интернет; `sudo` не нужен, всё от root). Для портала, видимого из сети,
запускайте `./deploy/install.sh --host 0.0.0.0`: в итоговом сообщении показан настоящий адрес сервера.
Пакеты Python лежат в архиве (`deploy/wheels`, `make wheels` их обновляет): установка Python-части идёт без интернета и не ломается из-за подмены сертификатов корпоративным прокси.
Основной файл `/etc/asterisk/asterisk.conf` и образцы остальных файлов (`cdr.conf`, `queues.conf`, `pjsip_notify.conf` …)
дописывает `asterisk-setup.sh`; готовые файлы станции он не заменяет. Порт TLS (5061) появляется после того, как в портале
создан сертификат («Обслуживание → Сертификаты»), без сертификата SIP только по UDP/TCP. Адрес SIP (`network.sip_bind`)
задаётся в мастере: указывайте адрес сервера, а при смене IP из портала он заменится сам после подтверждения.
Проверка после сборки: `asterisk -V`, `systemctl status asterisk nodus-agi`, `asterisk -rx 'pjsip show endpoints'`.
Живая проверка на отдельном Asterisk: `make asterisk-test` (от root).
