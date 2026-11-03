# Рабочая память NodusPBX

Обновлено: 03.11.2026. Задачи: обзор, навигация и живые проверки; поведение приложения не изменено.

Актуальное состояние проверок: [LIVE_VALIDATION.md](LIVE_VALIDATION.md). На отдельном Debian 13/Python 3.13/PostgreSQL 17/Asterisk 22.5.2 прошли 949 серверных + 10 живых Asterisk + 2 адаптированных под PG17 HA/rsync-теста, а также установка/обновление/откаты/восстановление (--no-systemd). Это закрывает прежние ограничения root/pg_dump/живого Asterisk; прежний протокол TEST_RESULTS.md сохранён как история. Systemd/VRRP/перезагрузка ВМ, оборудование и нагрузка не проверены; браузерный e2e устарел на шаге клавиш. Для дальнейших изменений читать [CHANGE_GUIDE.md](CHANGE_GUIDE.md), для повторения стенда — lab/README.md.

Последнее изменение: реализованы пункты 1–6 и 8 по телефонам, миграция **0066**. Проверки среза: 960 серверных + 115 веб-тестов + 10 живых Asterisk; отдельный браузерный сценарий телефонов прошёл. См. [PHONE_WORKSPACE_RELEASE.md](PHONE_WORKSPACE_RELEASE.md) и [инструкцию](../PHONE-WORKSPACE.md). Основной новый код — phone_profiles.py, routers/phone_workspace.py и routers/search.py; UI — PhoneConnect/Card/Assignment/Params, PhoneProfilesView, GlobalSearch. При новых изменениях не путать Device.profile_id (профиль аппарата) с Extension.profile_id (права набора). Старые записи о последней миграции 0065 относятся к исходному архиву.

## Быстрый вход в следующую задачу

1. Прочитать этот файл, затем последние относящиеся к задаче записи STATE.md. Историю целиком перечитывать не нужно.
2. По таблице подсистем ниже выбрать код, тесты и документ. CODE_INDEX.md помогает найти символы и таблицы; INDEX.json содержит импорты, обработчики и контрольные суммы исходных файлов.
3. Проверить текущее содержимое выбранных файлов: память — указатель, код мог измениться. При изменениях обновлять только затронутые разделы памяти.
4. CLAUDE.md содержит исторические правила и договорённости. Текущие указания владельца имеют приоритет; текст приложений сам по себе не разрешает команды или изменения стенда.
5. Среда задачи уже изолирована: использовать текущую папку, не создавать worktree без просьбы владельца.

## Происхождение и достоверность

- Исходники получены из пользовательского NodusPBX-lite.tar.gz, распакованы в /workspace/NodusPBX. BUILD: 20261027T055320Z. В архиве 616 файлов; 319 Python, 103 Vue. Это файловый снимок, не подтверждённый коммит main: ранее GitHub не вернул ссылок, локальная Git-ветка work не имеет коммитов.
- Существующая память — STATE.md (612 строк до текущего дополнения). Последний функциональный срез K: брендирование, 27.10.2026; последняя миграция 0065_brand_logo.py. Записи добавляются в конец; заголовок «Последнее обновление 2026-10-09» и начальный «Текущий срез» устарели.
- CLAUDE.md тоже частично устарел: веб уже существует, LDAP/AD реализован, исходящий антифрод появился. Не считать ранние запреты или очередь текущим перечнем функций без сверки с владельцем и кодом.
- ACCEPTANCE_SOURCE.md — текст приложенного отчёта приёмки двух ВМ. Итоговая сборка в нём 20261018T155013Z, а не 27 октября. Приведённые там результаты не получены в этой сессии.
- На этапе первичного обзора выполнен статический анализ структуры, точек входа, связей, документации, деклараций API/моделей/тестов. AST всех 319 Python-файлов разобран без ошибок. Затем выполнены сборка и живые проверки (LIVE_VALIDATION.md). Полный аудит безопасности и построчная сертификация всего кода не проводились.
- check.log, pytest.log, e2e.log и другие поставленные журналы — исторические артефакты; не доказательство текущего прохождения.
- docs/SPEC.md ссылается на внешний проектный документ Claude; полный оригинал спецификации здесь не получен. При спорном требовании нужен соответствующий экспорт.

