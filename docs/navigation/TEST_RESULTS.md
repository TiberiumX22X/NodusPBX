# Проверки 03.11.2026

Снимок проекта: BUILD 20261027T055320Z. Код приложения и тесты не изменены.
Среда: Python 3.12.14, Node 24.19.0, npm 11.9.0; отдельная PostgreSQL 17 в Docker, localhost:55432. Установлены server[dev,e2e] и npm ci. pip check: зависимостей с конфликтами нет.

## Результаты

| Проверка | Результат |
|---|---|
| Vitest | 111 прошли, 30 файлов |
| TypeScript + Vite (npm run build) | Успешно; предупреждение: JS chunk больше 500 kB |
| Ruff | Успешно |
| scripts/check_offline.py | Успешно |
| scripts/check_tips.py | Успешно |
| scripts/check_dups.py | Успешно |
| Полный pytest | 927 passed, 5 failed, 29 skipped, 2 warnings; 424,06 с |
| Повтор test_sipguard.py + test_dbsetup.py после настройки среды | 17 passed, 2 warnings; 7,94 с |
| Браузерный e2e | Остановился на устаревшем шаге редактирования клавиш устройства |

Полный pytest не был повторён после двух настроек среды. Не складывать результаты повторного набора с полным как число уникальных тестов.

## Разбор пяти падений

- test_cores.py: test_process_makes_trace_without_gdb_and_prunes, test_process_runs_gdb_when_present, test_foreign_core_names_are_dropped. cores_apply.collect вызывает os.chown(target, 0, 0); UID среды 1000, поэтому PermissionError. Эти проверки остаются непройденными. Для них нужен подходящий root-стенд либо отдельная корректная изоляция системных вызовов в тестах; код не подменялся ради прохождения.
- test_dbsetup.py::test_provision_twice_rotates_passwords_and_keeps_database строит одно подключение без порта из NODUS_TEST_ADMIN_URL, получает 5432 вместо 55432. Повтор с PGPORT=55432 прошёл; затем весь файл тоже прошёл.
- test_sipguard.py::test_manual_ban_unban_expire пишет ACL в /etc/asterisk/pjsip_bans.conf, которого здесь нет. Поддерживаемая переменная NODUS_ACL_FILE направлена в отдельный /tmp/nodus-test-pjsip-bans.conf; весь файл прошёл.

## Пропущенные 29 проверок

- 4: сборочные скрипты требуют root.
- 13: резервные копии требуют pg_dump (не установлен в основной среде).
- 10: живой Asterisk, NODUS_LIVE и SIP/ODBC-окружение.
- 2: живые HA-кластеры, root и pg_createcluster.

Пропуск не означает прохождение. deploy-test и отдельные live-targets не запускались. Полный аудит безопасности и нагрузочные испытания не проводились.

## Браузерный сценарий

Запущен tests_e2e/run_e2e.py на отдельной БД nodus_e2e. Системный Chromium /usr/bin/chromium проверен реальным запуском; локальный адаптер /tmp/nodus-e2e-browser/sitecustomize.py задавал executable_path для Playwright, исходные тесты не менялись.

Сценарий прошёл первоначальную настройку, вход и ранние экраны, затем остановился на tests_e2e/e2e.py:243: ищет кнопку «Добавить кнопку» в dialog устройства. В web/src/views/DevicesView.vue такой кнопки уже нет: клавиши редактируются через отдельную кнопку «Клавиши» и KeysEditor.vue. Это рассогласование e2e с текущим интерфейсом. Шаги после остановки не проверены. Скриншот отказа: tests_e2e/out/fail.png. Сами изображения в этой задаче визуально не оценивались.

## Повторный запуск

Из корня проекта, после запуска сохранённого контейнера nodus-test-postgres:

```sh
PGPORT=55432 NODUS_ACL_FILE=/tmp/nodus-test-pjsip-bans.conf \
NODUS_TEST_ADMIN_URL=postgresql+psycopg://nodus_test:nodus_test@127.0.0.1:55432/postgres \
make test
```

Это локальные тестовые учётные данные, не доступ к рабочей станции. Контейнер создан из postgres:17 с digest sha256:3b0cda93be7c8dba2ed484d19393d93845dc3dafb88973e248ba8e6d99d784e1. После проверок остановлен, не удалён. В этой среде сетевые тесты/доступ к Docker требуют разрешённого запуска вне сетевой песочницы.

Сырые журналы текущего запуска: /tmp/nodus-server-test.log, /tmp/nodus-server-results.xml, /tmp/nodus-web-test.log, /tmp/nodus-web-build.log, /tmp/nodus-e2e-current.log, /tmp/nodus-recheck.log. Они временные; отчёт фиксирует итоги без копирования временных паролей из трассировок.
