# Карта проекта NodusPBX

NodusPBX — управление IP-АТС Asterisk с русским веб-интерфейсом, автономной установкой и парой active/standby. Стек исходников: FastAPI, SQLAlchemy, Alembic, PostgreSQL; Vue 3, TypeScript, Vite; Asterisk/PJSIP, AMI и FastAGI. Подробные соответствия сервисов и тестов сохранены в MEMORY.md.

## Потоки

Кандидат 0069 добавляет `dispatch_live.py` (AMI → живое табло/каналы, вместо зависимости от CDR) и `password_recovery.py` / `models.access.PasswordRecovery`: администратор либо CLI выдаёт одноразовый код, а форма «Забыли пароль?» меняет пароль через `/api/auth/recover-password` и возвращает ко входу с сохранением 2FA. На рабочей станции эти изменения ещё не установлены.

С локального среза 0068 телефоны обращаются к отдельной `nodus-provision.service` → `provision_app.py` → `routers/phones.py:prov_router` → PostgreSQL. Этот вход всегда HTTP (по умолчанию прежний порт 8000), без административного API. Портал и диспетчер используют `nodus.service` / `main.py` на отдельном порту 8443 с управляемым HTTPS; `/prov` там не публикуется. Срез пока не установлен на рабочей АТС. См. [описание](HTTP_PROVISIONING_RELEASE_2026-11-06.md).

```mermaid
flowchart TD
  UI[Vue: web/src/main.ts и Shell.vue] --> API[FastAPI: server/nodus/main.py и routers]
  API --> AUTH[deps.py: сессии и разрешения]
  API --> SVC[Сервисы server/nodus]
  SVC --> DB[(PostgreSQL: models и migrations)]
  DB --> SYNC[asterisk_sync: hooks и realtime]
  SYNC --> AST[Asterisk PJSIP]
  AST --> AGI[agi_server: FastAGI и фоновые циклы]
  AGI --> CALL[callplan и routing_service]
  AGI --> EV[health_service → events_service]
  EV --> DB
  API --> APPLY[apply_service: файл запроса]
  APPLY --> ROOT[systemd → root-helper: белый список]
```

## Каталоги

| Каталог | Назначение |
|---|---|
| server/nodus/routers | HTTP/WebSocket API, зависимости доступа, аудит |
| server/nodus/models | ORM-модели; реальная схема также зависит от миграций |
| server/nodus/*_service.py | Прикладная логика и фоновые задачи |
| migrations/versions | Последовательные Alembic-миграции до 0066 |
| web/src/views | Экраны и вкладки портала |
| web/src/components | Общие компоненты; формы и действия переиспользуются |
| web/src/api.ts, session.ts | API-типы, запросы, сессия и разрешения |
| deploy | Установка, обновление, откат, systemd, root-helper, шаблоны Asterisk/HA |
| server/tests | Серверные проверки, включая отдельно включаемые живые сценарии |
| web/src/*.test.ts | Веб-тесты; также искать тесты во вложенных каталогах |
| tests_e2e | Браузерные сценарии и установка/обновление |
| scripts | Проверки offline/tips/dups и генератор навигации |
| docs | Предметные инструкции, требования и протоколы |

## Подсистемы и владельцы кода

| Подсистема | Основные точки |
|---|---|
| Авторизация и безопасность | deps.py, auth_service.py, security.py, models/access.py, routers/auth.py |
| Номера, маршруты, звонки | numbering_service.py, routing_service.py, callplan.py, agi_server.py |
| Телефоны и настройка аппаратов | provisioning.py, phone_catalog.py, phone_profiles.py, routers/phones.py, routers/phone_workspace.py |
| Записи, архив, копии | recording_policy.py, archive_service.py, backup_service.py, recsync.py |
| События и уведомления | health_service.py, events_service.py, notify_service.py, routers/events.py, EventsView.vue |
| Ресурсы и мониторинг | resource_service.py, metrics_service.py, logwatch.py |
| Сеть и ОС | os_service.py, os_apply.py, firewall_service.py, fw_apply.py, tls_service.py |
| HA | ha.py, ha_params.py, peer_channel.py, join_package.py, deploy/ha |
| Интеграции | ldap_service.py, onec_service.py, webhook_service.py, syslog_service.py |
| Расшифровка | transcribe_service.py, Vosk и ffmpeg |
| Привилегированные действия | apply_service.py → deploy/root-helper.sh; запрос-файл и systemd |

## Рабочие правила

Начинать с AGENTS.md и MEMORY.md. CLAUDE.md хранит исторические договорённости, часть ранних утверждений устарела (веб и LDAP уже существуют). Штатное администрирование через портал; SSH в этой сессии использовался для запрошенной диагностики. Секреты не сохранять в документации. Новые миграции не заменяют старые. Изменения моделей учитывать в конфигурационном экспорте, копиях, ролях БД и HA.

Makefile задаёт setup, test, lint, web-install, web-test, web-build, check-all; тесты БД требуют отдельного PostgreSQL и NODUS_TEST_ADMIN_URL. Команды make ориентированы на Linux. deploy-test, asterisk-test и ha-test воздействуют на среду и не запускаются на рабочей АТС ради обзора. Сборка dist меняет BUILD; для обновления документации не нужна.

## Что не подтверждено текущей сессией

Полная идентичность файлов станции архиву, ревизия её БД, аппаратные сценарии телефонов, реальный провайдер, NAT/качество звука, нагрузка и полное переключение двух узлов. Прошлые лабораторные результаты не заменяют эти проверки.


## Меню, 11.11.2026, этап 1

Каталог web/src/navigation.ts задаёт группы/названия/права/подсветку; SidebarNavigation.vue и GlobalSearch.vue используют его. Shell.vue сохраняет выбор экранов и ограничения; RangesTab теперь в ExtensionsView, NumberingView называется Права звонков. Протокол MENU_RESTRUCTURE_RELEASE_2026-11-11.md. Остальные изменения общей UX-схемы пока не реализованы.


## Настройки по разделам, этап 2 — 11.11.2026

См. SETTINGS_LAYOUT_RELEASE_2026-11-11.md. settingsLocations.ts → SectionSettings.vue → SettingsView.vue; это общий редактор перенесённых секций. unsavedChanges.ts — реестр предупреждений SettingsView/SettingsForm/PolicyTab. Shell/SystemToolView переиспользуют системные вкладки как отдельные страницы, UsersView и ExtensionsView проверяют доступ на каждом дочернем экране. Старые URL перенаправляются в Shell. API и серверная схема не менялись.


## Проверка готовности, 11.11.2026

readiness_service.py + routers/readiness.py → ReadinessView.vue, вход через Shell/navigation/Главную. GET-only по nodes.manage, без боевого callplan/записи событий. Общий stationtime.station_tz(strict=True) позволяет диагностировать неверный пояс без изменения штатного fallback. Используются только чистые status/listing функций, не check/apply/create. Протокол READINESS_RELEASE_2026-11-11.md.