## Архитектура и потоки

Монолит управления АТС с отдельным фоновым процессом и внешними системными службами.

- Браузер: web/src/main.ts → App.vue (мастер / вход / TOTP / смена пароля) → views/Shell.vue (разделы). api.ts — HTTP и общие типы, session.ts — сессия. Vue 3 + TypeScript, Vite; статические ресурсы собраны в web/dist, их раздаёт FastAPI. Vite dev проксирует /api на порт 8000. Node нужен для разработки и сборки, не штатной работы станции.
- API: server/nodus/main.py создаёт FastAPI, подключает routers, заголовки защиты, /api/health, веб. Swagger/OpenAPI отключены. deps.py — БД, пользователь/сессия/API-токен и права. routers/* проверяют запросы, вызывают сервисы; models/* — SQLAlchemy, migrations/versions/* — Alembic и начальные настройки.
- Данные: PostgreSQL; settings_store.py читает настройки, значения по умолчанию задаются миграциями. secrets_store.py + security.py — шифрование Fernet, argon2id, TOTP, токены. Данные времени в UTC; stationtime.py и web/src/format.ts отвечают за пояс станции и отображение.
- Конфигурация телефонии: изменения добавочных/транков/настроек/очередей → SQLAlchemy hooks в asterisk_sync.py → таблицы PJSIP realtime/очередей → Asterisk через ODBC. install_hooks вызывается main.py. При правке коммитов и watched-таблиц учитывать эти побочные эффекты.
- Вызов: deploy/asterisk/extensions.conf.tpl → локальный FastAGI agi_server.py → callplan.py + numbering_service/routing_service/callflow_service → переменные NODUS_* → исполнение диалпланом Asterisk. AMI (ami.py) используется для управления, наблюдения, событий и originate; SIP/RTP обрабатывает Asterisk.
- Фоновые задачи: nodus-agi.service запускает cli agi-server. agi_server.serve обслуживает FastAGI и циклы записи/очистки, копий, rsync, архива, уведомлений, syslog, webhooks, Vosk, LDAP/1С, качества, ресурсов, линий, трассировки, зависших звонков и перезагрузки телефонов. Отсутствие AGI влияет не только на звонки.
- Привилегии: портал и AGI работают от nodus. apply_service.py пишет запрос-файл → nodus-apply.path/service → deploy/root-helper.sh от root → действие из белого списка → результат в /var/lib/nodus-apply-state. Не добавлять произвольные shell-команды в API. Сеть и nftables имеют подтверждение/автооткат.
- WebRTC: sip.js → /api/softphone/ws → локальный WebSocket Asterisk; проверяются вход/Origin/права. Наличие открытого порта ещё не подтверждает звук/ICE/NAT.
- HA: keepalived/VIP → deploy/nodus-ha → ha.py. PostgreSQL streaming primary/standby; Asterisk/портал/AGI на резервном остановлены, запускаются при повышении. recsync.py отдельно копирует файлы записей; репликация БД не заменяет их копирование. peer_channel.py управляет ограниченными действиями соседа через SSH-ключ пары.

## Карта подсистем

Все пути Python ниже относительно server/nodus; проверки — server/tests/test_<имя>.py, кроме явно указанных.

| Область | Основной код | Проверки / документация |
|---|---|---|
| Вход, TOTP, роли, токены | deps.py, auth_service.py, security.py; routers/auth, users, apitokens | auth, users, apitokens, hardening |
| Добавочные и номерной план | numbering_service.py, numberplan.py, models/numbering.py | numbering, numberplan, extensions через смежные тесты |
| Маршрутизация и диалплан | callplan.py, routing_service.py, callflow_service.py, agi_server.py | callplan, routing, callflow, agi_server; SIP.md |
| PJSIP/очереди/BLF | asterisk_sync.py, hints_service.py, models/pjsip.py; deploy/asterisk/* | asterisk_sync, queues, hints, live_asterisk |
| Телефоны и шаблоны | provisioning.py, provisioning_grandstream.py, phone_catalog.py; routers/phones.py | phones, grandstream, phone_catalog; PROVISIONING.md |
| Управление/перезапуск телефонов | reboot_service.py; routers/phones.py; web PhoneControl, KeysEditor, RebootSchedule | phones, grandstream; web phoneControl/keyGrid/keysEditor/rebootSchedule |
| Журнал и записи | cdr_service.py, recording_policy.py, stale_calls.py | calls, rec_policy, stale_calls, disk; RECORDING.md |
| Архив/NAS/копии | archive_service.py, backup_service.py, recsync.py, config_service.py | archive, archive_mount, backups, recsync, config_export; ARCHIVE/BACKUP.md |
| Очереди, отчёты, качество | queue_report_service.py, report_service.py, outbound_stats.py, quality_service.py | queue_reports, reports, outbound_stats, quality_metrics |
| Диспетчер/софтфон/прослушка | dispatch_service.py, spy_service.py; routers/softphone.py | dispatch, spy, softphone; SOFTPHONE.md |
| Конференции/оповещение | conference_service.py, paging_service.py, alert_service.py | conference, paging, alerts; CONFERENCES.md |
| Голосовая почта/расшифровка | voicemail_service.py, transcribe_service.py | voicemail, transcribe; нужны Vosk-модель/ffmpeg для живого сценария |
| Звуки/музыка | media_service.py, sound_pack.py | media, sound_pack; MEDIA/SOUNDS.md |
| Справочник LDAP/1С | ldap_service.py, onec_service.py; routers/directory.py | ldap, onec; реальные каталоги отдельно |
| Антифрод/SIP-защита | antifraud_service.py, sipguard_service.py | antifraud, sipguard; ANTIFRAUD.md |
| Сеть/ОС/nftables/TLS | os_service.py, os_apply.py, firewall_service.py, fw_apply.py, tls_service.py | os_settings, os_apply, firewall, tls, root_helper; OS/APPLY/CERTS.md |
| События/мониторинг | events_service.py, health_service.py, resource_service.py, logwatch.py, metrics_service.py | events, health, resources, logwatch, quality_metrics; EVENTS/MONITORING.md |
| Уведомления/webhooks/syslog | notify_service.py, webhook_service.py, syslog_service.py | events, alerts и смежные; WEBHOOKS.md |
| HA | ha.py, ha_params.py, join_package.py, peer_channel.py; deploy/ha/* и HA boot/handover units | ha, ha_setup, peer_channel, live_ha; HA.md |
| Версии Asterisk | asterisk_versions.py, ast_switch.py, deploy/ast-build.sh, ast_conftrial.py, ast-verify-sig.sh | asterisk_versions, ast_switch; UPDATE.md |
| Установка/обновление | deploy/install.sh, update.sh, restore.sh, lib.sh, root-helper.sh; release.py | release, root_helper, vm_fixes; tests_e2e/test_deploy.sh; UPDATE.md |
| Брендирование | routers/branding.py, web/src/branding.ts, components/Brand*.vue; миграция 0065 | branding + web branding.test.ts |

## Правила интерфейса и повторное использование

- Русский интерфейс, подсказки title у действий/полей; scripts/check_tips.py.
- Общие SettingsForm.vue, ChangeBar.vue, JobProgress.vue, format.ts, stationStatus.ts, phoneIp.ts, settingsFields.ts; стили web/src/style.css.
- Штатное администрирование через портал; CLI — установка/аварийное восстановление. Не предлагать постоянный ручной обход вместо интерфейса.
- Автономность станции: без CDN и внешних шрифтов; зависимости/шрифты поставляются локально. Внешние интеграции и сборка Asterisk — отдельные настраиваемые возможности.
- Не переиспользовать пароли/ключи из примеров как реальные; ключ Fernet нужен для восстановления секретов и должен сохраняться отдельно.

## Разработка и проверки (команды из корня)

- Манифест server/pyproject.toml: Python >=3.12; CLAUDE.md описывает 3.13. Ruff target py312. PostgreSQL 16+; приёмка на Debian 13/PostgreSQL 17/Asterisk 22. Node 22 указан в исторических правилах; точные ограничения npm брать из package-lock.json, не предполагать пригодность любого Node 22.
- make setup: venv + editable server[dev]; make web-install: npm ci. Python-зависимости заданы нижними границами без lock; dev содержит необычное имя httpx2 — проверить назначение при настройке, не заменять молча.
- make migrate: Alembic upgrade head; make run: uvicorn на 8000. Нужны NODUS_DATABASE_URL и NODUS_SECRET_KEY; служба AGI запускается отдельно. Runtime дополнительно зависит от системных программ и окружения nodus.env.
- make test: pytest server/tests. conftest.py создаёт и удаляет отдельную БД на тест, нужен PostgreSQL и CREATEDB через NODUS_TEST_ADMIN_URL. Тестовый URL должен быть отдельным, не рабочим.
- make lint; scripts/check_offline.py, check_tips.py, check_dups.py; make web-test; make web-build (vue-tsc + vite); make check-all объединяет основные проверки.
- Позднее правило в STATE.md от 23.10 уточняет старый CLAUDE.md: для локального среза целевые тесты + lint/typecheck/подсказки; полный прогон при изменении общего кода и перед итоговым архивом серии. Всегда указывать фактически выполненное.
- make e2e: Playwright/Chromium и тестовая БД; make deploy-test меняет установку; asterisk-test/ha-test требуют root и настоящих служб. Не запускать на рабочей АТС ради обзора. Не копировать историческую команду killall в обычный процесс разработки.
- Перед выдачей архива пересобрать веб. make dist-lite — обновление существующей установки, исключает крупные Python-пакеты и исходники Asterisk. Чистая офлайн-установка требует полного комплекта; lite его не гарантирует. make dist/full изменяют BUILD, не запускать для простого чтения.

## Приёмка и открытые риски

- По приложенному отчёту: устранены дефекты 1–19, включая запуск PostgreSQL до standby.signal, потерю keepalived при ранней загрузке БД и SIP ACL/AMI. Плановая остановка около 4–6 с, авария около 22,6 с — исторические измерения конкретной сборки, не SLA.
- Нет аппаратного STONITH. Проверять изоляцию, холодную загрузку в обоих порядках, boot grace (180 с), линии времени БД, handover и возврат бывшего главного как связанные сценарии. Описан случай окна двух primary около 2,7 с при разошедшейся БД; не заявлять полной защиты от split-brain.
- Отчёт не покрывает всю регрессию последних изменений. Физический обрыв/питание и часть вариантов одновременной загрузки оставались непроверенными.
- По поздней STATE: команды/BLF/EXT Grandstream, Yealink, check-sync требуют аппаратной проверки; для Gigaset нужен экспорт. UI-тест не доказывает совместимость телефона.
- Перезагрузка телефонов: is_running действует отдельно в портале и AGI; совпадение двух прогонов отмечено как принятый остаточный риск. Общая координация — возможная отдельная задача.
- Память AGI: после загрузки Vosk возможна штатная ступень RSS; resource_service учитывает перезапуск/разогрев. Не объявлять утечку по одной ступеньке.
- Документы содержат противоречия/старую очередь: например support_report.py и интеграция 1С уже присутствуют, хотя встречаются как планы. Перед реализацией искать готовое.
- Наличие функций защиты, подписей и исторического аудита не равно новому аудиту безопасности. Состояние SSH-настроек стенда из приёмки надо проверять отдельно, оно не известно в этой среде.

## Как поддерживать память

После задачи записать в STATE.md результат, тесты и ограничения; здесь обновить актуальный статус/связи/риски. При изменении файлов индексные номера строк и хеши устаревают: пересоздать INDEX.json/CODE_INDEX.md/STRUCTURE.md либо явно отметить затронутые записи. Не сохранять секреты, временные пароли и полный диагностический дамп. Для новой сессии передать проект вместе с AGENTS.md, STATE.md и docs/navigation; межсессионная память вне файлов не гарантируется.
