# Индекс кода версии 0066

Обновлён после среза телефонов 03.11.2026. Номера строк относятся к текущему исходному коду.

## Python-модули

### `deploy/ast_conftrial.py`
Проверка настроек станции новой версией Asterisk в изоляции (запускает ast-build.sh от root).

`rewrite_pjsip`:47, `rewrite_odbc_ini`:53, `database_of`:57, `find_problems`:62, `free_port`:67, `sh`:73, `as_pg`:84, `run`:88, `ask`:151

### `migrations/env.py`


`_url`:17, `run_migrations_offline`:27, `run_migrations_online`:38

### `migrations/versions/0001_core_schema.py`
core schema

`upgrade`:18, `downgrade`:458

### `migrations/versions/0002_seed_and_audit_guard.py`
Начальные значения и защита журнала действий

`upgrade`:59, `downgrade`:132

### `migrations/versions/0003_auth.py`
Вход в портал: блокировки, срок пароля, второй фактор, настройки политики

`upgrade`:33, `downgrade`:74

### `migrations/versions/0004_numbering.py`
Номерной план: направления набора, профили прав, правила; профиль у номера и группы

`_audit_cols`:18, `upgrade`:36, `downgrade`:163

### `migrations/versions/0005_station_name.py`
Название станции

`upgrade`:18, `downgrade`:27

### `migrations/versions/0006_phones_directory.py`
Телефоны (модели, устройства, кнопки BLF) и справочник сотрудников

`upgrade`:31, `downgrade`:207

### `migrations/versions/0007_trunks_routes.py`
Транки, входящие и исходящие маршруты

`upgrade`:18, `downgrade`:189

### `migrations/versions/0008_antifraud.py`
Антифрод: списки номеров, правила, журнал входящих, события, жалобы

`upgrade`:20, `downgrade`:269

### `migrations/versions/0009_callflow.py`
Группы вызова, расписания, конференц-комнаты; новые назначения входящих маршрутов

`upgrade`:18, `downgrade`:221

### `migrations/versions/0010_pjsip.py`
Таблицы PJSIP realtime для Asterisk и настройки asterisk.*

`upgrade`:305, `downgrade`:335

### `migrations/versions/0011_calls.py`
calls

`upgrade`:18, `downgrade`:91

### `migrations/versions/0012_prov_url.py`
Адрес выдачи настроек и справочника для телефонов

`upgrade`:16, `downgrade`:27

### `migrations/versions/0013_queues.py`
queues

`upgrade`:16, `_extend_destinations`:141, `downgrade`:168

### `migrations/versions/0014_paging.py`
paging

`upgrade`:17, `downgrade`:70

### `migrations/versions/0015_reports.py`
reports

`upgrade`:17, `downgrade`:35

### `migrations/versions/0016_recsync.py`
recordings sync setting

`upgrade`:15, `downgrade`:25

### `migrations/versions/0017_backups.py`
backup settings

`upgrade`:22, `downgrade`:30

### `migrations/versions/0018_events.py`
events

`upgrade`:17, `downgrade`:72

### `migrations/versions/0019_archive.py`
external archive of recordings

`upgrade`:25, `downgrade`:37

### `migrations/versions/0020_api_tokens.py`
api_tokens

`upgrade`:17, `downgrade`:41

### `migrations/versions/0021_grandstream.py`
Grandstream: параметры моделей, шаблоны кнопок, вторая линия, прошивки

`upgrade`:22, `downgrade`:62

### `migrations/versions/0022_network.py`
Сеть станции: адрес привязки SIP, локальные сети, внешний адрес (NAT), диапазон RTP

`upgrade`:24, `downgrade`:32

### `migrations/versions/0023_disk.py`
Контроль диска и автоочистка записей: настройки disk.*

`upgrade`:26, `downgrade`:34

### `migrations/versions/0024_recording_policy.py`
Политика записи: режимы для внутренних и внешних звонков и список добавочных и линий

`upgrade`:22, `downgrade`:49

### `migrations/versions/0025_media.py`
Музыка на удержании и системные сообщения

`upgrade`:21, `downgrade`:39

### `migrations/versions/0026_conference_ext.py`
Конференции: модераторы, PIN модератора, запись, группы участников

`upgrade`:15, `downgrade`:60

### `migrations/versions/0027_sip_settings.py`
Настройки SIP: порты, сроки регистрации, таймеры сессий, DSCP, предел длительности вызова

`upgrade`:30, `downgrade`:38

### `migrations/versions/0028_transfer_callerid.py`
CallerID при переводе вызова

`upgrade`:15, `downgrade`:23

### `migrations/versions/0029_maintenance.py`
Обслуживание: журнал Asterisk, трассировка SIP

`upgrade`:21, `downgrade`:29

### `migrations/versions/0030_wizard.py`
Мастер первоначальной настройки

`upgrade`:20, `downgrade`:32

### `migrations/versions/0031_system_update.py`
Обновление и восстановление из портала

`upgrade`:19, `downgrade`:27

### `migrations/versions/0032_secrets_tls.py`
Секреты станции, сертификат, подключение хранилища архива из портала

`upgrade`:19, `downgrade`:58

### `migrations/versions/0033_os_settings.py`
Настройки ОС из портала: время на подтверждение сетевого изменения

`upgrade`:15, `downgrade`:23

### `migrations/versions/0034_queue_members_reason_paused.py`
Колонка reason_paused в queue_members: её требует Asterisk 22 в realtime-таблице участников очереди

`upgrade`:15, `downgrade`:19

### `migrations/versions/0035_numberplan_rules.py`
Антифрод: реестр плана нумерации, правила «несуществующий номер» и «волна»

`upgrade`:37, `downgrade`:77

### `migrations/versions/0036_idle_backup_schedule_confop.py`
автовыход, расписание копий, второй фактор по желанию, роль оператора конференций

`upgrade`:24, `downgrade`:54

### `migrations/versions/0037_user_soft_delete.py`
мягкое удаление пользователей

`upgrade`:15, `downgrade`:20

### `migrations/versions/0038_recordings_delete.py`
право на удаление записей разговоров

`upgrade`:15, `downgrade`:28

### `migrations/versions/0039_device_modules.py`
модули расширения у телефона

`upgrade`:15, `downgrade`:21

### `migrations/versions/0040_call_forwards.py`
переадресация добавочных

`upgrade`:15, `downgrade`:54

### `migrations/versions/0041_sound_language.py`
язык голосовых подсказок станции

`upgrade`:15, `downgrade`:23

### `migrations/versions/0042_dispatcher_permission.py`
роль «Диспетчер» получает право рабочего места диспетчера

`upgrade`:15, `downgrade`:25

### `migrations/versions/0043_webrtc.py`
софтфон в браузере: признак WebRTC у добавочного

`upgrade`:15, `downgrade`:20

### `migrations/versions/0044_cdr_forwarded.py`
звонок, ушедший по переадресации на внешний номер

`upgrade`:15, `downgrade`:22

### `migrations/versions/0045_alerts.py`
аварийное оповещение: сценарии, приоритет и повторы у запусков, права

`upgrade`:16, `downgrade`:71

### `migrations/versions/0046_voicemail.py`
голосовая почта: ящики, сообщения, настройки, право

`upgrade`:21, `downgrade`:71

### `migrations/versions/0047_queue_reports_webhooks.py`
журнал очередей Asterisk (queue_log), отчёты по очередям, webhook событий звонков

`upgrade`:22, `downgrade`:77

### `migrations/versions/0048_call_quality.py`
качество связи: показатели RTCP в журнале звонков, пороги

`upgrade`:21, `downgrade`:36

### `migrations/versions/0049_sipguard.py`
защита SIP от подбора паролей: блокировки адресов, настройки

`upgrade`:23, `downgrade`:47

### `migrations/versions/0050_transcripts.py`
расшифровка записей разговоров в текст: таблица и настройки

`upgrade`:22, `downgrade`:46

### `migrations/versions/0051_resources.py`
замеры памяти и дескрипторов служб станции, пороги роста

`upgrade`:23, `downgrade`:43

### `migrations/versions/0052_ldap.py`
справочник из каталога LDAP/Active Directory: поле ldap_dn и настройки подключения

`upgrade`:36, `downgrade`:51

### `migrations/versions/0053_directory_status.py`
справочник: почта, статус «уволен», источник 1С (OData / файл)

`upgrade`:38, `downgrade`:58

### `migrations/versions/0054_firewall.py`
сетевая защита (nftables): сети, правила для служб, настройки

`upgrade`:28, `downgrade`:53

### `migrations/versions/0055_transcribe_manual.py`
расшифровка: ручная очередь, состояние службы, перезагрузка модели

`upgrade`:20, `downgrade`:33

### `migrations/versions/0056_phone_seen.py`
когда добавочный последний раз был в сети; пороги событий по телефонам

`upgrade`:22, `downgrade`:40

### `migrations/versions/0057_syslog_logins_boot.py`
внешний syslog, события входа, перезагрузки и размера журналов

`upgrade`:28, `downgrade`:47

### `migrations/versions/0058_message_packs.py`
Системные сообщения: звуки из языкового пакета

`upgrade`:21, `downgrade`:29

### `migrations/versions/0059_moh_pack_tracks.py`
Музыка на удержании: звуки из языкового пакета

`upgrade`:15, `downgrade`:25

### `migrations/versions/0060_caller_name_pai.py`
Имя звонящего: передача в P-Asserted-Identity (по умолчанию выключена)

`upgrade`:15, `downgrade`:25

### `migrations/versions/0061_asterisk_gpg.py`
Ключ подписи GPG для архивов Asterisk (вносит владелец в портале)

`upgrade`:15, `downgrade`:28

### `migrations/versions/0062_antifraud_outbound.py`
Антифрод: правило «частые исходящие за рубеж и на платные номера»

`upgrade`:18, `downgrade`:31

### `migrations/versions/0063_dispatch_favorites.py`
Избранные добавочные диспетчера

`upgrade`:16, `downgrade`:33

### `migrations/versions/0064_phone_reboot_schedule.py`
Перезагрузка телефонов: пачки и расписание

`upgrade`:24, `downgrade`:40

### `migrations/versions/0065_brand_logo.py`
Логотип станции

`upgrade`:16, `downgrade`:33

### `migrations/versions/0066_phone_workspace.py`
Профили и индивидуальные параметры телефонов.

`upgrade`:17, `downgrade`:71

### `scripts/check_dups.py`
Защита от повторов: общие вещи живут в одном месте, копии в новом коде не допускаются.



### `scripts/check_offline.py`
Проверка правила «у узлов нет интернета»: в коде не должно быть внешних CDN и шрифтов.

`main`:16

### `scripts/check_tips.py`
Правило проекта: у каждого действия и поля интерфейса есть подсказка при наведении (title).

`template_of`:21, `problems`:31, `main`:50

### `server/nodus/__init__.py`
NodusPBX: сервер управления АТС.



### `server/nodus/agi_server.py`
FastAGI-служба: Asterisk спрашивает здесь, что делать с вызовом.

`plan_vars`:60, `_arg`:94, `_int`:98, `_log_call`:102, `transfer_caller`:130, `_lang`:144, `_limits`:154, `handle_route`:159, `_read_env`:232, `_args`:242, `_route`:247, `_register_later`:256, `make_handler`:293, `_purge_loop`:324, `_sync_loop`:345, `_archive_loop`:387, `_backup_loop`:432, `_transcribe_loop`:471, `_notify_loop`:492, `_syslog_loop`:522, `_webhook_loop`:542, `_resource_loop`:565, `_ldap_loop`:598, `_quality_loop`:634, `_trunk_loop`:654, `_trace_loop`:683, `_stale_loop`:704, `_disk_loop`:724, `_reboot_loop`:751, `serve`:764, `run`:794, `work`:282, `work`:294, `handler`:303, `work`:329, `work`:355, `work`:395, `work`:440, `work`:476, `work`:498, `work`:527, `work`:548, `work`:571, `work`:604, `work`:639, `work`:659, `work`:687, `work`:729, `work`:711

### `server/nodus/alert_service.py`
Аварийное оповещение: сценарии, запуск одной кнопкой, отбой.

`AlertError`:26, `audience_of`:32, `active_jobs`:43, `_job`:50, `launch`:65, `clear`:86, `__init__`:27

### `server/nodus/ami.py`
Минимальный клиент AMI (интерфейс управления Asterisk): вход и вызов (Originate).

`AmiError`:21, `settings_from_env`:25, `Ami`:32, `__init__`:33, `connect`:46, `close`:60, `_fail_all`:67, `_read_loop`:78, `_dispatch`:107, `_send`:136, `action`:149, `command`:160, `action_list`:167, `originate`:181, `originate_queued`:204

### `server/nodus/antifraud_service.py`
Антифрод: нормализация номеров, списки, правила, решение по входящему вызову.

`normalize_number`:34, `normalize_pattern`:42, `pattern_type`:54, `pattern_matches`:62, `_group_chain`:74, `lookup_lists`:88, `observation`:107, `DbRegistry`:131, `registry_status`:158, `classify_number`:171, `_rules`:175, `_record_event`:179, `_extension`:195, `on_incoming`:201, `on_outbound`:281, `_hour_in`:325, `on_hangup`:331, `__init__`:134, `has_code`:137, `in_ranges`:143

### `server/nodus/apply_service.py`
Задания для помощника с правами root: применение сети, обновление, откат, восстановление.

`ApplyError`:41, `req_dir`:48, `files_dir`:52, `state_file`:56, `kept_dir`:60, `fingerprint`:65, `helper_installed`:70, `_read_json`:75, `job`:83, `progress`:116, `status`:139, `versions`:149, `log_tail`:154, `submit`:162, `request`:179, `__init__`:42

### `server/nodus/archive_service.py`
Внешний архив: копирование записей и резервных копий на хранилище (NAS и т. п.).

`mount_point`:41, `ArchiveError`:48, `configured`:52, `_cfg`:59, `check_config`:69, `real_runner`:85, `is_mounted`:97, `mount_request`:101, `ensure_mounted`:126, `_root`:144, `_url`:153, `_rel`:157, `_copy_file`:164, `test_target`:176, `_password`:195, `push_recordings`:204, `push_backups`:237, `pending`:255, `archived`:261, `write_status`:266, `read_status`:274, `cycle`:281, `run`:86

### `server/nodus/ast_switch.py`
Переключение версии Asterisk от root: включить собранную рядом версию, подтвердить, откатить.

`SwitchError`:40, `_env`:44, `opt`:48, `etc`:52, `dropin_file`:56, `varlib`:61, `legacy_bin`:65, `state_file`:69, `read_state`:73, `write_state`:81, `run`:90, `required_modules`:97, `binary_and_conf`:104, `active_label`:110, `write_version_conf`:117, `build_datadir`:152, `write_dropin`:170, `arm_timer`:184, `set_current`:204, `endpoints_loaded`:211, `selftest_call`:222, `smoke`:239, `apply_label`:279, `asterisk_running`:293, `should_restart`:299, `_validate`:314, `switch`:330, `_restore`:361, `prepare`:370, `promoted`:390, `_is_standby`:406, `confirm`:414, `revert`:435, `boot`:461, `main`:475, `ask`:243

### `server/nodus/asterisk_sync.py`
Синхронизация настроек Asterisk: из добавочных и транков строятся таблицы PJSIP realtime.

`queue_name`:50, `trunk_endpoint`:54, `_yn`:58, `callerid_string`:65, `md5_cred`:75, `_allow`:79, `build`:83, `_build_queues`:210, `sync`:243, `_reload`:262, `install_hooks`:272, `_flag`:276, `_clear`:283, `_run`:287

### `server/nodus/asterisk_versions.py`
Версии Asterisk рядом: список, сборка из скачанного или загруженного архива, удаление.

`VersionError`:33, `opt_dir`:40, `catalog_path`:44, `catalog`:49, `check_version`:57, `check_version_raw`:67, `active_binary`:75, `running_version`:81, `_read`:97, `state_dir`:105, `installed`:109, `build_job`:133, `build_log`:138, `last_report`:146, `switch_state`:150, `calls_now`:157, `phones_registered`:167, `overview`:177, `gpg_state`:203, `set_gpg`:208, `clear_gpg`:222, `write_gpg_files`:227, `_ensure_free`:240, `request_build`:248, `_switch_guard`:263, `wait_info`:276, `cancel_wait`:282, `request_switch`:286, `wait_tick`:327, `request_decision`:347, `request_drop`:360, `__init__`:34

### `server/nodus/audit.py`


`write_audit`:8

### `server/nodus/auth_service.py`
Логика входа: политика паролей, блокировки, сессии, второй фактор.

`PolicyError`:17, `check_password_policy`:21, `find_user`:36, `is_locked`:40, `register_failure`:44, `register_success`:66, `revoke_sessions`:71, `role_name`:82, `totp_required`:86, `get_totp`:90, `has_confirmed_totp`:94, `permission_codes`:99, `password_expired`:109

### `server/nodus/backup_service.py`
Резервные копии: дамп базы, ключи и настройки узла одним архивом на самом узле.

`BackupError`:33, `env_file`:37, `backup_dir`:41, `_ensure_dir`:45, `_pg_url`:50, `_sha`:57, `_migration_head`:65, `create`:77, `listing`:121, `path_of`:134, `verify`:143, `prune`:167, `due`:184, `stream`:206

### `server/nodus/callflow_service.py`
Группы вызова, расписания, комнаты: общие проверки номеров, назначений и рабочих часов.

`number_owner`:34, `check_new_number`:56, `validate_dest`:64, `dest_label`:75, `usages`:90, `_minutes`:145, `validate_hours`:150, `schedule_state`:177

### `server/nodus/callplan.py`
План вызова: что делать Asterisk с вызовом. Чистая логика на данных БД, без сети.

`_reject`:44, `_ext_by_number`:48, `_active`:54, `_ring_timeout`:59, `_group_steps`:63, `_queue_plan`:93, `_sound_path`:102, `_ivr_plan`:110, `plan_ivr_choice`:119, `_trunk_steps`:142, `_forward_steps`:158, `_ext_steps`:175, `_dest_steps`:199, `_plan_dest`:211, `plan_internal`:258, `_plan_internal`:266, `plan_incoming`:305, `mark_answered`:323

### `server/nodus/cdr_review.py`
Разбор журнала звонков (CSV Yeastar): что сделал бы антифрод, ничего не блокируя.

`ReviewError`:32, `_decode`:36, `_parse_time`:43, `review`:52, `cell`:80

### `server/nodus/cdr_service.py`
Журнал звонков и записи: начало и конец звонка, путь записи, чистка по срокам хранения.

`peer_name`:28, `node_name`:34, `start_call`:38, `forward_info`:73, `recording_path`:94, `_sha256`:103, `finish_call`:111, `register_recording`:145, `purge`:171, `summary`:192

### `server/nodus/cli.py`
Служебные команды: первый администратор, разблокировка, сброс второго фактора.

`_password`:22, `create_admin`:29, `main`:42

### `server/nodus/clock.py`
Текущее время в UTC. Отдельный модуль, чтобы тесты могли подменять часы.

`utcnow`:6

### `server/nodus/conference_service.py`
Конференции: модераторы, живой список участников, отключение, вызов группы, запись.

`ConfError`:40, `ami_factory`:46, `_seconds`:50, `is_moderator`:55, `moderators`:70, `set_moderators`:80, `apply_moderator`:101, `_number`:115, `_members`:122, `_live`:131, `_run`:159, `live`:168, `is_active`:172, `_control`:180, `control`:220, `group_members`:228, `set_group_members`:238, `_invite`:260, `_invite_members`:283, `invite_group`:311, `invite_one`:319, `absent`:335, `group_names`:386, `__init__`:41

### `server/nodus/config_service.py`
Выгрузка и загрузка всей конфигурации станции одним файлом.

`ConfigError`:155, `_skip_setting`:161, `_key`:168, `seal`:173, `unseal`:179, `_ser`:196, `_de`:206, `_secret_out`:222, `export_payload`:234, `export_file`:256, `check_passphrase`:261, `_table_of`:269, `preview`:273, `warnings`:288, `_order_self`:301, `apply`:323, `import_file`:404, `__init__`:156

### `server/nodus/cores_apply.py`
Дампы падений Asterisk: включение сбора и разбор дампов (запускается от root).

`core_dir`:44, `incoming_dir`:48, `sysctl_file`:52, `dropin_file`:56, `pattern_file`:64, `asterisk_bin`:68, `CoresError`:72, `run`:76, `enabled`:89, `_share_with_portal`:93, `enable`:100, `disable`:129, `_cores`:145, `_regular`:154, `_stable`:163, `collect`:177, `backtrace`:202, `prune`:229, `process`:244, `main`:264

### `server/nodus/cores_service.py`
Дампы падений Asterisk для портала: состояние сбора, список, текст трассировки.

`CoresError`:20, `listing`:26, `status`:48, `trace_text`:57, `traces`:71, `__init__`:21

### `server/nodus/countries.py`
Названия стран по коду номера (ITU-T E.164) для журнала звонков.

`country_of`:55

### `server/nodus/csvsafe.py`
Выгрузка в CSV без опасных формул: ячейка с началом = + - @ не выполняется в Excel.

`cell`:14, `SafeWriter`:20, `writer`:32, `__init__`:21, `writerow`:24, `writerows`:27

### `server/nodus/db.py`
Основа работы с БД: базовый класс, общие поля учёта, подключение.

`Base`:21, `IdMixin`:25, `AuditFieldsMixin`:31, `SoftDeleteMixin`:46, `database_url`:53, `make_engine`:61, `schema_filter`:66, `updated_by`:42

### `server/nodus/dbsetup.py`
Роли и права PostgreSQL при установке.

`_connect`:32, `provision`:39, `apply_grants`:65, `env_lines`:107, `main`:120, `url`:108

### `server/nodus/deps.py`
Зависимости FastAPI: БД, текущая сессия, проверка прав.

`get_engine`:28, `get_db`:35, `Ctx`:41, `client_ip`:49, `_load`:53, `any_stage`:66, `mfa_done`:72, `full_access`:78, `bearer`:84, `_from_token`:89, `resolve`:115, `require_permission`:129, `require_any`:139, `dep`:130, `dep`:142

### `server/nodus/diag_service.py`
Диагностика из портала: состояние и перезапуск служб, запросы Asterisk только на чтение.

`catalog`:58, `build_command`:63, `_ask`:75, `run_query`:84, `unit_status`:96, `all_status`:120

### `server/nodus/disk_service.py`
Контроль места на дисках узла и автоочистка записей при заполнении раздела.

`usage`:27, `_device`:41, `_targets`:53, `level_for`:69, `status`:77, `check`:96, `autoclean`:123

### `server/nodus/dispatch_service.py`
Панель диспетчера: табло добавочных, вызовы выбранного номера, справочник, перевод, перехват.

`DispatchError`:37, `ami_factory`:43, `_active`:47, `_names`:62, `_label`:69, `_seconds`:73, `board`:78, `my_calls`:135, `_tokens`:158, `_hit`:162, `directory_search`:167, `_check_target`:214, `_check_ext`:221, `_bridged_channel`:230, `_transfer`:239, `transfer`:253, `_pickup`:266, `pickup`:278, `__init__`:38, `add`:175

### `server/nodus/events_service.py`
Центр событий: создание (с повторами), закрытие, подтверждение.

`emit`:19, `resolve`:54, `acknowledge`:63, `purge`:72, `trunk_event`:82

### `server/nodus/firewall_service.py`
Сетевая защита станции (nftables): сети, правила для служб, подсказки сетей, расчёт правил.

`FwError`:38, `parse_net`:47, `nets`:61, `add_net`:65, `remove_net`:81, `_int`:98, `portal_port`:105, `catalog`:112, `get_services`:129, `set_services`:141, `validate_services`:148, `_slash24`:170, `_covered`:180, `suggestions`:185, `auto_setup`:242, `_ports`:260, `_addr_sets`:267, `_allow_lines`:273, `compute`:291, `state_file`:386, `helper_state`:390, `nft_present`:402, `write_params`:406, `__init__`:39, `offer`:190

### `server/nodus/forward_service.py`
Переадресация добавочных: какие правила действуют сегодня и как они читаются в таблице.

`today`:31, `status`:39, `active_rules`:50, `target_text`:57, `would_loop`:70

### `server/nodus/fw_apply.py`
Сетевая защита от root: загрузка правил nftables с автооткатом, подтверждение, откат, запуск.

`FwError`:39, `run`:43, `_state_file`:59, `read_state`:63, `write_state`:71, `keep_file`:81, `validate_body`:85, `present`:99, `snapshot`:103, `load_text`:108, `_drop_table`:112, `_restore`:116, `apply`:123, `confirm`:154, `revert`:169, `disable`:183, `boot`:191, `main`:202

### `server/nodus/ha.py`
Два узла active/standby: потоковая репликация PostgreSQL, переключение по сигналам keepalived.

`HaError`:39, `detect_pg_version`:49, `HaConfig`:61, `check_config`:117, `decide`:145, `Shell`:165, `RealShell`:176, `_ok`:201, `read_env`:210, `pg_state`:219, `lsn_to_int`:230, `parse_controldata`:235, `parse_history`:250, `follow_verdict`:260, `status_path`:282, `read_status`:286, `Node`:298, `rsyncd_conf`:985, `keepalived_conf`:999, `main`:1008, `watch_list`:81, `load`:85, `dump`:105, `data_dir`:109, `etc_dir`:113, `run`:166, `ok`:177, `run`:180, `__init__`:299, `local_state`:307, `peer_state`:311, `stop_services`:316, `start_services`:320, `disable_autostart`:332, `pg`:337, `promote`:340, `psql`:348, `prepare_postgres`:356, `setup_rsync`:386, `basebackup`:419, `drop_peer_slot`:450, `write_standby_conf`:466, `_mark_standby`:480, `boot_check`:488, `local_control`:533, `peer_history`:539, `check_follow`:557, `follow`:569, `watch_ok`:582, `vip_held`:592, `_state`:596, `_save_state`:602, `fence`:607, `uptime`:629, `log`:636, `mark_handover`:645, `clear_handover`:660, `peer_handed_over`:666, `on_event`:682, `record_roles`:753, `alert`:780, `check`:824, `_check`:836, `maybe_peer_tick`:866, `maybe_sweep`:879, `collect`:892, `write_status`:920, `_active`:929, `switchover`:936

### `server/nodus/ha_params.py`
Проверка параметров пары узлов для помощника root: python -m nodus.ha_params IN ARGS ENV.

`init_args`:18, `env_text`:40, `main`:52

### `server/nodus/health_service.py`
Контроль состояния станции: остановка служб и сбои фоновых задач → события.

`_short`:116, `task_ok`:127, `task_failed`:139, `unit_state`:161, `_expected`:180, `service_states`:186, `last_exit_reason`:203, `_watch_restarts`:219, `check_services`:245, `_emit_once`:280, `check_helper`:292, `check_ast_wait`:347, `check_transcribe`:366, `check_cluster`:387, `check_phones`:438, `check_time`:518, `check_database`:543, `_worst`:632, `overview`:636, `cycle`:716, `watch`:743

### `server/nodus/hints_service.py`
Подсказки состояния (hints) для кнопок BLF.

`hints_path`:29, `render`:33, `write`:46, `apply_hints`:63, `forget`:80, `work`:66

### `server/nodus/join_package.py`
Пакет подключения второго узла: параметры пары и ключи главного узла, зашифрованные фразой.

`PackageError`:21, `_key`:25, `seal`:30, `open_`:38

### `server/nodus/ldap_service.py`
Справочник сотрудников из каталога LDAP / Active Directory.

`LdapError`:36, `_cfg`:42, `has_password`:50, `connect`:54, `_first`:84, `fetch`:91, `_disabled`:144, `check`:152, `_digits`:162, `_extension_map`:166, `_match_extension`:171, `_mobile`:180, `_scope`:184, `_fields`:189, `_current`:195, `plan`:199, `apply`:225, `sync_due`:271, `__init__`:37

### `server/nodus/logwatch.py`
Контроль входов, перезагрузок и размера журналов → события.

`network_of`:39, `_burst`:51, `_new_networks`:76, `check_logins`:120, `expect_reboot`:126, `_boot_id`:131, `check_boot`:139, `dir_size`:171, `logs_size_mb`:183, `check_logs`:187

### `server/nodus/main.py`


`lifespan`:76, `security_headers`:108, `health`:183, `_web_dir`:188, `mount_web`:195, `spa`:201

### `server/nodus/maintenance_service.py`
Обслуживание: просмотр журналов и трассировка SIP.

`MaintError`:44, `ami_factory`:50, `_tail_bytes`:57, `filter_lines`:76, `read_log`:96, `_command`:121, `_run`:132, `_state_row`:141, `_log_size`:148, `trace_state`:155, `start_trace`:167, `stop_trace`:186, `check_expiry`:197, `parse_trace`:212, `trace_messages`:237, `trace_as_text`:262, `__init__`:45

### `server/nodus/media_service.py`
Музыка на удержании и системные сообщения (неверный номер, занято, ошибка набора).

`sounds_dir`:38, `moh_dir`:42, `tracks`:46, `pack_tracks`:50, `sound_base`:55, `messages`:63, `message_packs`:67, `message_base`:71, `usages`:79, `sync_moh_dir`:92, `write_silence`:119, `_reload`:128, `reload_moh`:143, `attach_messages`:153, `sound_exists`:172

### `server/nodus/metrics_service.py`
Выгрузка состояния станции для систем мониторинга: Prometheus (текст) и Zabbix (JSON).

`collect`:39, `_esc`:84, `prometheus`:88, `flat`:101

### `server/nodus/models/__init__.py`




### `server/nodus/models/access.py`
Пользователи портала, роли, права, сессии, журнал действий.

`Role`:27, `Permission`:35, `RolePermission`:42, `User`:52, `UserTotp`:72, `Session`:85, `AuditLog`:98

### `server/nodus/models/antifraud.py`
Антифрод: списки номеров, правила, журнал входящих, лента событий, жалобы.

`NumberListEntry`:27, `FraudRule`:53, `InboundAttempt`:71, `FraudEvent`:83, `FraudComplaint`:106, `NumberplanRange`:120

### `server/nodus/models/apitokens.py`
Токены доступа к API для внешних систем (CRM, отчёты). Сам токен не хранится, только хеш.

`ApiToken`:24

### `server/nodus/models/callflow.py`
Обработка вызовов: группы вызова, расписания с праздниками, конференц-комнаты.

`RingGroup`:25, `RingGroupMember`:46, `Schedule`:59, `ScheduleHoliday`:84, `ConferenceRoom`:95, `ConferenceModerator`:111, `ConferenceGroup`:125, `ConferenceGroupMember`:134

### `server/nodus/models/calls.py`
Журнал звонков (cdr), записи разговоров и журнал доступа к записям.

`Cdr`:29, `Recording`:77, `RecordingAccessLog`:102, `RecordingTarget`:122

### `server/nodus/models/events.py`
Центр событий: предупреждения для администратора и каналы уведомлений.

`Event`:29, `NotificationChannel`:61

### `server/nodus/models/forwarding.py`
Переадресация добавочных: куда перевести вызов, при каком условии и в какой период.

`CallForward`:24

### `server/nodus/models/numbering.py`
Номерной план: диапазоны, добавочные, группы, пароли SIP.

`NumberRange`:27, `Extension`:42, `Group`:67, `ExtensionGroup`:85, `ExtensionSecret`:95, `DialDirection`:107, `DialProfile`:122, `DialRule`:136

### `server/nodus/models/paging.py`
Оповещение: запуски (задания) и результат по каждому адресату.

`PageJob`:26, `AlertScenario`:69, `PageItem`:97, `DispatchFavorite`:115

### `server/nodus/models/phones.py`
Телефоны: каталог моделей с шаблонами настройки, устройства по MAC, кнопки BLF.

`PhoneModel`:26, `KeyTemplate`:52, `KeyTemplateItem`:62, `PhoneProfile`:78, `Device`:91, `DeviceKey`:130, `DirectoryEntry`:146

### `server/nodus/models/pjsip.py`
Таблицы PJSIP realtime для Asterisk (res_config_odbc).

`PsEndpoint`:18, `PsAor`:59, `PsAuth`:73, `PsEndpointIdIp`:84, `PsRegistration`:93, `PsContact`:109, `AstQueue`:132, `AstQueueMember`:151

### `server/nodus/models/queuelog.py`
Журнал очередей Asterisk (пишет сам Asterisk через realtime) и webhook событий звонков.

`QueueLog`:28, `CallWebhook`:45, `WebhookOutbox`:59, `SipBan`:75, `Transcript`:93, `ResourceSample`:112, `PhoneSeen`:125, `FirewallNet`:137

### `server/nodus/models/queues.py`
Очереди обслуживания и голосовые меню (IVR).

`CallQueue`:24, `CallQueueMember`:58, `IvrMenu`:71, `IvrOption`:97, `SoundFile`:114, `MohTrack`:126

### `server/nodus/models/reports.py`
Сохранённые отчёты: название и условия выгрузки.

`SavedReport`:14

### `server/nodus/models/routing.py`
Транки и маршруты: внешние каналы, входящие и исходящие правила.

`Trunk`:25, `InboundRoute`:52, `OutboundRoute`:91

### `server/nodus/models/system.py`
Система: узлы, настройки, история обновлений, данные установки, предупреждения узла.

`Node`:26, `Setting`:37, `BrandLogo`:47, `UpdateHistory`:57, `InstallInfo`:70, `NodeAlert`:87, `StationSecret`:99, `TlsCertificate`:108

### `server/nodus/models/voicemail.py`
Голосовая почта: ящики добавочных и оставленные сообщения.

`VoicemailBox`:13, `VoicemailMessage`:28

### `server/nodus/mount_params.py`
Проверка параметров хранилища для помощника root.

`ParamError`:22, `build`:26, `main`:52

### `server/nodus/netscan_service.py`
Поиск телефонов в локальной сети: проверка адресов подсети, отпечаток по веб-странице и MAC.

`ScanError`:42, `parse_cidr`:46, `fingerprint`:60, `http_probe`:69, `read_arp`:98, `_ping`:114, `Job`:122, `start`:137, `current`:185, `reset`:189, `describe`:194, `__init__`:123, `one`:154, `run`:162

### `server/nodus/notify_service.py`
Отправка событий по каналам: e-mail (почтовый сервер сети) и webhook.

`ChannelError`:36, `validate_config`:40, `_subject`:66, `_text`:71, `send_email`:81, `send_webhook`:101, `event_dict`:115, `send_test`:129, `dispatch`:139

### `server/nodus/numbering_service.py`
Номерной план: диапазоны, направления набора, проверка «можно ли звонить».

`in_any_range`:20, `alive_numbers_in`:35, `ranges_overlap`:50, `range_view`:65, `classify`:86, `effective_profile_ids`:103, `check_call`:115

### `server/nodus/numberplan.py`
План нумерации: приведение номера к международному виду и проверка кода.

`Result`:50, `canonical`:58, `classify`:79, `parse_registry`:122

### `server/nodus/onec_service.py`
Справочник из 1С: по OData (станция читает) или из файла CSV, загруженного в портале.

`has_password`:37, `_get_json`:41, `_is_dismissed`:74, `_text`:83, `_row`:88, `fetch`:107, `parse_csv`:165, `check`:204, `col`:184

### `server/nodus/os_apply.py`
Системные настройки ОС от root: сеть (IP, шлюз, DNS) с автооткатом, имя хоста, пояс, NTP.

`OsError`:38, `run`:42, `_p`:49, `validate_network`:56, `_active`:91, `detect_backend`:95, `_state_file`:121, `read_state`:125, `write_state`:132, `make_backup`:142, `restore_backup`:168, `strip_iface`:194, `render_ifupdown_stanza`:221, `render_networkd`:226, `_write_dns`:232, `_apply_files`:248, `_reload`:269, `_reload_after_restore`:295, `_host_in_env`:310, `current_address`:325, `address_in_use`:339, `apply_network`:350, `confirm`:388, `revert`:397, `guard`:413, `system_settings`:421, `_set_ntp`:453, `main`:475

### `server/nodus/os_service.py`
Состояние ОС для портала (чтение без root) и подготовка заданий помощнику.

`_run`:18, `_json`:26, `interfaces`:33, `gateway`:45, `dns_servers`:52, `timedate`:66, `clock_offset`:76, `ntp_servers`:89, `netchange`:109, `snapshot`:122, `write_params`:136

### `server/nodus/outbound_stats.py`
Статистика исходящих звонков по направлениям. Только учёт: запретов и лимитов не вводит.

`classify`:30, `_bound`:48, `is_off_hours`:53, `_label`:57, `stats`:63

### `server/nodus/paging_service.py`
Оповещение: кого оповещать, запуск пачками по пулу каналов и групповая рассылка (multicast).

`sound_base`:49, `_online_numbers`:53, `audience_info`:62, `targets`:89, `create_job`:110, `_ulaw`:136, `pcmu_frames`:152, `send_multicast`:165, `_bump`:196, `_finish`:212, `_cancelled`:220, `run_job`:225, `_pause`:286, `_unanswered`:295, `_run_sip`:305, `paging_loop`:348, `load`:228, `watch`:258, `one`:317, `recover`:351, `next_job`:361

### `server/nodus/paths.py`
Где лежит программа (deploy, web, migrations).

`app_root`:15

### `server/nodus/peer_channel.py`
Канал управления соседним узлом пары: SSH с отдельным ключом и закрытым списком команд.

`PeerError`:50, `_path`:54, `key_file`:58, `known_hosts`:62, `auth_file`:66, `result_file`:70, `gate_path`:74, `generate_pair`:82, `enable`:100, `disable`:106, `enabled`:110, `_write`:117, `auth_line`:125, `install`:133, `ask`:158, `poll`:196, `read_peer`:207, `local_status`:219, `local_pg_state`:235, `local_request`:242, `gate`:267, `ha_configured`:288, `pair_overview`:292, `request_peer`:306, `_node`:335, `tick`:341, `main`:357

### `server/nodus/phone_catalog.py`
Справочник моделей телефонов: линии, клавиши, модули расширения.

`find`:97, `total_keys`:102, `zone_of`:114, `zone_name`:121

### `server/nodus/phone_profiles.py`
Наследование параметров аппарата: модель → профиль → личные исключения.

`validate_overrides`:10, `effective_params`:19, `key_template`:31

### `server/nodus/provisioning.py`
Настройка телефонов: шаблоны, файлы конфигурации, справочник для аппаратов.

`_load_timezones`:43, `posix_timezone`:73, `utc_offset`:78, `_int`:88, `_bool`:94, `validate_params`:100, `public_params`:133, `ConfigError`:144, `normalize_mac`:148, `display_mac`:155, `validate_file_pattern`:159, `file_name`:170, `_env`:174, `_one_line`:184, `render`:196, `sample_context`:207, `_context`:240, `host_path`:257, `_directory_url`:272, `effective_keys`:279, `module_keys`:295, `_line`:317, `build_context`:336, `render_device`:367, `validate_networks`:374, `network_allowed`:382, `firmware_from_agent`:398, `visible_entries`:406, `directory_xml`:420, `phonebook_gs_xml`:431, `directory_csv`:443, `phone_api`:567, `reboot_device`:593, `pause`:610, `spawn`:616

### `server/nodus/provisioning_grandstream.py`
Готовые шаблоны Grandstream (формат P-value, файл cfg<MAC>.xml).

`_keys`:95, `_tail`:145

### `server/nodus/quality_service.py`
Качество связи: потери, джиттер и задержка по данным RTCP, которые Asterisk отдаёт при отбое.

`parse`:26, `store`:50, `thresholds`:61, `is_bad`:67, `who_of`:74, `_names`:81, `_avg`:87, `report`:91, `check`:134

### `server/nodus/queue_report_service.py`
Отчёты по очередям: ожидание, потери, уровень сервиса (SLA), нагрузка по часам, операторы.

`_int`:32, `_bounds`:39, `_pct`:45, `_blank`:49, `_finish`:54, `report`:66, `csv_rows`:141, `_text`:150, `_set`:167, `send_weekly`:171

### `server/nodus/reboot_service.py`
Перезагрузка телефонов пачками и по расписанию.

`is_running`:36, `begin`:40, `busy_numbers`:48, `collect`:59, `batches`:87, `estimate_seconds`:92, `run`:97, `due`:134, `tick`:151

### `server/nodus/recording_policy.py`
Политика записи: что записывать из внутренних и внешних звонков.

`parties`:28, `targets`:39, `should_record`:51

### `server/nodus/recsync.py`
Копирование записей разговоров между двумя узлами (rsync по протоколу rsyncd, порт 8730).

`real_runner`:36, `_rel`:48, `_url`:56, `push`:60, `pull_missing`:82, `sweep`:106, `write_status`:122, `read_status`:131, `push_backups`:138, `cycle`:149, `run`:37

### `server/nodus/release.py`
Архив обновления: осмотр, подпись, безопасная распаковка.

`ReleaseError`:38, `sha256_of`:42, `_members`:50, `inspect`:72, `safe_extract`:101, `key_configured`:115, `_load_public`:122, `verify`:129, `keygen`:140, `sign`:151, `main`:159

### `server/nodus/report_service.py`
Отчёты по журналу звонков: выбор полей, условия, показатели (KPI) и выгрузка в Excel/CSV.

`ReportError`:59, `validate_spec`:63, `_bound`:78, `_numbers_of_group`:85, `filtered`:95, `run`:120, `kpi`:144, `to_csv`:216, `_col`:224, `to_xlsx`:233, `cell`:236

### `server/nodus/resource_service.py`
Слежение за памятью и открытыми файлами служб станции.

`read_proc`:38, `main_pid`:57, `find_pids`:72, `take`:82, `purge`:94, `after_restart`:99, `growth_mb_day`:117, `window`:134, `check`:144, `report`:182, `count`:201

### `server/nodus/routers/__init__.py`




### `server/nodus/routers/admin.py`
Общие настройки и просмотр журнала действий.

`SettingIn`:124, `_kind`:128, `list_settings`:141, `SettingsBatch`:146, `_validate`:150, `_apply`:286, `put_setting`:357, `put_settings`:363, `list_audit`:369

### `server/nodus/routers/alerts.py`
Аварийное оповещение: сценарии, запуск, отбой, активные тревоги и журнал.

`ScenarioIn`:23, `_sound_name`:72, `_view`:77, `_job_view`:94, `_users`:106, `_get`:110, `_check_refs`:117, `_fill`:127, `_audit`:135, `scenarios`:141, `create`:147, `update`:163, `remove`:178, `launch`:189, `clear`:202, `active`:212, `log`:218, `_name`:37, `_kind`:45, `_mode`:52, `_rc`:59, `_rp`:66

### `server/nodus/routers/antifraud.py`
Антифрод: правила, лента событий, жалобы и предложения, чёрный и белый списки.

`_rule_view`:45, `list_rules`:57, `RuleIn`:61, `_check_pattern_params`:75, `update_rule`:95, `summary`:158, `restart_observation`:183, `_event_recordings`:192, `list_events`:219, `ResolveIn`:251, `resolve_event`:263, `ComplaintIn`:287, `add_complaint`:301, `_proposals`:318, `list_proposals`:354, `CallerIn`:358, `accept_proposal`:363, `dismiss_proposal`:375, `_entry_view`:388, `_add_entry`:403, `EntryIn`:446, `list_entries`:462, `create_entry`:474, `delete_entry`:485, `_parse_date`:503, `ImportIn`:513, `import_entries`:520, `export_entries`:577, `check_number`:601, `number_report`:627, `numberplan_status`:668, `numberplan_upload`:673, `numberplan_clear`:722, `numberplan_check`:736, `cdr_review_upload`:748, `_pos`:69, `_to`:256, `_c`:293, `_k`:455

### `server/nodus/routers/apitokens.py`
Токены API: выпуск, список, отзыв. Управляет ими только человек в сессии (users.manage).

`TokenIn`:27, `_view`:34, `items`:46, `create`:52, `revoke`:87

### `server/nodus/routers/apply.py`
Применение сетевых настроек (перезапуск Asterisk) кнопкой из портала.

`get_status`:18, `apply_now`:23

### `server/nodus/routers/archive.py`
Внешний архив: состояние и проверка хранилища.

`state`:22, `test`:41, `PasswordIn`:52, `set_password`:57, `mount`:72, `unmount`:89

### `server/nodus/routers/auth.py`
Вход в портал: пароль, второй фактор, выход, смена пароля.

`LoginIn`:38, `CodeIn`:43, `ChangePasswordIn`:47, `stage`:52, `login`:59, `me`:121, `logout`:142, `totp_enroll`:151, `_check_code`:168, `totp_confirm`:188, `totp_skip`:199, `totp_status`:215, `PasswordIn`:224, `totp_disable`:229, `totp_verify`:247, `change_password`:256

### `server/nodus/routers/backups.py`
Резервные копии: список, создание, скачивание, проверка, удаление.

`_path`:18, `items`:26, `create`:34, `verify`:46, `download`:56, `delete`:72

### `server/nodus/routers/branding.py`
Оформление портала: название в шапке (настройка «Название станции») и логотип.

`sniff`:28, `_logo`:43, `_view`:47, `branding`:58, `logo`:63, `upload_logo`:81, `delete_logo`:112

### `server/nodus/routers/call_webhooks.py`
Webhook событий звонков: получатели, проверка отправкой.

`HookIn`:23, `_view`:46, `_get`:53, `_fill`:60, `_save`:72, `items`:85, `create`:90, `update`:98, `remove`:105, `test`:115, `_name`:32, `_events`:40

### `server/nodus/routers/callflow.py`
Группы вызова, расписания и праздники, конференц-комнаты.

`_number`:33, `_name`:40, `_audit`:47, `_guard_delete`:52, `RingGroupIn`:61, `_rg_view`:88, `_rg_apply`:108, `list_ring_groups`:136, `create_ring_group`:141, `_rg_or_404`:155, `update_ring_group`:163, `delete_ring_group`:177, `HolidayIn`:189, `ScheduleIn`:196, `_sch_view`:220, `_sch_apply`:241, `list_schedules`:261, `create_schedule`:266, `_sch_or_404`:279, `update_schedule`:287, `delete_schedule`:300, `check_schedule`:310, `RoomIn`:323, `_room_view`:353, `_fields`:367, `_set_moderators`:371, `list_rooms`:383, `create_room`:389, `_room_or_404`:400, `update_room`:408, `delete_room`:421, `count_rooms`:430, `_s`:75, `_t`:82, `_tz`:210, `_pin`:338, `_m`:347

### `server/nodus/routers/calls.py`
Журнал звонков и записи разговоров.

`_bound`:30, `_query`:38, `_rows`:74, `list_calls`:116, `list_recordings`:134, `export_calls`:154, `_safe_file`:191, `recording_audio`:202, `delete_recording`:232, `recording_access`:252, `calls_summary`:275

### `server/nodus/routers/conference.py`
Конференции: живой список участников, управление, группы участников.

`_audit`:20, `_room`:25, `_call`:32, `live`:40, `ChannelIn`:49, `MuteIn`:53, `kick`:58, `mute`:67, `end`:74, `InviteIn`:83, `invite`:88, `CallIn`:99, `call_one`:104, `GroupIn`:117, `_view`:130, `list_groups`:135, `_save`:139, `create_group`:154, `_group`:162, `update_group`:170, `delete_group`:179, `_name`:123

### `server/nodus/routers/config.py`
Выгрузка и загрузка всей конфигурации станции одним зашифрованным файлом (право nodes.manage).

`ExportIn`:23, `export`:28, `import_`:42

### `server/nodus/routers/diag.py`
Обслуживание, часть 2: службы и запросы Asterisk на чтение (право nodes.manage).

`QueryIn`:21, `services`:27, `restart`:38, `RebootIn`:57, `reboot`:62, `queries`:78, `query`:83

### `server/nodus/routers/directory.py`
Справочник сотрудников: то, что видят телефоны в корпоративной книге.

`EntryIn`:27, `_views`:74, `_extension_id`:97, `_apply`:108, `_get`:129, `list_entries`:137, `create_entry`:157, `update_entry`:176, `delete_entry`:193, `export_csv`:212, `ImportIn`:237, `import_csv`:242, `_n`:40, `_blank`:48, `_email`:54, `_status`:61, `_mobile`:68

### `server/nodus/routers/disk.py`
Диск: состояние разделов узла и ручная автоочистка записей.

`CleanIn`:19, `state`:24, `run_autoclean`:38

### `server/nodus/routers/dispatch.py`
Панель диспетчера: табло, вызовы выбранного номера, справочник, перевод и перехват.

`state`:21, `directory`:26, `TransferIn`:30, `transfer`:36, `PickupIn`:48, `pickup`:54, `favorites`:71, `add_favorite`:82, `remove_favorite`:100

### `server/nodus/routers/events.py`
Центр событий: журнал предупреждений и каналы уведомлений.

`_view`:25, `items`:37, `summary`:61, `overview`:73, `_event_or_404`:82, `ack`:90, `close`:100, `ChannelIn`:113, `_channel_view`:124, `_channel_or_404`:133, `_apply`:140, `channels`:156, `create_channel`:162, `update_channel`:178, `delete_channel`:193, `test_channel`:202

### `server/nodus/routers/extensions.py`
Добавочные номера, группы и пароли SIP.

`new_sip_password`:43, `ExtensionIn`:47, `_group_map`:96, `_view`:103, `_ctx_maps`:128, `_one`:134, `_get`:139, `_validate_refs`:146, `_set_groups`:155, `_store_secret`:161, `create_row`:170, `list_extensions`:214, `create_extension`:233, `update_extension`:240, `delete_extension`:265, `show_secret`:286, `regenerate_secret`:305, `export_csv`:326, `ImportIn`:353, `import_csv`:358, `GroupIn`:404, `_gview`:419, `_gcheck`:434, `list_groups`:451, `create_group`:459, `_group_or_404`:484, `update_group`:492, `delete_group`:511, `_num`:60, `_name`:68, `_mode`:76, `_status`:83, `_maxreg`:90, `_n`:412

### `server/nodus/routers/firewall.py`
Сетевая защита: сети, правила служб, подсказки сетей, применение с автооткатом.

`NetIn`:22, `ServicesIn`:27, `_guard`:31, `_submit`:38, `_nets`:45, `state`:50, `change`:75, `suggestions`:83, `add_net`:88, `remove_net`:98, `set_services`:107, `auto`:117, `preview`:126, `apply_rules`:132, `confirm`:150, `revert`:164, `disable`:175

### `server/nodus/routers/firmware.py`
Прошивки телефонов: сводка по моделям, раздача вкл/выкл, лишние файлы.

`_folder`:29, `sha256`:33, `_file_info`:46, `overview`:64, `EnabledIn`:106, `set_enabled`:111, `delete_orphan`:126

### `server/nodus/routers/forwarding.py`
Переадресация добавочных: таблица «у кого что стоит», правка пачкой, аудит.

`ForwardBody`:26, `ForwardCreate`:57, `_view`:61, `_check`:77, `_exts`:101, `list_forwards`:106, `create_forwards`:127, `_fill`:155, `_details`:162, `_get`:169, `update_forward`:177, `delete_forward`:192, `_cond`:38, `_dest`:45, `_num`:52

### `server/nodus/routers/ha_setup.py`
Пара узлов из портала: создание, подключение второго, переключение, возврат в резерв.

`conf_path`:36, `load_conf`:40, `CreateIn`:47, `PackageIn`:58, `JoinIn`:62, `RejoinIn`:70, `_write_params`:74, `_run`:81, `_sip_bind_warning`:91, `setup_info`:106, `_pair_live`:141, `create`:148, `package`:162, `upload_package`:187, `join`:198, `_need_conf`:229, `start`:237, `switchover`:243, `follow`:254, `follow_peer`:263, `rejoin`:277

### `server/nodus/routers/ldap.py`
Справочник из каталога LDAP / Active Directory: пароль, проверка, предпросмотр, обновление.

`PasswordIn`:21, `_guard`:25, `status`:33, `set_password`:39, `test`:48, `preview`:53, `do_import`:59

### `server/nodus/routers/maintenance.py`
Обслуживание: системные журналы и трассировка SIP (право nodes.manage).

`_guard`:27, `_audit`:34, `log`:40, `trace`:52, `StartIn`:65, `start`:71, `stop`:79, `download`:87, `cores`:100, `CoresIn`:105, `cores_switch`:110, `cores_trace`:121, `support_report_file`:129, `syslog_status`:143, `syslog_test`:149, `_av`:163, `asterisk_versions`:171, `BuildIn`:176, `GpgIn`:180, `asterisk_gpg_set`:186, `asterisk_gpg_clear`:195, `asterisk_signature`:203, `asterisk_build`:211, `asterisk_upload`:222, `asterisk_drop`:254, `SwitchIn`:261, `asterisk_switch`:268, `asterisk_switch_wait_cancel`:281, `asterisk_confirm`:289, `asterisk_revert`:297, `asterisk_pair`:308, `asterisk_pair_channel`:313, `PeerIn`:329, `asterisk_peer`:335

### `server/nodus/routers/media.py`
Музыка на удержании и системные сообщения.

`MohIn`:28, `MessagesIn`:33, `_names`:39, `_check_sounds`:44, `get_moh`:50, `set_moh`:62, `get_messages`:102, `set_messages`:107, `PackMessagesIn`:120, `pack_sounds`:127, `set_pack_messages`:140, `pack_audio`:156, `SoundTestIn`:167, `sound_test`:174, `_originate`:204, `LanguageIn`:224, `pack_status`:229, `pack_upload`:234, `pack_delete`:261, `set_language`:271

### `server/nodus/routers/metrics.py`
Выгрузка состояния для Prometheus и Zabbix.

`prometheus`:22, `zabbix`:28, `quality`:33

### `server/nodus/routers/monitor.py`
Мониторинг: кто из добавочных в сети, кто разговаривает, сколько звонков идёт сейчас.

`local_day_start`:28, `week_stats`:34, `today_stats`:67, `snapshot`:122, `monitor`:212, `SpyIn`:216, `spy`:223

### `server/nodus/routers/netscan.py`
Поиск телефонов в сети: запуск, ход и результат; добавление найденных идёт через /api/devices.

`_suggest`:22, `_match_model`:31, `ScanIn`:44, `suggest`:49, `start_scan`:54, `scan_result`:67

### `server/nodus/routers/nodes.py`
Узлы: состояние двух серверов (active/standby), репликация, предупреждения.

`nodes`:20

### `server/nodus/routers/numbering.py`
Номерной план: диапазоны, направления набора, профили прав, исключения, проверка набора.

`_digits`:31, `RangeIn`:41, `_range_or_404`:58, `_check_range`:65, `_orphans`:74, `list_ranges`:84, `create_range`:90, `update_range`:115, `delete_range`:142, `DirectionIn`:164, `_dir_view`:184, `list_directions`:195, `create_direction`:203, `update_direction`:231, `delete_direction`:264, `ProfileIn`:287, `MatrixIn`:308, `_profile_view`:312, `_profile_or_404`:334, `list_profiles`:342, `create_profile`:350, `update_profile`:377, `set_matrix`:400, `delete_profile`:433, `ExceptionIn`:455, `_exc_view`:466, `list_exceptions`:471, `create_exception`:479, `delete_exception`:505, `dial_check`:527, `_s`:49, `_e`:54, `_n`:171, `_p`:179, `_n`:294, `_m`:302, `_p`:462

### `server/nodus/routers/onec.py`
Справочник из 1С: пароль, проверка, предпросмотр, обновление, загрузка файла CSV.

`PasswordIn`:22, `FileIn`:26, `_guard`:31, `_remember`:38, `status`:47, `set_password`:53, `test`:62, `preview`:67, `do_import`:72, `from_file`:80

### `server/nodus/routers/os_settings.py`
Настройки ОС из портала: сеть (с автооткатом), имя хоста, часовой пояс, серверы времени.

`NetworkIn`:25, `SystemIn`:34, `_submit`:40, `state`:48, `change`:57, `network`:63, `system`:105, `confirm`:139, `revert`:158

### `server/nodus/routers/paging.py`
Оповещение: адресаты, запуск, история и отмена.

`PageIn`:20, `_view`:33, `audience`:49, `start`:54, `jobs`:81, `job`:87, `cancel`:95, `_m`:27

### `server/nodus/routers/phone_workspace.py`
Подключение, карточка, профили, пакетное назначение и замена телефонов.

`profile_view`:35, `ProfileIn`:50, `profiles`:70, `save_profile`:77, `create_profile`:105, `update_profile`:110, `delete_profile`:115, `options`:137, `ConnectIn`:166, `connect`:172, `device_body`:214, `overview`:233, `BatchRow`:324, `AssignCsvIn`:337, `parse_assignment`:343, `BatchIn`:404, `batch_token`:410, `assign`:440, `ReplaceIn`:524, `replace`:538, `name_ok`:58, `params_ok`:65, `mac_ok`:333, `mac_ok`:533

### `server/nodus/routers/phones.py`
Модели телефонов, устройства по MAC и выдача настроек самим аппаратам.

`ModelIn`:51, `_model_view`:91, `_model_data`:113, `timezones`:123, `_check_template`:129, `phone_catalog`:137, `list_models`:143, `model_examples`:149, `preview_model`:154, `create_model`:169, `_model_or_404`:191, `update_model`:199, `delete_model`:224, `KeyIn`:245, `DeviceIn`:278, `device_views`:308, `check_device`:354, `set_device_keys`:399, `device_or_404`:409, `list_devices`:417, `save_device`:443, `create_device`:481, `update_device`:488, `KeysIn`:494, `KeysCsvIn`:506, `put_device_keys`:515, `export_device_keys`:541, `parse_device_keys`:572, `delete_device`:638, `device_config`:658, `_gate`:686, `prov_directory_xml`:696, `prov_phonebook_xml`:702, `prov_firmware`:708, `prov_directory_csv`:723, `prov_file`:729, `KeyTemplateIn`:760, `_template_view`:774, `_set_items`:797, `list_key_templates`:813, `create_key_template`:821, `_template_or_404`:838, `update_key_template`:846, `delete_key_template`:864, `upload_firmware`:879, `delete_firmware`:917, `RebootIn`:940, `reboot_devices`:947, `RebootScheduleIn`:978, `_schedule_view`:1014, `reboot_schedule`:1026, `set_reboot_schedule`:1031, `CommandIn`:1057, `_ami_check_sync`:1079, `device_command`:1104, `ImportIn`:1180, `parse_device_csv`:1214, `import_devices`:1233, `_name`:64, `_pattern`:72, `_ct`:77, `_keys`:85, `_m`:253, `_n`:260, `_l`:268, `_params`:292, `_modules`:297, `_mac`:304, `_modules`:500, `_name`:767, `_days`:987, `_time`:994, `_batch`:1001, `_pause`:1008, `_c`:1065, `_n`:1072, `run`:1085, `_t`:1187

### `server/nodus/routers/queue_reports.py`
Отчёты по очередям и уровню сервиса.

`get_report`:22

### `server/nodus/routers/queues.py`
Очереди обслуживания, голосовые меню (IVR) и голосовые файлы.

`_ranged`:43, `QueueMemberIn`:55, `QueueIn`:62, `_queue_view`:93, `_queue_apply`:112, `list_queues`:142, `create_queue`:149, `_queue_or_404`:163, `update_queue`:171, `delete_queue`:185, `_sounds_dir`:197, `sound_file_path`:201, `_sound_view`:205, `check_wav`:210, `convert_to_wav`:229, `list_sounds`:275, `upload_sound`:285, `_name_or_422`:312, `_sound_or_404`:319, `sound_audio`:327, `delete_sound`:336, `IvrOptionIn`:358, `IvrIn`:378, `_ivr_view`:395, `_ivr_apply`:414, `list_ivr`:442, `create_ivr`:447, `_ivr_or_404`:461, `update_ivr`:469, `delete_ivr`:483, `check`:44, `_s`:87, `_d`:365, `_t`:372

### `server/nodus/routers/rec_policy.py`
Политика записи: режимы и список добавочных и линий.

`PolicyIn`:24, `_state`:31, `get_policy`:51, `set_policy`:56

### `server/nodus/routers/reports.py`
Отчёты: поля, показатели, предпросмотр, выгрузка и сохранённые отчёты.

`Spec`:25, `_checked`:39, `fields`:47, `run`:55, `kpi`:60, `ExportIn`:64, `export`:77, `SavedIn`:99, `_saved_view`:112, `saved`:117, `_spec_json`:121, `save`:127, `update`:143, `delete`:158, `outbound`:168, `data`:35, `_f`:70, `_n`:105

### `server/nodus/routers/resources.py`
Память и открытые файлы служб станции: текущие значения и график за сутки.

`resources`:17

### `server/nodus/routers/routing.py`
Транки, входящие и исходящие маршруты, проверка маршрута.

`TrunkIn`:47, `_trunk_view`:109, `_trunk_or_404`:129, `_apply_trunk`:136, `list_trunks`:149, `create_trunk`:155, `update_trunk`:178, `_trunk_usage`:200, `delete_trunk`:213, `check_trunk`:234, `InboundIn`:255, `_inbound_view`:283, `_check_inbound`:321, `list_inbound`:348, `create_inbound`:354, `OrderIn`:373, `order_inbound`:378, `_inbound_or_404`:390, `update_inbound`:398, `delete_inbound`:418, `OutboundIn`:437, `_outbound_view`:470, `_tname`:487, `ns_direction`:492, `_check_outbound`:499, `list_outbound`:513, `create_outbound`:519, `_outbound_or_404`:541, `update_outbound`:549, `delete_outbound`:574, `check_outbound`:594, `check_inbound`:603, `_name`:62, `_host`:70, `_port`:81, `_tr`:88, `_codecs`:95, `_ch`:103, `_p`:267, `_d`:275, `_p`:448, `_a`:456, `_s`:464

### `server/nodus/routers/search.py`
Общий поиск без секретов; разделы выдачи ограничены правами текущего пользователя.

`search`:17

### `server/nodus/routers/sipguard.py`
Защита SIP от подбора пароля: список блокировок, ручная блокировка и снятие.

`_view`:20, `bans`:28, `BanIn`:32, `add`:38, `remove`:58

### `server/nodus/routers/softphone.py`
Софтфон диспетчера в браузере (WebRTC).

`asterisk_ws_url`:32, `extensions`:37, `config`:49, `_allowed`:73, `proxy`:80, `down`:101, `upward`:110

### `server/nodus/routers/system.py`
Обновление, откат и восстановление из портала (право nodes.manage).

`release_pub`:37, `current_migration`:41, `current_build`:49, `_meta_path`:56, `_meta`:60, `_staged`:68, `_clear`:79, `_guard`:86, `_ready`:93, `_receive`:106, `_limit`:128, `info`:133, `_kept`:157, `kept_file`:176, `log`:193, `upload_update`:201, `upload_signature`:234, `drop_update`:243, `StartIn`:248, `start_update`:253, `RollbackIn`:274, `refresh_versions`:279, `rollback`:285, `StageIn`:301, `_stage_meta`:305, `stage_restore`:326, `upload_restore`:339, `drop_restore`:348, `RestoreIn`:353, `start_restore`:360

### `server/nodus/routers/tls.py`
Сертификаты станции: самоподписанный, запрос в УЦ, загрузка своего; включение HTTPS портала.

`NameIn`:23, `SelfSignedIn`:28, `CsrIn`:32, `SignedIn`:36, `UploadIn`:41, `_wrap`:45, `_audit`:52, `state`:57, `_cookie_secure`:68, `selfsigned`:74, `csr`:82, `signed`:90, `upload`:98, `delete`:106, `_apply`:113, `enable`:124, `disable`:134

### `server/nodus/routers/transcripts.py`
Расшифровки записей разговоров: состояние, модель, поиск по тексту.

`status`:21, `items`:26, `upload_model`:37, `_audit`:51, `enable`:57, `disable`:65, `reload`:73, `worker_log`:82, `transcribe_now`:92, `retry`:106

### `server/nodus/routers/users.py`
Управление пользователями, ролями и правами (право users.manage).

`UserCreate`:27, `UserPatch`:41, `PasswordIn`:47, `PermissionsIn`:51, `_view`:55, `_get`:71, `_other_active_admins`:78, `list_users`:88, `create_user`:94, `patch_user`:124, `delete_user`:156, `reset_password`:178, `unlock`:196, `reset_totp`:206, `list_permissions`:218, `list_roles`:224, `set_role_permissions`:239, `_login`:35

### `server/nodus/routers/voicemail.py`
Голосовая почта: ящики добавочных, сообщения, прослушивание и удаление.

`_ext`:25, `boxes`:33, `BoxIn`:59, `set_box`:77, `_view`:94, `messages`:104, `_msg`:120, `audio`:128, `unread`:140, `remove`:148, `_email`:67

### `server/nodus/routers/wallboard.py`
Табло для большого экрана: сводка, добавочные по состоянию, ожидающие вызовы, тревоги.

`wallboard`:19

### `server/nodus/routers/wizard.py`
Мастер первоначальной настройки. До создания администратора доступ — по ключу установки.

`_err`:21, `setup_ctx`:25, `status`:42, `check`:48, `state`:53, `SettingsIn`:61, `put_settings`:66, `add_range`:75, `drop_range`:80, `BatchIn`:84, `preview`:91, `create_batch`:106, `FinishIn`:135, `finish`:142

### `server/nodus/routers/ws.py`
Живая лента для дашборда: состояние добавочных и звонков, число открытых событий.

`origin_ok`:34, `_stable`:40, `_frame`:46, `_access`:64, `live`:71

### `server/nodus/routing_service.py`
Выбор маршрута: входящие по маске, исходящие по самому длинному префиксу.

`mask_matches`:17, `match_inbound`:24, `match_outbound`:38, `number_for_trunk`:46, `_trunk_name`:50, `resolve_outbound`:55

### `server/nodus/secrets_store.py`
Секреты станции в базе (таблица station_secrets), зашифрованные ключом NODUS_SECRET_KEY.

`get`:12, `has`:22, `put`:26, `drop`:36

### `server/nodus/security.py`
Пароли (argon2id), токены сессий, шифрование секретов, одноразовые коды TOTP.

`hash_password`:22, `verify_password`:26, `new_token`:33, `token_hash`:37, `_fernet`:41, `encrypt`:52, `decrypt`:56, `new_totp_secret`:60, `totp_uri`:64, `match_totp_step`:68, `public`:89

### `server/nodus/settings_store.py`
Чтение общих настроек из БД. Значений по умолчанию в коде нет: их задают миграции.

`SettingMissing`:11, `get_setting`:15, `merge_json`:22

### `server/nodus/sipguard_service.py`
Защита SIP от подбора паролей.

`acl_path`:35, `parse_remote`:39, `_nets`:49, `_in`:59, `trust`:63, `protected`:75, `Counter`:79, `active_bans`:112, `ban`:119, `unban`:140, `expire`:150, `acl_text`:159, `write_acl`:168, `local_failures`:185, `on_failure`:206, `apply_acl`:246, `watch`:266, `__init__`:84, `add`:87, `prune`:100, `forget`:108, `work`:253, `push`:275, `work`:298, `purge`:312

### `server/nodus/sound_pack.py`
Языковой пакет звуков Asterisk (голосовые подсказки на русском).

`PackError`:33, `lang_root`:37, `pack_dir`:41, `language`:45, `linked`:49, `has_files`:57, `status`:63, `_safe`:77, `install`:85, `remove`:130, `names`:146, `suggestions`:158, `resolve`:163, `wav_names`:177, `moh_suggestions`:182

### `server/nodus/spy_service.py`
Прослушивание, подсказка и вмешательство в разговор (ChanSpy через AMI).

`ami_factory`:26, `SpyError`:30, `_extension`:36, `check`:46, `_start`:76, `start`:89, `__init__`:31

### `server/nodus/stale_calls.py`
Закрытие «зависших» записей журнала: звонок значится идущим, а канала в Asterisk уже нет.

`close_stale`:22, `live_channels`:49

### `server/nodus/station.py`
Паспорт станции: чья это копия и куда её можно накатить.

`ha_status`:24, `describe`:28, `compare`:46, `save`:89, `load`:96

### `server/nodus/stationtime.py`
Часовой пояс станции: единственное место, где он читается из настроек.

`station_tz`:12

### `server/nodus/support_report.py`
Отчёт для поддержки: один zip с состоянием станции и журналами.

`scrub`:38, `_settings`:44, `_disk`:51, `_uptime`:62, `summary`:70, `_services`:98, `_events`:106, `_audit`:116, `_contacts`:125, `_log`:132, `build`:140

### `server/nodus/syslog_service.py`
Пересылка журнала действий и событий на внешний syslog-сервер (SIEM, Zabbix, rsyslog).

`SyslogError`:32, `NotConfigured`:36, `_clean`:40, `_line`:44, `audit_line`:49, `event_line`:59, `deliver`:65, `_target`:89, `_hostname`:97, `send_test`:101, `_top_ids`:122, `forward`:131, `status`:164

### `server/nodus/throttle.py`
Ограничение частоты неудачных входов с одного адреса (против перебора по разным логинам).

`_fresh`:15, `blocked`:22, `fail`:28, `reset`:40

### `server/nodus/tls_service.py`
Сертификат станции: самоподписанный, запрос в удостоверяющий центр (CSR) или загрузка своего.

`TlsError`:33, `tls_dir`:37, `row`:41, `parse_sans`:50, `_name`:67, `_new_key`:78, `_key_pem`:82, `_fingerprint`:90, `_same_key`:95, `_load_key`:100, `_load_cert`:109, `_chain`:116, `_store`:127, `_san_list`:148, `selfsigned`:157, `csr`:177, `install_signed`:190, `upload_pair`:201, `remove`:212, `info`:221, `set_enabled`:236, `materialize`:246, `_write`:271, `check_expiry`:280

### `server/nodus/transcribe_service.py`
Расшифровка записей разговоров в текст.

`TranscribeError`:37, `model_path`:43, `_age`:47, `agi_beat`:56, `agi_seconds`:61, `_put_state`:66, `has_vosk`:71, `model_ready`:79, `status`:84, `install_model`:106, `load_model`:141, `_get_model`:149, `recognize`:157, `pending`:175, `_safe_path`:188, `_process`:194, `_count_failure`:223, `not_ready_reason`:240, `run_once`:253, `do_reload`:278, `tick`:301, `request_reload`:320, `set_enabled`:326, `enqueue`:332, `search`:345, `retry`:364, `purge_model_dir`:372, `__init__`:38

### `server/nodus/trunk_probe.py`
Проверка связи с транком: SIP OPTIONS по UDP или TCP-соединение.

`_options`:11, `probe`:22

### `server/nodus/upload.py`
Приём загружаемых файлов: чтение потоком с остановкой на пределе, без раздувания памяти.

`read_limited`:8

### `server/nodus/voicemail_service.py`
Голосовая почта: ящик включается у добавочного; если он не ответил, звонящий оставляет сообщение.

`vm_dir`:42, `box_of`:46, `_greeting`:51, `attach`:58, `vm_vars`:80, `_wav_seconds`:88, `_inside`:96, `register`:101, `forget_file`:126, `smtp_channel`:133, `_send_smtp`:142, `build_mail`:158, `send_pending`:178, `purge`:213

### `server/nodus/webhook_service.py`
Webhook событий звонков: начало, ответ, конец. Внешняя система получает POST с JSON.

`HookError`:36, `validate_url`:40, `payload`:48, `enqueue`:65, `_post`:79, `_headers`:88, `send_one`:96, `deliver`:101, `purge`:133

### `server/nodus/wizard_service.py`
Мастер первоначальной настройки: ключ установки, определение значений, пачка добавочных.

`SetupError`:56, `_row`:63, `is_open`:67, `new_code`:73, `_norm`:86, `check_code`:90, `reset_limits`:113, `interfaces`:120, `system_timezone`:145, `free_space`:161, `asterisk_version`:176, `detect`:190, `current`:202, `ranges`:206, `_busy_numbers`:216, `plan_numbers`:223, `name_for`:254, `finish`:261, `__init__`:57

### `server/tests/__init__.py`




### `server/tests/conftest.py`
Общие фикстуры. Для тестов БД нужен PostgreSQL (см. NODUS_TEST_ADMIN_URL).

`alembic_config`:18, `fresh_db_url`:26, `migrated_engine`:45, `FakeClock`:57, `fake_clock`:75, `client`:84, `_reset_login_throttle`:112, `_hints_file`:121, `__init__`:60, `advance`:65, `__call__`:70, `override`:98

### `server/tests/helpers.py`


`make_user`:11, `code_at`:29, `login`:33, `login_admin`:37

### `server/tests/sipua.py`
Минимальный SIP-клиент поверх UDP для проверки АТС на живом Asterisk (без звука).

`md5`:13, `Msg`:17, `Ua`:56, `Call`:231, `__init__`:18, `is_response`:29, `status`:33, `method`:37, `get`:40, `cseq_method`:45, `__init__`:57, `close`:68, `send`:72, `recv`:75, `recv_until`:88, `_via`:99, `_auth`:102, `_request`:115, `register`:130, `call`:151, `_ack`:188, `wait_invite`:194, `reply`:197, `answer`:216, `wait_bye`:221, `hangup_remote_invite`:227, `__init__`:232, `bye`:242

### `server/tests/test_admin.py`


`admin`:7, `test_settings_list_and_change`:14, `test_new_policy_is_applied`:25, `test_settings_validation`:44, `test_settings_and_audit_need_permissions`:48, `test_audit_unavailable_after_logout`:56, `test_audit_listing`:66

### `server/tests/test_agi_server.py`


`admin`:10, `test_plan_vars_for_dial_and_reject`:16, `test_fastagi_over_socket`:35, `test_selftest_route_answers_ok_and_touches_no_calls`:65, `scenario`:40

### `server/tests/test_alerts.py`


`mk_scn`:10, `test_scenario_crud_and_validation`:18, `test_launch_priority_clear_and_log`:39, `test_launch_without_listeners_and_sound`:66, `test_permissions`:74, `test_run_job_repeats_unanswered`:91, `test_wallboard`:118, `fast`:99, `go`:104

### `server/tests/test_antifraud.py`


`admin`:11, `mk_ext`:17, `add`:25, `set_setting`:29, `test_normalize_and_patterns`:33, `test_lists_crud_scope_and_check`:51, `test_group_scope_and_expiry`:73, `test_csv_import_dry_run_and_apply`:97, `test_incoming_flow_modes_and_whitelist`:124, `test_range_scan_and_repeats_and_spoof`:149, `test_pattern_rule_on_hangup`:185, `test_rule_validation`:212, `test_complaints_to_proposal`:229, `test_dismiss_proposal`:267, `test_resolve_event_and_observation`:278, `test_number_report_and_audit`:304, `test_permissions`:316, `test_event_links_to_recording_of_the_same_call`:327, `_outbound_calls`:350, `test_outbound_burst_blocks_after_limit`:360, `test_outbound_burst_scope_and_rejected_not_counted`:396, `test_outbound_burst_rule_validation`:411

### `server/tests/test_apitokens.py`


`admin`:12, `mk`:18, `bare`:25, `auth`:34, `test_token_shown_once_hash_stored`:38, `test_token_gives_only_its_permissions`:48, `test_cannot_grant_admin_or_foreign_permissions`:63, `test_revoke_expiry_and_networks`:75, `test_token_dies_with_owner_or_lost_permission`:96, `test_last_used_and_audit`:113, `test_duplicate_name_and_permission_guard`:126, `test_non_admin_cannot_manage_tokens`:132, `fast`:144, `test_ws_needs_login_and_same_origin`:149, `test_ws_sends_snapshot_then_only_changes`:164, `test_ws_with_token_and_permission`:181, `test_ws_closes_when_session_is_revoked`:195, `test_ws_connection_limit`:206

### `server/tests/test_apply.py`


`env`:13, `test_status_pending_without_state`:26, `test_request_creates_file_and_audit`:39, `test_ok_state_clears_pending_until_settings_change`:49, `test_non_network_setting_does_not_make_pending`:60, `test_failed_state_shows_message`:67, `test_no_helper_gives_503`:73, `test_needs_permission`:79, `test_progress_follows_steps_in_helper_log`:88

### `server/tests/test_archive.py`


`admin`:17, `setting`:23, `env`:29, `add_recordings`:41, `enable`:55, `statuses`:60, `test_off_by_default`:65, `test_path_copies_keeps_layout_and_is_idempotent`:73, `test_unmounted_target_is_an_error_not_a_local_copy`:87, `test_skips_missing_files_and_foreign_paths`:98, `test_backups_copied_once`:114, `test_rsync_mode_uses_runner`:130, `test_settings_validation`:157, `test_api_state_and_test`:170, `test_api_needs_permission`:191, `test_event_model_untouched`:201, `run`:140

### `server/tests/test_archive_mount.py`


`env`:13, `put_settings`:27, `test_mount_params_smb_and_nfs`:32, `test_mount_params_reject`:56, `test_settings_validation_for_smb`:61, `test_password_is_encrypted_and_never_returned`:69, `test_mount_request_carries_password_privately`:84, `test_mount_needs_complete_settings`:103, `test_cycle_requests_mount_when_missing_then_works_when_mounted`:108, `test_state_reports_mount`:120

### `server/tests/test_ast_switch.py`


`script`:24, `asterisk_stub`:31, `box`:53, `test_version_conf_replaces_and_adds_paths`:95, `test_switch_confirm_and_revert_cycle`:115, `test_auto_revert_without_confirmation`:154, `test_failed_smoke_check_restores_previous_at_once`:169, `test_selftest_call_passes_when_agi_and_database_answer`:179, `test_selftest_call_failure_rolls_back`:185, `test_selftest_call_skipped_when_dialplan_has_no_selftest`:193, `test_switch_refusals`:199, `test_wait_is_clamped`:215, `db`:226, `req`:231, `test_request_switch_blocks_on_calls_unless_forced`:235, `test_request_switch_validations`:244, `test_request_decision_and_drop_previous`:260, `test_events_for_auto_rollback_and_failure`:276, `pair`:311, `test_prepare_writes_files_without_restart_on_standby`:330, `test_prepare_refuses_primary_single_and_repeat`:342, `test_confirm_prepared_needs_running_asterisk_then_confirms`:359, `test_revert_prepared_on_standby_does_not_restart`:374, `test_not_running_module_is_a_problem`:385, `test_fewer_endpoints_after_start_means_rollback`:403, `test_all_endpoints_loaded_passes_and_is_recorded`:411, `test_boot_reverts_expired_pending_and_restores_timer`:419, `test_switch_waits_for_calls_then_starts`:431, `test_wait_expires_cancels_and_reports_failure`:445, `test_when_idle_without_calls_starts_at_once`:460, `test_promoted_arms_rollback_timer_for_prepared_version`:467, `test_promoted_without_prepared_version_does_nothing`:482, `B`:54, `build`:85, `check`:280, `role`:317, `stopped`:320

### `server/tests/test_asterisk_sync.py`


`admin`:12, `rows`:18, `mk_ext`:23, `test_extension_becomes_endpoint_with_md5_only`:31, `test_changes_follow_extension_lifecycle`:41, `test_settings_change_rebuilds`:62, `test_trunk_endpoint_identify_and_registration`:72, `test_failed_request_does_not_sync`:93

### `server/tests/test_asterisk_versions.py`


`dirs`:21, `fake_version`:31, `test_check_version_rules`:39, `test_catalog_shipped_with_blocklist`:50, `test_installed_listing_current_and_report`:55, `test_drop_refuses_current_and_unknown`:75, `admin`:88, `test_api_build_download_and_busy`:94, `test_api_upload_checks_sha`:114, `test_api_requires_permission`:134, `put`:141, `source_tar`:147, `bench`:192, `stage_upload`:234, `test_build_upload_success_end_to_end`:240, `test_build_rejects_wrong_sha_blocked_and_bad_archive`:255, `test_build_download_uses_release_sha_file`:274, `signer`:294, `sign`:334, `verify`:341, `test_gpg_verify_accepts_only_right_key_and_unchanged_archive`:348, `test_api_gpg_key_roundtrip_and_validation`:368, `test_build_requires_valid_signature_when_key_is_set`:406, `test_conftrial_helpers`:439, `B`:193, `run`:219, `gpg`:301, `S`:305, `make`:308, `stage_key`:412, `add`:152

### `server/tests/test_auth.py`


`audit_actions`:6, `test_operator_login_and_me`:11, `test_unknown_login_and_bad_password_look_the_same`:21, `test_login_case_insensitive`:30, `test_lockout_and_unlock_by_time`:35, `test_admin_requires_enrollment_then_second_factor`:47, `test_totp_code_cannot_be_replayed`:75, `test_wrong_codes_lock_account`:89, `test_logout_and_session_expiry`:99, `test_inactive_user_cannot_login`:110, `test_must_change_password_blocks_until_changed`:115, `test_password_expires_by_age`:141, `test_change_password_revokes_other_sessions`:148

### `server/tests/test_backups.py`


`env`:19, `setting`:33, `test_create_contains_dump_keys_manifest`:39, `test_verify_detects_tampering_and_garbage`:53, `test_names_are_validated`:83, `test_prune_keeps_newest_auto_and_all_manual`:93, `test_prune_never_deletes_the_last_auto_even_if_old`:109, `test_due_logic`:119, `test_recsync_pushes_backups_to_peer`:143, `admin`:167, `test_api_lifecycle_and_audit`:174, `test_api_needs_login_and_settings_are_validated`:194, `test_settings_validation`:199, `test_rsyncd_conf_has_backups_module`:207, `test_due_follows_weekly_and_days_schedule`:214, `test_schedule_settings_are_validated`:239, `run`:147

### `server/tests/test_branding.py`


`test_public_read_and_default`:14, `test_upload_serve_replace_delete_and_audit`:22, `test_rejects_svg_html_empty_and_big`:45, `test_name_follows_station_name_setting`:57, `test_only_settings_editors_can_change`:63

### `server/tests/test_callflow.py`


`admin`:7, `mk_ext`:13, `mk_rg`:21, `test_ring_group_members_order_and_rules`:27, `test_extension_cannot_take_group_number`:62, `test_schedule_state_hours_holidays_and_tz`:69, `test_schedule_validation`:102, `test_station_timezone_used_by_default`:132, `test_rooms`:143, `test_inbound_routes_to_new_destinations_and_delete_guards`:167, `test_permissions`:218, `at`:83

### `server/tests/test_callplan.py`


`admin`:9, `mk_ext`:15, `internal`:23, `incoming`:28, `targets`:35, `test_internal_extension_and_rejects`:39, `test_ring_group_strategies_fallback_and_memory`:54, `test_conference_and_pin`:82, `test_outbound_via_trunk_with_backup_and_rewrite`:95, `test_incoming_routes_schedule_antifraud`:124

### `server/tests/test_calls.py`


`admin`:17, `mk_ext`:25, `route`:31, `make_call`:36, `test_call_lifecycle_and_recording`:41, `test_missed_busy_rejected_and_inbound`:81, `test_date_filter_uses_station_timezone`:106, `test_recording_path_must_stay_in_recordings_dir_and_expiry`:122, `test_settings_validation_and_auth`:155, `test_delete_recording_removes_file_and_is_audited`:165

### `server/tests/test_cli.py`


`test_create_admin_via_cli`:8, `test_cli_rejects_weak_password`:19, `test_cli_unlock`:28, `test_allow_http_switches_cookie_secure`:40

### `server/tests/test_conference.py`


`FakeAmi`:12, `member`:49, `admin`:55, `ami`:63, `mk_ext`:69, `mk_room`:75, `route`:82, `test_room_moderators_pin_and_record_roundtrip`:88, `test_moderator_enters_without_pin_with_admin_profile`:105, `test_conference_recorded_once_by_first_joiner`:117, `test_live_list_kick_mute_end`:129, `test_end_survives_members_that_left_by_themselves`:153, `test_live_unavailable_when_asterisk_down`:164, `test_groups_crud_and_invite`:172, `test_invite_into_empty_room_records_via_first_invitee`:199, `test_group_update_delete_and_empty_group_invite`:210, `test_conference_endpoints_need_permission`:230, `test_joined_conference_participant_counts_as_answered`:237, `test_absent_invitees_and_call_again`:250, `test_unanswered_invitee_is_reported_quickly`:267, `__init__`:15, `connect`:22, `close`:26, `action_list`:29, `action`:38, `originate_queued`:44

### `server/tests/test_config_export.py`


`export`:16, `do_import`:22, `test_file_is_encrypted_and_has_secrets_plain_inside`:28, `test_bad_passphrase_and_garbage`:42, `test_roundtrip_replaces_configuration`:49, `test_requires_permission`:74, `test_roundtrip_with_groups_trunk_queue`:82

### `server/tests/test_cores.py`


`env`:15, `make_core`:38, `test_enable_sets_pattern_limit_and_keeps_old_pattern`:48, `test_process_makes_trace_without_gdb_and_prunes`:66, `test_process_runs_gdb_when_present`:82, `test_service_lists_and_hides_secrets`:104, `api`:121, `test_api_switch_and_trace`:134, `test_api_requires_permission_and_helper`:154, `test_untrusted_incoming_is_never_followed`:169, `test_foreign_core_names_are_dropped`:190, `fake_run`:26, `fake_run`:86, `R`:29, `R`:89

### `server/tests/test_countries.py`
Названия стран по коду номера.

`test_every_known_country_code_has_a_name`:7, `test_country_by_number`:11, `test_russia_kazakhstan_abkhazia_and_unknown`:20

### `server/tests/test_dbsetup.py`


`provisioned`:15, `test_roles_created_with_expected_attributes`:35, `test_app_role_can_work_but_not_rewrite_audit`:56, `test_report_role_is_read_only_without_secrets`:78, `test_provision_twice_rotates_passwords_and_keeps_database`:96, `test_env_lines_contain_urls_only_for_existing_roles`:105, `test_asterisk_role_can_append_queue_log_but_not_read_or_change_it`:112, `url`:19

### `server/tests/test_diag.py`


`env`:14, `FakeAmi`:26, `test_catalog_and_query_whitelist`:41, `test_query_rejects_free_commands`:59, `test_query_without_asterisk`:69, `test_query_needs_permission`:80, `test_services_status`:90, `test_restart_requests_helper_and_audits`:111, `test_restart_work_services_blocked_on_standby`:123, `test_ami_command_collects_multiline_output`:130, `test_ms_import_still_works`:165, `test_reboot_needs_confirmation_and_requests_helper`:169, `__init__`:27, `connect`:30, `close`:33, `command`:36, `Down`:72, `fake_run`:91, `run`:131, `connect`:73, `handle`:132

### `server/tests/test_disk.py`


`admin`:17, `Disk`:23, `disk`:34, `set_s`:49, `add_rec`:56, `wire_removal`:72, `events`:86, `test_level_thresholds`:94, `test_check_emits_and_resolves`:100, `test_check_unavailable_partition`:121, `test_autoclean_deletes_oldest_until_target`:130, `test_autoclean_below_threshold_does_nothing`:155, `test_autoclean_disabled`:165, `test_autoclean_keeps_young_and_foreign`:173, `test_autoclean_prefers_archived_first`:188, `test_autoclean_counts_unarchived`:203, `test_missing_file_is_marked_deleted`:215, `test_api_state_and_manual_autoclean`:230, `test_api_requires_permission`:254, `test_settings_validation`:263, `__init__`:26, `usage`:29, `remove`:78

### `server/tests/test_dispatch.py`


`FakeAmi`:12, `admin`:35, `fake`:43, `call`:50, `test_board_states_and_my_calls`:61, `test_directory_search`:78, `test_transfer`:111, `test_pickup`:139, `test_dispatcher_role_and_permission`:153, `test_favorites_are_personal`:171, `test_favorites_need_permission`:190, `__init__`:13, `connect`:16, `close`:19, `action_list`:22, `action`:25, `originate_queued`:29

### `server/tests/test_events.py`


`admin`:14, `events`:20, `test_emit_dedupes_and_escalates`:25, `test_resolve_then_new_event_is_separate`:40, `test_purge_only_old_resolved`:50, `test_validate_config`:64, `add_channel`:86, `test_dispatch_levels_retries_and_limit`:93, `test_dispatch_gives_up_and_skips_closed_acked_old`:131, `test_dispatch_without_channels_does_nothing`:151, `test_antifraud_lockout_and_trunk_create_events`:158, `test_check_trunk_api_creates_and_resolves_event`:178, `test_events_api_filters_summary_ack_resolve`:195, `test_channels_api_secret_never_returned_and_validation`:221, `test_channel_test_button`:250, `test_send_email_uses_smtp`:266, `test_permissions`:301, `test_settings_validation`:310, `test_antifraud_incoming_creates_event`:320, `ok`:97, `flaky`:100, `bad`:132, `Fake`:269, `__init__`:270, `__enter__`:273, `__exit__`:276, `starttls`:279, `login`:282, `send_message`:285

### `server/tests/test_firewall.py`


`env`:14, `sent`:30, `test_suggestions_come_from_interfaces_and_admin`:34, `test_net_validation_and_duplicates`:40, `test_auto_setup_opens_services_to_station_networks`:61, `test_apply_refuses_when_admin_would_be_locked_out`:70, `test_apply_queues_job_with_validated_rules`:83, `test_confirm_revert_disable_need_state`:104, `test_services_validation_and_closed_portal_blocked`:111, `test_rights_required`:127, `test_ruleset_contents`:138, `_db`:147, `fake_root`:157, `test_validate_body_rejects_dangerous_text`:187, `test_apply_confirm_keeps_rules_for_boot`:201, `test_revert_and_boot_rollback_when_unconfirmed`:220, `test_disable_removes_persistent_file`:232, `test_generic_settings_cannot_bypass_firewall_checks`:244, `test_suggestions_include_local_nets_setting`:252

### `server/tests/test_firmware.py`


`admin`:8, `model`:14, `test_overview_upload_orphans_and_switch`:21, `test_firmware_needs_permission`:43

### `server/tests/test_forwarding.py`


`admin`:13, `today`:19, `put`:24, `test_always_replaces_own_phone`:32, `test_conditional_forward_goes_after_own_phone`:41, `test_ring_group_target_marks_continuation_steps`:55, `test_period_and_enabled`:68, `test_loops_are_rejected_and_chain_is_followed`:89, `test_external_validation_and_unroutable_falls_back`:103, `test_bulk_filters_audit_and_permission`:118, `test_operator_cannot_manage_forwarding`:150, `test_bad_condition`:157

### `server/tests/test_grandstream.py`


`gs_model`:10, `test_examples_render_and_timezones`:21, `test_params_validation_and_secret`:41, `test_gxp2170_config_keys_template_and_second_line`:69, `test_gxp1610_two_keys_only`:125, `test_phonebook_and_firmware`:138, `test_reboot_skips_and_runs`:172, `test_import_csv`:225, `test_posix_timezone`:253, `test_utc_offset_and_other_vendors`:259, `test_device_modules_extend_key_limit`:285, `test_timezone_list_is_valid`:320, `test_gxp2170_virtual_keys_use_other_mode_and_p_groups`:336, `test_grp_keys_use_same_cells_with_own_mode_codes`:370, `_cmd_setup`:391, `test_device_commands_call_phone_api`:413, `test_device_commands_rules`:439, `test_device_sync_uses_ami_notify`:455, `_two_phones`:474, `test_reboot_all_goes_in_batches`:498, `test_reboot_needs_edit_permission`:509, `test_reboot_schedule_api_validates_and_audits`:524, `test_scheduled_reboot_by_day_time_and_once_a_day`:540, `test_scheduled_reboot_skips_busy_phone`:577, `test_second_reboot_is_refused_while_first_runs`:596, `test_templates_enable_click_to_dial_and_dnd_key`:611, `put`:51, `fake`:417, `boom`:466

### `server/tests/test_ha.py`


`FakeShell`:12, `conf`:27, `Clock`:34, `_no_real_status_file`:46, `node`:52, `test_decide`:85, `test_promote_waits_and_yields_if_primary_comes_back`:89, `test_promote_after_confirmation_window`:97, `test_on_event_promote_starts_services_in_order`:103, `test_promote_writes_failover_event`:111, `test_on_event_yield_keeps_keepalived_as_backup`:119, `test_on_event_split_stops_everything_and_release_address`:126, `test_on_event_backup_stops_services_only`:136, `test_config_roundtrip_and_validation`:142, `test_keepalived_conf_has_no_placeholders_and_safe_settings`:158, `test_prepare_postgres_is_idempotent_and_keeps_existing_hba`:169, `test_basebackup_refuses_when_peer_is_not_primary`:185, `test_switchover_requires_primary_and_standby_peer`:193, `test_cli_wipe_needs_confirmation`:200, `admin`:215, `test_nodes_api`:221, `test_nodes_api_needs_login`:236, `stateful`:243, `test_watch_failure_only_notifies`:249, `test_standby_never_depends_on_watch_addresses`:263, `test_check_split_keeps_vip_holder_and_stops_the_other`:269, `test_check_ok_paths`:281, `test_watch_ok_uses_ping_and_tolerates_missing_tool`:289, `test_watch_validation`:306, `test_nodes_api_reports_recordings_sync`:313, `test_detect_pg_version_picks_main_cluster`:319, `test_write_status_dir_is_readable_by_portal`:332, `test_yield_turns_into_promote_when_peer_stops_being_primary`:342, `test_switchover_stops_postgres_before_releasing_address`:351, `test_record_roles_removes_placeholder_rows_for_both_addresses`:360, `test_promote_event_is_per_node`:371, `test_start_services_tries_all_even_if_one_fails`:380, `test_vip_holder_with_stopped_services_starts_them`:396, `test_fence_records_reason_before_stopping_keepalived`:404, `test_mark_standby_writes_signal_for_reboot`:413, `test_cli_rejoin_keeps_old_database`:425, `test_standby_check_clears_stale_fenced_mark`:441, `test_promote_closes_previous_promote_events_of_other_nodes`:448, `test_cold_start_waits_for_peer_and_yields_to_primary`:458, `test_cold_start_promotes_when_peer_never_appears`:469, `test_cold_start_waits_for_local_database_then_yields`:476, `test_cold_start_primary_database_starts_services_after_wait`:486, `test_cold_start_database_never_comes_up_is_fault`:494, `test_database_down_long_after_boot_is_fault_at_once`:502, `_boot_node`:508, `test_boot_check_marks_standby_when_peer_is_primary`:519, `test_boot_check_leaves_node_alone_otherwise`:526, `test_boot_check_does_not_touch_node_that_is_already_standby`:532, `test_boot_check_restarts_postgres_that_already_started_as_primary`:539, `test_postgresql_instances_wait_for_boot_check`:549, `test_boot_unit_runs_before_postgresql`:556, `_handover_node`:562, `test_peer_handover_mark_recognised_only_when_fresh_and_from_peer`:568, `test_promote_skips_wait_when_peer_stopped_gracefully`:579, `test_promote_waits_when_there_is_no_handover_mark`:585, `test_mark_handover_only_on_primary_and_writes_comment`:591, `test_promote_clears_handover_mark`:602, `test_handover_unit_stops_before_keepalived_and_postgres`:608, `test_collect_reports_services_only_for_primary`:614, `test_parse_controldata_and_history`:629, `test_follow_verdict`:636, `test_follow_refuses_diverged_base`:649, `test_boot_check_keeps_diverged_node_unchanged`:659, `test_cli_without_conf_is_a_message_not_a_traceback`:670, `__init__`:13, `run`:16, `ok`:20, `did`:23, `__init__`:35, `now`:38, `sleep`:41, `no_ping`:299, `run`:384, `bad`:662

### `server/tests/test_ha_setup.py`


`env`:14, `request`:34, `configure`:38, `test_setup_info_unconfigured`:47, `test_create_writes_params_privately_and_requests`:53, `test_create_validates`:65, `test_create_refused_when_pair_is_working`:70, `test_create_again_allowed_when_pair_not_connected`:75, `test_package_roundtrip_and_join`:83, `test_join_priority_must_be_lower_and_package_required`:107, `test_upload_rejects_foreign_file`:120, `test_switchover_preconditions`:129, `test_follow_and_rejoin`:140, `test_audit_written`:149, `test_params_and_package_units`:157, `test_sip_bind_warning_only_when_pair_has_single_node_address`:170, `set_setting`:175

### `server/tests/test_hardening.py`


`test_security_headers_on_api_and_page`:9, `test_csv_cells_cannot_become_formulas`:21, `test_directory_export_is_safe`:32, `test_login_throttle_by_address`:38, `test_uploads_stop_at_limit`:51, `test_api_schema_is_not_published`:61

### `server/tests/test_health.py`


`_clean`:11, `events`:19, `test_task_event_after_three_failures_and_closes`:24, `test_task_success_resets_counter`:41, `fake_units`:50, `up`:57, `down`:61, `test_service_down_needs_two_polls_and_resolves`:70, `test_absent_or_disabled_service_ignored_and_self_skipped`:89, `test_agi_hung_when_beat_is_stale`:100, `test_database_outage_reported_after_recovery`:118, `helper`:138, `run_helper`:152, `test_failed_helper_job_reported_once_and_resolved`:158, `test_firewall_auto_rollback_event_and_manual_is_silent`:176, `test_network_change_rolled_back_event`:194, `test_firewall_enabled_without_nftables`:206, `test_transcribe_failure_streak_and_recovery`:222, `test_transcribe_not_ready_event`:264, `test_time_checks`:287, `test_crash_event_on_restart_growth_and_quiet_close`:323, `test_overview_levels`:349, `test_overview_endpoint_requires_permission`:383, `cluster`:400, `run_cluster`:414, `test_cluster_peer_lost_after_two_polls_and_resolves`:420, `test_cluster_replication_not_streaming_and_lag`:433, `test_cluster_closes_old_ha_events_when_healthy_and_skips_standby`:451, `phones_setup`:477, `set_online`:500, `run_phones`:514, `test_phones_mass_drop_and_recovery`:520, `test_small_fluctuation_is_not_mass_drop`:539, `test_phone_offline_only_after_it_was_seen`:551, `test_phone_checks_can_be_switched_off`:569, `unit_state`:51, `Broken`:119, `put`:146, `boom`:225, `run`:293, `poll`:328, `connect`:120

### `server/tests/test_hints.py`


`admin`:12, `FakeAmi`:18, `test_hint_per_active_extension`:27, `test_reload_only_when_changed`:38, `test_template_includes_hints_file`:51, `__init__`:19, `command`:22

### `server/tests/test_ldap.py`


`make_conn`:35, `ldap`:46, `test_check_preview_and_import`:60, `test_update_and_remove_missing`:79, `test_manual_fields_survive`:96, `test_errors_are_readable`:114, `test_settings_validation_and_permissions`:129, `test_email_and_disabled_account_mark_dismissed`:146

### `server/tests/test_live_asterisk.py`
Живая проверка на настоящем Asterisk (make asterisk-test; нужны asterisk, unixODBC, PostgreSQL).

`admin`:34, `pbx`:41, `mk_ext`:147, `ring_and_answer`:155, `test_registration_and_internal_call`:174, `test_ring_group_and_conference_dialled`:207, `test_outbound_and_inbound_via_trunk_with_antifraud`:240, `test_queue_and_ivr`:289, `test_paging_over_ami`:318, `test_spy_over_ami`:359, `_wav`:388, `test_moh_and_system_messages`:401, `test_conference_moderator_live_kick_invite_and_record`:418, `test_sip_settings_applied_and_call_duration_limit`:490, `test_maintenance_log_and_sip_trace`:507, `cli`:109, `mk_ua`:127, `run`:161, `member`:222, `answer`:339, `sup`:370, `callee`:449

### `server/tests/test_live_ha.py`
Живая проверка репликации: два настоящих кластера PostgreSQL на одной машине (127.0.0.2 и .3).

`LiveShell`:28, `sh`:42, `make_node`:46, `wait`:65, `pair`:79, `rows`:97, `test_full_cycle`:101, `test_recordings_over_real_rsyncd`:142, `__init__`:31, `run`:34

### `server/tests/test_logwatch.py`


`_reset`:15, `audit`:20, `make_user`:25, `setting`:33, `run`:40, `test_network_of`:46, `test_login_burst_and_recovery`:54, `test_login_burst_can_be_switched_off`:75, `test_admin_from_new_network_only_after_history`:85, `test_reboot_unexpected_vs_requested`:116, `test_reboot_requested_long_ago_does_not_excuse`:135, `test_logs_size_event_and_threshold_off`:146, `test_logs_measured_only_every_ten_minutes`:165, `sent`:178, `configure`:186, `test_forward_off_and_first_enable_skip_old`:191, `test_forward_events_failed_logins_severity_and_secrets`:213, `test_failed_delivery_keeps_cursor`:241, `test_deliver_udp_and_tcp_really_send`:260, `admin`:282, `test_syslog_settings_validation`:291, `test_syslog_test_button`:303, `test_health_view_token_reads_overview_only`:315, `broken`:248

### `server/tests/test_maintenance.py`


`FakeAmi`:34, `admin`:52, `env`:59, `test_log_filters`:72, `test_log_missing_file_is_reported`:84, `test_trace_start_view_stop_and_download`:90, `test_trace_host_filter_and_validation`:119, `test_trace_expires_by_itself`:128, `test_trace_asterisk_down`:144, `test_internal_state_setting_cannot_be_edited`:151, `test_maintenance_needs_permission`:162, `test_journal_level_filter_for_service_logs`:172, `__init__`:35, `connect`:39, `close`:43, `action`:46

### `server/tests/test_media.py`


`admin`:16, `wav_bytes`:28, `upload`:38, `mk_ext`:44, `route`:50, `test_moh_playlist_builds_links_in_order_and_reloads`:55, `test_moh_reload_failure_is_reported_not_fatal`:74, `test_moh_validation`:82, `test_sound_in_use_cannot_be_deleted`:89, `test_messages_roundtrip_and_validation`:104, `test_plan_gets_message_paths`:115, `test_no_messages_by_default`:134, `test_message_with_missing_file_is_skipped`:143, `test_incoming_gets_busy_but_never_reject_message`:152, `test_antifraud_reject_has_no_message`:165, `test_plan_vars_exposes_message_keys`:178, `test_permissions`:183

### `server/tests/test_monitor.py`


`admin`:11, `test_monitor_states_and_active_calls`:17, `test_today_and_week_stats_on_dashboard`:62, `test_hours_peak_and_fraud_today`:97

### `server/tests/test_netscan.py`


`_clean`:11, `admin`:18, `fake_probe`:24, `run`:39, `test_parse_rejects`:44, `test_parse_ok`:49, `test_fingerprint`:54, `test_scan_rows_and_arp`:60, `test_arp_file`:77, `test_api_flow_and_registered`:88, `test_one_scan_at_a_time`:113, `test_permission`:126

### `server/tests/test_network.py`


`put`:11, `test_network_validation`:15, `test_setup_script_renders_network`:30, `test_setup_script_nat_from_settings`:50, `test_setup_script_adds_base_config_and_samples`:85

### `server/tests/test_numbering.py`


`admin`:7, `mk_range`:13, `mk_ext`:19, `test_ranges_counters_and_overlap`:25, `test_extension_must_be_in_range`:48, `test_extension_crud_soft_delete_and_secret`:56, `test_range_delete_and_shrink_guard`:92, `test_list_filters`:105, `test_profiles_matrix_and_check`:117, `test_group_profile_is_strictest`:154, `test_profile_delete_guard_and_groups`:179, `test_csv_roundtrip`:198, `test_requires_permission`:210

### `server/tests/test_numberplan.py`


`admin`:10, `mk_ext`:16, `test_bad_numbers`:29, `test_good_numbers`:40, `FakeReg`:45, `test_registry_ranges`:53, `test_registry_upload_and_check`:62, `test_bad_number_rule_modes`:77, `test_wave_rule`:115, `cdr_csv`:147, `test_cdr_review_function`:161, `test_cdr_review_api`:175, `test_numberplan_permissions`:187, `has_code`:46, `in_ranges`:49

### `server/tests/test_onec.py`


`onec`:33, `test_preview_import_and_dismissed`:51, `test_rehire_and_missing`:69, `test_file_import_and_scopes`:80, `test_errors_validation_and_rights`:93, `test_manual_status_and_email`:107, `fake`:36

### `server/tests/test_os_apply.py`


`Runner`:26, `env`:51, `test_validate_rejects`:74, `test_validate_ok`:79, `test_strip_iface_removes_only_that_interface`:83, `test_detect_backend`:92, `test_apply_ifupdown_rewrites_files_and_sets_timer_before_restart`:100, `test_confirm_stops_timer`:122, `test_revert_restores_everything`:131, `test_auto_revert_without_pending_is_harmless`:141, `test_guard_rolls_back_unconfirmed_after_reboot`:147, `test_failure_during_apply_restores_and_reports`:154, `test_second_change_blocked_while_pending`:163, `test_networkd_writes_dropin_and_reconfigures`:169, `test_networkmanager_uses_nmcli`:180, `test_system_settings`:197, `test_system_settings_chrony_and_validation`:211, `test_main_reports_errors_on_stderr`:223, `test_busy_address_refused_by_arp`:233, `__init__`:27, `__call__`:30, `names`:46, `with_state`:184, `arp`:237

### `server/tests/test_os_settings.py`


`env`:14, `sent`:30, `params`:34, `test_state_has_sections`:38, `test_change_endpoint_is_light`:44, `test_network_change_queues_job_with_params`:49, `test_address_change_needs_confirmation_flag`:58, `test_network_rejects_bad_params`:72, `test_network_refused_in_ha_pair`:78, `test_second_change_refused_while_pending`:84, `test_confirm_moves_sip_bind_and_queues`:93, `test_confirm_and_revert_need_pending`:104, `test_revert_queues_job`:109, `test_system_settings_queue_and_sync_station_timezone`:115, `test_system_rejects_bad`:129, `test_rollback_seconds_bounds`:133, `test_permission_required`:138

### `server/tests/test_outbound_stats.py`


`admin`:14, `test_classify`:32, `test_off_hours_rules`:41, `test_stats_endpoint`:50, `test_forwarded_calls_counted`:92

### `server/tests/test_paging.py`


`admin`:19, `wav_bytes`:27, `mk_ext`:37, `register`:46, `upload`:59, `FakeAmi`:65, `run`:120, `test_ami_login_and_originate_results`:124, `test_audience_and_start_validation`:142, `test_run_job_pool_and_results`:176, `test_run_job_ami_down_and_cancel`:202, `test_ulaw_and_multicast_stream`:228, `test_multicast_job_and_settings_validation`:251, `__init__`:68, `start`:72, `handle`:76, `finish`:105, `go`:125, `go`:185, `go`:217

### `server/tests/test_paths.py`
Папка программы: у установленной станции пакет лежит в venv, файлы — в /opt/nodus/app.

`test_app_root_env_and_cwd`:6, `test_files_found_from_installed_layout`:17, `test_app_root_from_server_dir_and_venv`:29

### `server/tests/test_peer_channel.py`


`script`:20, `env`:28, `test_generated_pair_is_usable_ed25519_with_marker`:57, `test_install_writes_restricted_line_and_keeps_other_keys`:64, `test_install_rejects_bad_peer_address`:85, `test_install_rejects_tampered_public_key`:91, `test_gate_accepts_only_list`:98, `test_gate_python_side_checks_again`:157, `test_gate_status_shape`:169, `test_ask_uses_restricted_ssh_and_rejects_foreign_commands`:175, `test_poll_writes_result_and_reports_errors`:198, `admin`:213, `set_ha`:219, `test_channel_api_primary_only_and_secret_stored_encrypted`:226, `test_peer_commands_need_channel_and_fresh_answer`:245, `test_single_node_switch_message_points_to_pair`:268, `test_ha_check_starts_peer_tick_at_most_every_ten_seconds`:274, `set_status`:291, `test_gate_follow_refused_on_primary_and_queued_otherwise`:299, `test_follow_peer_api`:310, `E`:29, `cmd`:246, `call`:315

### `server/tests/test_phone_catalog.py`


`test_catalog_lookup_and_totals`:5, `test_catalog_has_no_invented_numbers_for_conflicts`:14, `test_catalog_endpoint`:19

### `server/tests/test_phone_workspace.py`


`device`:12, `test_profiles_inherit_and_override_without_secrets`:26, `test_connect_creates_number_and_assigns_employee_atomically`:65, `test_batch_preview_atomic_capacity_and_staleness`:86, `test_replacement_preview_preserves_number_and_checks_keys`:119, `test_diagnostics_distinguishes_number_from_device`:140, `test_search_and_permissions`:164, `test_batch_can_swap_full_extensions_and_preview_rolls_back`:179, `test_csv_parsing_is_read_only_and_reports_unknown_rows`:202, `test_profile_keys_and_configuration_roundtrip`:225, `test_import_old_configuration_defaults_new_device_params`:249, `test_stale_preview_detects_key_changes_and_replacement_conflict`:265

### `server/tests/test_phones.py`


`admin`:16, `phone_net`:23, `set_setting`:28, `mk_model`:33, `mk_ext`:40, `test_model_validation_and_examples`:48, `test_template_sandbox_blocks_code_access`:69, `test_device_rules`:77, `test_config_needs_server_and_is_audited`:118, `test_provisioning_fetch`:148, `test_directory_crud_and_phone_view`:183, `test_directory_csv_roundtrip`:227, `test_permissions`:243, `test_yealink_example_has_phonebook_and_base_url`:250, `_keys_device`:269, `test_keys_save_zones_and_limits`:274, `test_keys_export_import_roundtrip`:300, `test_keys_parse_reports_bad_rows_without_writing`:321, `test_keys_need_devices_permission`:337, `test_config_server_falls_back_to_phone_request_host`:346, `test_yealink_example_has_line_keys_and_expansion_module`:369, `test_key_label_cannot_inject_config_lines`:404

### `server/tests/test_quality_metrics.py`


`test_parse`:14, `call`:25, `test_store_report_and_event`:36, `test_metrics_formats_and_access`:67

### `server/tests/test_queue_reports.py`


`mk_queue`:19, `log`:25, `test_report_numbers`:37, `test_weekly_mail`:90, `hook`:131, `test_webhook_crud`:144, `test_webhook_events_delivery_and_signature`:170, `test_webhook_answer_event_and_failure`:202, `test_permissions`:227, `sender`:186, `boom`:212

### `server/tests/test_queues.py`


`admin`:15, `mk_ext`:23, `wav_bytes`:31, `route`:41, `test_queue_crud_validation_and_numbers`:46, `test_asterisk_tables_follow_queue`:75, `test_dialing_queue_and_fallback`:92, `test_sounds_upload_validation_and_delete_guard`:103, `test_ivr_flow`:128, `test_ivr_extension_dial_and_inbound_route`:162, `test_schedule_can_point_to_queue`:179, `test_plan_vars_queue_and_ivr`:188

### `server/tests/test_rec_policy.py`


`admin`:12, `mk_ext`:18, `route`:26, `put`:31, `world`:39, `internal_rec`:49, `inbound_rec`:53, `test_default_records_everything`:57, `test_none_mode`:63, `test_internal_selected_and_except`:69, `test_external_by_trunk_and_extension`:80, `test_modes_are_independent`:93, `test_master_switch_wins`:100, `test_conference_never_recorded_here`:106, `test_parties_ignores_trunk_targets`:114, `test_api_roundtrip_and_audit`:120, `test_api_validation`:137, `test_deleted_extension_leaves_list`:149, `test_permissions`:156

### `server/tests/test_recsync.py`


`env`:16, `runner`:26, `add_rec`:47, `status_of`:65, `test_push_copies_ready_files_and_marks_synced`:70, `test_push_failure_keeps_rows_pending`:85, `test_push_ignores_paths_outside_recordings_dir_and_missing_files`:93, `test_pull_missing_after_switchover_and_lost_files`:105, `test_cycle_status_file_and_error`:120, `test_sweep_removes_only_files_deleted_by_primary`:134, `test_rsyncd_conf_limits_access_to_peer`:146, `test_setup_rsync_generates_password_once`:155, `run`:30, `Sh`:158, `run`:159, `ok`:162

### `server/tests/test_release.py`


`make_archive`:9, `test_inspect_reads_version_build_and_head`:29, `test_inspect_rejects_foreign_archive`:37, `test_inspect_rejects_garbage`:43, `test_path_traversal_rejected`:50, `test_symlink_rejected`:61, `test_two_top_folders_rejected`:70, `test_extract_ok`:78, `test_sign_and_verify`:84, `test_tampered_archive_fails`:93, `test_wrong_key_fails`:102, `test_cli_roundtrip`:111

### `server/tests/test_reports.py`


`admin`:14, `call`:21, `seed`:32, `test_fields_and_run`:41, `test_validation`:60, `test_group_filter`:67, `test_kpi`:80, `test_export_xlsx_csv_and_audit`:93, `test_saved_reports`:111, `test_needs_login`:131

### `server/tests/test_resources.py`


`fake_proc`:17, `put`:25, `test_read_proc_fake_and_real`:30, `test_growth_estimate`:38, `test_growth_ignores_restart_and_model_load_step`:49, `test_take_check_events_and_api`:62, `test_growth_event`:82, `test_purge_and_permissions`:93, `test_sipguard_counter_is_bounded`:108, `test_counter_memory_stays_flat`:118

### `server/tests/test_root_helper.py`
Помощник от root (deploy/root-helper.sh) на заглушках: настоящие update.sh и systemctl не нужны.

`script`:23, `env`:30, `stage`:70, `test_apply_network_ok`:74, `test_apply_network_does_not_restart_asterisk_without_changes`:88, `test_apply_network_restarts_when_asterisk_is_not_running`:97, `test_apply_network_failure_keeps_old_applied`:106, `test_legacy_request_without_action_is_network`:112, `test_unknown_action_refused_and_nothing_runs`:116, `test_update_runs_new_update_sh_from_unpacked_archive`:123, `test_update_failure_reports_log`:140, `test_update_not_an_archive`:149, `test_update_without_file`:155, `test_symlink_in_transfer_dir_refused`:159, `test_signature_required_when_key_shipped`:165, `test_rollback_validates_stamp_and_runs_from_copy`:179, `test_restore_passes_key_flag`:187, `test_versions_listing`:202, `ha`:228, `put_params`:238, `test_ha_join_runs_steps_in_order_and_takes_keys`:243, `test_ha_create_does_not_touch_env_or_start_keepalived`:258, `test_ha_bad_params_refused_before_anything_runs`:266, `test_ha_failed_step_stops_the_rest`:276, `test_ha_rejoin_needs_wipe_confirmation`:283, `test_ha_switchover_follow_start`:290, `nas`:303, `put_archive`:315, `test_archive_mount_ok_writes_fstab_and_credentials`:319, `test_archive_mount_fails_when_service_user_cannot_write`:335, `test_archive_mount_is_idempotent`:344, `test_archive_mount_failure_restores_fstab`:351, `test_archive_mount_bad_params_change_nothing`:359, `test_archive_unmount_removes_entry`:366, `tlsenv`:378, `test_tls_enable_ok_checks_https_and_updates_sip`:389, `test_tls_enable_failure_restores_previous_state`:399, `test_tls_disable_checks_plain_http`:407, `test_service_restart_runs_systemctl_for_whitelisted_unit`:416, `test_service_restart_refuses_other_units`:426, `osenv`:435, `test_os_network_passes_params_file_and_reports`:447, `test_os_network_failure_is_reported`:456, `test_os_network_without_params_fails_without_running`:462, `test_os_confirm_and_revert`:468, `coresenv`:474, `test_cores_actions_run_module_with_mode`:486, `test_cores_failure_is_reported`:492, `test_reboot_goes_through_systemd_run_timer`:497, `test_reboot_fallback_without_systemd_run`:506, `astenv`:518, `test_ast_build_passes_only_checked_fields`:529, `test_ast_build_rejects_bad_fields`:542, `test_ast_drop_removes_only_non_current_version`:547, `test_ast_switch_actions_pass_checked_fields`:560, `test_ast_drop_refuses_previous_version`:578, `test_ast_prepare_action`:587, `test_peer_ast_passes_only_listed_commands`:606, `test_peer_ast_rejects_bad_commands`:627, `E`:46, `run`:54

### `server/tests/test_routing.py`


`admin`:12, `mk_trunk`:18, `mk_ext`:25, `test_mask_matching`:33, `test_trunk_crud_and_password_hidden`:39, `test_probe_udp_answer_and_silence`:59, `test_probe_tcp`:82, `test_check_endpoint_records_result`:94, `test_inbound_routes_order_and_match`:102, `test_outbound_longest_prefix_and_rewrite`:150, `test_outbound_validation_and_trunk_in_use`:186, `test_disabled_trunk_not_usable`:205, `test_permissions`:218, `serve`:64

### `server/tests/test_schema.py`


`test_upgrade_downgrade_upgrade`:20, `test_models_match_migrations`:32, `test_pjsip_model_columns_exist_in_asterisk_tables`:40, `test_seed_settings_and_roles`:48, `test_extension_number_unique_among_alive`:83, `test_number_range_check`:98, `test_audit_log_append_only`:107, `test_install_info_single_row`:116, `test_login_unique_case_insensitive`:124

### `server/tests/test_settings.py`


`admin`:7, `values`:13, `test_batch_is_atomic_and_audited`:17, `test_pools_cannot_exceed_total`:33, `test_timezone_and_choices`:42

### `server/tests/test_sip_settings.py`


`put`:15, `test_sip_validation`:19, `test_sip_cross_checks`:31, `test_registration_timers_and_dscp_reach_pjsip_tables`:44, `test_max_duration_passed_to_dialplan`:64, `_render`:74, `test_setup_script_ports_and_dscp_from_settings`:96, `test_setup_script_tcp_off_and_default_ports`:103, `test_setup_script_cli_port_beats_setting`:110, `test_blind_transfer_callerid_modes`:115, `test_callerid_string_keeps_number_and_fits_limit`:134, `test_send_pai_setting_goes_to_endpoints`:144

### `server/tests/test_sipguard.py`


`fail`:11, `test_parse_remote`:15, `test_counter_window`:21, `test_block_after_threshold`:28, `test_protected_and_off_and_watch`:45, `test_manual_ban_unban_expire`:63, `test_permissions`:82, `test_write_acl_rewrites_in_place_without_temp_file`:95, `test_security_event_with_response_header_reaches_handler`:104, `test_apply_acl_reloads_pjsip_only_when_file_changed`:115, `test_local_device_failures_make_event_without_ban`:142, `test_whitelisted_address_is_silent`:160, `FakeAmi`:123, `run`:128, `command`:124

### `server/tests/test_softphone.py`


`admin`:16, `upstream`:24, `web_ext`:50, `test_webrtc_endpoint_settings`:59, `test_config_only_for_webrtc_extensions`:75, `test_softphone_requires_dispatcher_permission`:87, `test_ws_proxy_relays_frames`:97, `test_ws_proxy_rejects_foreign_origin_and_dead_asterisk`:104, `run`:29, `handler`:30, `main`:36

### `server/tests/test_sound_pack.py`


`make_tar`:13, `test_install_status_language_and_delete`:28, `test_language_requires_pack_and_reaches_the_call`:43, `test_bad_archives_are_rejected`:58, `test_new_pack_replaces_old`:73, `test_upload_converts_other_formats`:82, `test_pack_sounds_suggested_and_chosen_for_messages`:100, `test_own_file_wins_over_pack_message`:117, `test_pack_audio_is_confined_to_the_pack`:129, `test_sound_test_calls_only_existing_extensions`:137, `test_sound_test_is_rate_limited_and_needs_permission`:162, `test_moh_can_use_pack_sounds`:177, `fake`:142, `fake`:165

### `server/tests/test_spy.py`


`admin`:15, `fake_ami`:23, `active_call`:47, `test_spy_modes_and_checks`:54, `test_spy_requires_permission`:78, `serve`:30, `main`:31

### `server/tests/test_stale_calls.py`


`_cdr`:9, `test_close_stale_closes_only_calls_without_channel`:17

### `server/tests/test_support_report.py`


`admin`:13, `test_scrub_removes_secrets`:19, `test_report_zip_contents`:30, `test_report_needs_permission`:68

### `server/tests/test_system.py`


`env`:25, `put`:39, `archive_bytes`:43, `request_file`:47, `test_info`:51, `test_upload_and_start_update`:58, `test_garbage_archive_rejected_and_not_kept`:73, `test_empty_upload`:79, `test_too_big_upload`:83, `test_older_schema_refused`:91, `test_foreign_archive_refused`:99, `test_signature_required_flow`:104, `test_signature_before_archive_refused`:121, `test_no_helper`:125, `test_running_job_blocks_new_one`:134, `test_stale_running_job_is_reported_failed`:144, `test_discard_staged`:152, `test_rollback_flow`:158, `test_refresh_versions`:173, `fake_verify`:179, `test_restore_from_listed_backup`:184, `test_restore_from_upload_and_bad_archive`:203, `test_restore_without_staged`:212, `test_restore_key_requires_key_in_backup`:216, `test_needs_permission`:228, `test_current_migration_matches_repo`:236, `_passport`:243, `_stage_with`:251, `test_same_station_needs_no_confirmation`:260, `test_other_station_requires_confirmation`:267, `test_other_nodes_require_confirmation`:279, `test_old_copy_without_passport_requires_confirmation`:286, `test_standby_node_blocks_restore`:292, `test_station_save_load_keeps_nodes_and_network`:302, `test_app_root_prefers_env_then_workdir`:325, `test_kept_update_is_offered_for_the_second_node`:342, `test_kept_update_needs_permission`:359, `test_files_dir_gets_private_mode`:364

### `server/tests/test_tls.py`


`env`:18, `make_pair`:30, `test_initial_state`:47, `test_selfsigned_created_with_sans_and_key_encrypted`:53, `test_selfsigned_validation`:69, `test_csr_then_signed_flow`:73, `test_signed_without_csr_refused`:100, `test_upload_pair_checks_key_expiry_and_garbage`:105, `test_enable_requests_apply_and_disable_resets_cookie_secure`:121, `test_cannot_delete_while_https_enabled`:136, `test_materialize_writes_files_and_ssl_args`:148, `test_expiry_events`:168

### `server/tests/test_transcribe.py`


`stt`:16, `model_zip`:27, `add_rec`:35, `upload_model`:49, `test_model_upload_and_status`:57, `test_run_once_and_search`:74, `test_failure_then_retry`:90, `test_off_or_no_model_does_nothing`:103, `test_permissions_and_settings`:113, `test_manual_transcribe_works_when_auto_is_off`:124, `test_enable_disable_reload_and_worker_state`:142, `test_transcribe_controls_need_rights_and_service_keys_protected`:168, `broken`:159

### `server/tests/test_users.py`


`admin`:11, `role_id`:19, `test_operator_has_no_access_to_user_management`:23, `test_unauthenticated_has_no_access`:30, `test_admin_creates_user_who_must_change_password`:34, `test_role_permissions_grant_access`:56, `test_last_administrator_is_protected`:76, `test_deactivate_kills_sessions`:83, `test_reset_password_unlock_and_reset_totp`:99, `test_changes_are_audited`:124, `test_last_login_and_timezone_exposed`:133

### `server/tests/test_vm_fixes.py`
Правки по проверке на рабочей ВМ: второй фактор можно пропустить, роль оператора конференций,

`admin`:11, `set_setting`:18, `test_skip_second_factor_when_allowed`:24, `test_skip_refused_when_forbidden_or_totp_already_set`:33, `test_enable_and_disable_second_factor_from_portal`:45, `test_me_reports_idle_timeout`:70, `test_conference_operator_role_runs_conferences_and_rooms`:82, `test_numberplan_files_are_listed`:110, `test_delete_user_is_soft_and_frees_login`:131, `test_delete_user_guards`:146

### `server/tests/test_voicemail.py`


`route`:17, `make_wav`:22, `vm`:32, `enable`:38, `test_box_validation_and_list`:45, `test_plan_gets_voicemail_when_enabled`:66, `test_register_listen_delete`:80, `test_register_rejects_bad_files`:100, `test_email_and_purge`:115, `test_permissions`:161, `boom`:142

### `server/tests/test_web_mount.py`


`test_spa_served_with_fallback_and_no_api_leak`:7, `test_no_web_dir_means_no_mount`:23

### `server/tests/test_wizard.py`


`setup`:15, `test_status_open_on_fresh_station`:30, `test_closed_if_users_exist`:34, `test_migration_closes_wizard_when_admin_exists`:40, `test_no_code_no_access`:60, `test_code_format_is_forgiving`:70, `test_bruteforce_is_throttled`:76, `test_throttle_expires`:84, `test_new_code_replaces_old`:92, `test_state_has_detected_values`:99, `test_settings_validated_like_in_portal`:108, `test_wizard_cannot_touch_other_settings`:122, `test_ranges_add_and_delete`:129, `test_batch_without_ranges_fails`:138, `test_batch_creates_numbers_skipping_busy`:145, `test_batch_jumps_between_ranges`:167, `test_batch_limit_is_only_free_numbers`:177, `test_batch_returns_no_passwords`:190, `test_finish_creates_admin_and_closes`:197, `test_finish_rejects_bad_login`:216, `test_cli_setup_code`:222, `test_wizard_settings_not_editable_in_portal`:235, `test_finish_requests_apply_when_helper_present`:244, `test_finish_without_helper_says_unavailable`:254, `test_wizard_can_choose_http_mode`:261

### `tests_e2e/e2e.py`
Сценарий в настоящем браузере: вход, второй фактор, пользователи, нумерация, настройки.

`totp`:19, `wizard`:26, `run`:77, `layout`:797

### `tests_e2e/phone_workspace.py`
Браузерная регрессия мастера, профилей, назначения, замены и общего поиска.

`api`:24

### `tests_e2e/run_e2e.py`
Поднимает отдельную базу и сервер, гоняет браузерный сценарий, убирает за собой.

`conninfo`:27, `drop_db`:34, `main`:39

## API

Учитывать prefix роутера при составлении полного URL.

- `GET '/api/health'` → `server/nodus/main.py:183` (health)
- `GET '/{path:path}'` → `server/nodus/main.py:201` (spa)
- `GET '/settings'` → `server/nodus/routers/admin.py:141` (list_settings)
- `PUT '/settings/{key}'` → `server/nodus/routers/admin.py:357` (put_setting)
- `PUT '/settings'` → `server/nodus/routers/admin.py:363` (put_settings)
- `GET '/audit'` → `server/nodus/routers/admin.py:369` (list_audit)
- `GET '/scenarios'` → `server/nodus/routers/alerts.py:141` (scenarios)
- `POST '/scenarios'` → `server/nodus/routers/alerts.py:147` (create)
- `PUT '/scenarios/{sid}'` → `server/nodus/routers/alerts.py:163` (update)
- `DELETE '/scenarios/{sid}'` → `server/nodus/routers/alerts.py:178` (remove)
- `POST '/scenarios/{sid}/launch'` → `server/nodus/routers/alerts.py:189` (launch)
- `POST '/scenarios/{sid}/clear'` → `server/nodus/routers/alerts.py:202` (clear)
- `GET '/active'` → `server/nodus/routers/alerts.py:212` (active)
- `GET '/log'` → `server/nodus/routers/alerts.py:218` (log)
- `GET '/antifraud/rules'` → `server/nodus/routers/antifraud.py:57` (list_rules)
- `PUT '/antifraud/rules/{code}'` → `server/nodus/routers/antifraud.py:95` (update_rule)
- `GET '/antifraud/summary'` → `server/nodus/routers/antifraud.py:158` (summary)
- `POST '/antifraud/restart-observation'` → `server/nodus/routers/antifraud.py:183` (restart_observation)
- `GET '/antifraud/events'` → `server/nodus/routers/antifraud.py:219` (list_events)
- `POST '/antifraud/events/{eid}/resolve'` → `server/nodus/routers/antifraud.py:263` (resolve_event)
- `POST '/antifraud/complaints'` → `server/nodus/routers/antifraud.py:301` (add_complaint)
- `GET '/antifraud/proposals'` → `server/nodus/routers/antifraud.py:354` (list_proposals)
- `POST '/antifraud/proposals/accept'` → `server/nodus/routers/antifraud.py:363` (accept_proposal)
- `POST '/antifraud/proposals/dismiss'` → `server/nodus/routers/antifraud.py:375` (dismiss_proposal)
- `GET '/number-lists'` → `server/nodus/routers/antifraud.py:462` (list_entries)
- `POST '/number-lists'` → `server/nodus/routers/antifraud.py:474` (create_entry)
- `DELETE '/number-lists/{eid}'` → `server/nodus/routers/antifraud.py:485` (delete_entry)
- `POST '/number-lists-import'` → `server/nodus/routers/antifraud.py:520` (import_entries)
- `GET '/number-lists-export.csv'` → `server/nodus/routers/antifraud.py:577` (export_entries)
- `GET '/number-lists-check'` → `server/nodus/routers/antifraud.py:601` (check_number)
- `GET '/antifraud/number-report.csv'` → `server/nodus/routers/antifraud.py:627` (number_report)
- `GET '/antifraud/numberplan'` → `server/nodus/routers/antifraud.py:668` (numberplan_status)
- `POST '/antifraud/numberplan'` → `server/nodus/routers/antifraud.py:673` (numberplan_upload)
- `DELETE '/antifraud/numberplan'` → `server/nodus/routers/antifraud.py:722` (numberplan_clear)
- `GET '/antifraud/numberplan/check'` → `server/nodus/routers/antifraud.py:736` (numberplan_check)
- `POST '/antifraud/cdr-review'` → `server/nodus/routers/antifraud.py:748` (cdr_review_upload)
- `GET ''` → `server/nodus/routers/apitokens.py:46` (items)
- `POST ''` → `server/nodus/routers/apitokens.py:52` (create)
- `DELETE '/{tid}'` → `server/nodus/routers/apitokens.py:87` (revoke)
- `GET '/apply'` → `server/nodus/routers/apply.py:18` (get_status)
- `POST '/apply'` → `server/nodus/routers/apply.py:23` (apply_now)
- `GET ''` → `server/nodus/routers/archive.py:22` (state)
- `POST '/test'` → `server/nodus/routers/archive.py:41` (test)
- `PUT '/password'` → `server/nodus/routers/archive.py:57` (set_password)
- `POST '/mount'` → `server/nodus/routers/archive.py:72` (mount)
- `POST '/unmount'` → `server/nodus/routers/archive.py:89` (unmount)
- `POST '/login'` → `server/nodus/routers/auth.py:59` (login)
- `GET '/me'` → `server/nodus/routers/auth.py:121` (me)
- `POST '/logout'` → `server/nodus/routers/auth.py:142` (logout)
- `POST '/totp/enroll'` → `server/nodus/routers/auth.py:151` (totp_enroll)
- `POST '/totp/confirm'` → `server/nodus/routers/auth.py:188` (totp_confirm)
- `POST '/totp/skip'` → `server/nodus/routers/auth.py:199` (totp_skip)
- `GET '/totp/status'` → `server/nodus/routers/auth.py:215` (totp_status)
- `POST '/totp/disable'` → `server/nodus/routers/auth.py:229` (totp_disable)
- `POST '/totp/verify'` → `server/nodus/routers/auth.py:247` (totp_verify)
- `POST '/change-password'` → `server/nodus/routers/auth.py:256` (change_password)
- `GET ''` → `server/nodus/routers/backups.py:26` (items)
- `POST ''` → `server/nodus/routers/backups.py:34` (create)
- `POST '/{name}/verify'` → `server/nodus/routers/backups.py:46` (verify)
- `GET '/{name}'` → `server/nodus/routers/backups.py:56` (download)
- `DELETE '/{name}'` → `server/nodus/routers/backups.py:72` (delete)
- `GET ''` → `server/nodus/routers/branding.py:58` (branding)
- `GET '/logo'` → `server/nodus/routers/branding.py:63` (logo)
- `PUT '/logo'` → `server/nodus/routers/branding.py:81` (upload_logo)
- `DELETE '/logo'` → `server/nodus/routers/branding.py:112` (delete_logo)
- `GET ''` → `server/nodus/routers/call_webhooks.py:85` (items)
- `POST ''` → `server/nodus/routers/call_webhooks.py:90` (create)
- `PUT '/{hid}'` → `server/nodus/routers/call_webhooks.py:98` (update)
- `DELETE '/{hid}'` → `server/nodus/routers/call_webhooks.py:105` (remove)
- `POST '/{hid}/test'` → `server/nodus/routers/call_webhooks.py:115` (test)
- `GET '/ring-groups'` → `server/nodus/routers/callflow.py:136` (list_ring_groups)
- `POST '/ring-groups'` → `server/nodus/routers/callflow.py:141` (create_ring_group)
- `PUT '/ring-groups/{gid}'` → `server/nodus/routers/callflow.py:163` (update_ring_group)
- `DELETE '/ring-groups/{gid}'` → `server/nodus/routers/callflow.py:177` (delete_ring_group)
- `GET '/schedules'` → `server/nodus/routers/callflow.py:261` (list_schedules)
- `POST '/schedules'` → `server/nodus/routers/callflow.py:266` (create_schedule)
- `PUT '/schedules/{sid}'` → `server/nodus/routers/callflow.py:287` (update_schedule)
- `DELETE '/schedules/{sid}'` → `server/nodus/routers/callflow.py:300` (delete_schedule)
- `GET '/schedules/{sid}/check'` → `server/nodus/routers/callflow.py:310` (check_schedule)
- `GET '/conference-rooms'` → `server/nodus/routers/callflow.py:383` (list_rooms)
- `POST '/conference-rooms'` → `server/nodus/routers/callflow.py:389` (create_room)
- `PUT '/conference-rooms/{rid}'` → `server/nodus/routers/callflow.py:408` (update_room)
- `DELETE '/conference-rooms/{rid}'` → `server/nodus/routers/callflow.py:421` (delete_room)
- `GET '/calls'` → `server/nodus/routers/calls.py:116` (list_calls)
- `GET '/recordings'` → `server/nodus/routers/calls.py:134` (list_recordings)
- `GET '/calls.csv'` → `server/nodus/routers/calls.py:154` (export_calls)
- `GET '/recordings/{rec_id}/audio'` → `server/nodus/routers/calls.py:202` (recording_audio)
- `DELETE '/recordings/{rec_id}'` → `server/nodus/routers/calls.py:232` (delete_recording)
- `GET '/recording-access'` → `server/nodus/routers/calls.py:252` (recording_access)
- `GET '/calls/summary'` → `server/nodus/routers/calls.py:275` (calls_summary)
- `GET '/conference-rooms/{rid}/live'` → `server/nodus/routers/conference.py:40` (live)
- `POST '/conference-rooms/{rid}/kick'` → `server/nodus/routers/conference.py:58` (kick)
- `POST '/conference-rooms/{rid}/mute'` → `server/nodus/routers/conference.py:67` (mute)
- `POST '/conference-rooms/{rid}/end'` → `server/nodus/routers/conference.py:74` (end)
- `POST '/conference-rooms/{rid}/invite'` → `server/nodus/routers/conference.py:88` (invite)
- `POST '/conference-rooms/{rid}/call'` → `server/nodus/routers/conference.py:104` (call_one)
- `GET '/conference-groups'` → `server/nodus/routers/conference.py:135` (list_groups)
- `POST '/conference-groups'` → `server/nodus/routers/conference.py:154` (create_group)
- `PUT '/conference-groups/{gid}'` → `server/nodus/routers/conference.py:170` (update_group)
- `DELETE '/conference-groups/{gid}'` → `server/nodus/routers/conference.py:179` (delete_group)
- `POST '/export'` → `server/nodus/routers/config.py:28` (export)
- `POST '/import'` → `server/nodus/routers/config.py:42` (import_)
- `GET '/services'` → `server/nodus/routers/diag.py:27` (services)
- `POST '/services/{key}/restart'` → `server/nodus/routers/diag.py:38` (restart)
- `POST '/reboot'` → `server/nodus/routers/diag.py:62` (reboot)
- `GET '/asterisk/queries'` → `server/nodus/routers/diag.py:78` (queries)
- `POST '/asterisk/query'` → `server/nodus/routers/diag.py:83` (query)
- `GET '/directory'` → `server/nodus/routers/directory.py:137` (list_entries)
- `POST '/directory'` → `server/nodus/routers/directory.py:157` (create_entry)
- `PUT '/directory/{eid}'` → `server/nodus/routers/directory.py:176` (update_entry)
- `DELETE '/directory/{eid}'` → `server/nodus/routers/directory.py:193` (delete_entry)
- `GET '/directory-export.csv'` → `server/nodus/routers/directory.py:212` (export_csv)
- `POST '/directory-import'` → `server/nodus/routers/directory.py:242` (import_csv)
- `GET ''` → `server/nodus/routers/disk.py:24` (state)
- `POST '/autoclean'` → `server/nodus/routers/disk.py:38` (run_autoclean)
- `GET '/state'` → `server/nodus/routers/dispatch.py:21` (state)
- `GET '/directory'` → `server/nodus/routers/dispatch.py:26` (directory)
- `POST '/transfer'` → `server/nodus/routers/dispatch.py:36` (transfer)
- `POST '/pickup'` → `server/nodus/routers/dispatch.py:54` (pickup)
- `GET '/favorites'` → `server/nodus/routers/dispatch.py:71` (favorites)
- `PUT '/favorites/{number}'` → `server/nodus/routers/dispatch.py:82` (add_favorite)
- `DELETE '/favorites/{number}'` → `server/nodus/routers/dispatch.py:100` (remove_favorite)
- `GET ''` → `server/nodus/routers/events.py:37` (items)
- `GET '/summary'` → `server/nodus/routers/events.py:61` (summary)
- `GET '/overview'` → `server/nodus/routers/events.py:73` (overview)
- `POST '/{event_id}/ack'` → `server/nodus/routers/events.py:90` (ack)
- `POST '/{event_id}/resolve'` → `server/nodus/routers/events.py:100` (close)
- `GET ''` → `server/nodus/routers/events.py:156` (channels)
- `POST ''` → `server/nodus/routers/events.py:162` (create_channel)
- `PUT '/{cid}'` → `server/nodus/routers/events.py:178` (update_channel)
- `DELETE '/{cid}'` → `server/nodus/routers/events.py:193` (delete_channel)
- `POST '/{cid}/test'` → `server/nodus/routers/events.py:202` (test_channel)
- `GET '/extensions'` → `server/nodus/routers/extensions.py:214` (list_extensions)
- `POST '/extensions'` → `server/nodus/routers/extensions.py:233` (create_extension)
- `PUT '/extensions/{eid}'` → `server/nodus/routers/extensions.py:240` (update_extension)
- `DELETE '/extensions/{eid}'` → `server/nodus/routers/extensions.py:265` (delete_extension)
- `GET '/extensions/{eid}/secret'` → `server/nodus/routers/extensions.py:286` (show_secret)
- `POST '/extensions/{eid}/secret'` → `server/nodus/routers/extensions.py:305` (regenerate_secret)
- `GET '/extensions-export.csv'` → `server/nodus/routers/extensions.py:326` (export_csv)
- `POST '/extensions-import'` → `server/nodus/routers/extensions.py:358` (import_csv)
- `GET '/groups'` → `server/nodus/routers/extensions.py:451` (list_groups)
- `POST '/groups'` → `server/nodus/routers/extensions.py:459` (create_group)
- `PUT '/groups/{gid}'` → `server/nodus/routers/extensions.py:492` (update_group)
- `DELETE '/groups/{gid}'` → `server/nodus/routers/extensions.py:511` (delete_group)
- `GET ''` → `server/nodus/routers/firewall.py:50` (state)
- `GET '/change'` → `server/nodus/routers/firewall.py:75` (change)
- `GET '/suggestions'` → `server/nodus/routers/firewall.py:83` (suggestions)
- `POST '/nets'` → `server/nodus/routers/firewall.py:88` (add_net)
- `DELETE '/nets/{net_id}'` → `server/nodus/routers/firewall.py:98` (remove_net)
- `PUT '/services'` → `server/nodus/routers/firewall.py:107` (set_services)
- `POST '/auto'` → `server/nodus/routers/firewall.py:117` (auto)
- `POST '/preview'` → `server/nodus/routers/firewall.py:126` (preview)
- `POST '/apply'` → `server/nodus/routers/firewall.py:132` (apply_rules)
- `POST '/confirm'` → `server/nodus/routers/firewall.py:150` (confirm)
- `POST '/revert'` → `server/nodus/routers/firewall.py:164` (revert)
- `POST '/disable'` → `server/nodus/routers/firewall.py:175` (disable)
- `GET ''` → `server/nodus/routers/firmware.py:64` (overview)
- `PUT '/enabled'` → `server/nodus/routers/firmware.py:111` (set_enabled)
- `DELETE '/files/{name}'` → `server/nodus/routers/firmware.py:126` (delete_orphan)
- `GET '/forwards'` → `server/nodus/routers/forwarding.py:106` (list_forwards)
- `POST '/forwards'` → `server/nodus/routers/forwarding.py:127` (create_forwards)
- `PUT '/forwards/{fid}'` → `server/nodus/routers/forwarding.py:177` (update_forward)
- `DELETE '/forwards/{fid}'` → `server/nodus/routers/forwarding.py:192` (delete_forward)
- `GET '/setup'` → `server/nodus/routers/ha_setup.py:106` (setup_info)
- `POST '/create'` → `server/nodus/routers/ha_setup.py:148` (create)
- `POST '/package'` → `server/nodus/routers/ha_setup.py:162` (package)
- `PUT '/package'` → `server/nodus/routers/ha_setup.py:187` (upload_package)
- `POST '/join'` → `server/nodus/routers/ha_setup.py:198` (join)
- `POST '/start'` → `server/nodus/routers/ha_setup.py:237` (start)
- `POST '/switchover'` → `server/nodus/routers/ha_setup.py:243` (switchover)
- `POST '/follow'` → `server/nodus/routers/ha_setup.py:254` (follow)
- `POST '/follow-peer'` → `server/nodus/routers/ha_setup.py:263` (follow_peer)
- `POST '/rejoin'` → `server/nodus/routers/ha_setup.py:277` (rejoin)
- `GET '/status'` → `server/nodus/routers/ldap.py:33` (status)
- `PUT '/password'` → `server/nodus/routers/ldap.py:39` (set_password)
- `POST '/test'` → `server/nodus/routers/ldap.py:48` (test)
- `POST '/preview'` → `server/nodus/routers/ldap.py:53` (preview)
- `POST '/import'` → `server/nodus/routers/ldap.py:59` (do_import)
- `GET '/log'` → `server/nodus/routers/maintenance.py:40` (log)
- `GET '/trace'` → `server/nodus/routers/maintenance.py:52` (trace)
- `POST '/trace/start'` → `server/nodus/routers/maintenance.py:71` (start)
- `POST '/trace/stop'` → `server/nodus/routers/maintenance.py:79` (stop)
- `GET '/trace/download'` → `server/nodus/routers/maintenance.py:87` (download)
- `GET '/cores'` → `server/nodus/routers/maintenance.py:100` (cores)
- `POST '/cores'` → `server/nodus/routers/maintenance.py:110` (cores_switch)
- `GET '/cores/{name}/trace'` → `server/nodus/routers/maintenance.py:121` (cores_trace)
- `GET '/support-report'` → `server/nodus/routers/maintenance.py:129` (support_report_file)
- `GET '/syslog'` → `server/nodus/routers/maintenance.py:143` (syslog_status)
- `POST '/syslog/test'` → `server/nodus/routers/maintenance.py:149` (syslog_test)
- `GET '/asterisk/versions'` → `server/nodus/routers/maintenance.py:171` (asterisk_versions)
- `PUT '/asterisk/gpg'` → `server/nodus/routers/maintenance.py:186` (asterisk_gpg_set)
- `DELETE '/asterisk/gpg'` → `server/nodus/routers/maintenance.py:195` (asterisk_gpg_clear)
- `PUT '/asterisk/versions/signature'` → `server/nodus/routers/maintenance.py:203` (asterisk_signature)
- `POST '/asterisk/versions/build'` → `server/nodus/routers/maintenance.py:211` (asterisk_build)
- `PUT '/asterisk/versions/archive'` → `server/nodus/routers/maintenance.py:222` (asterisk_upload)
- `DELETE '/asterisk/versions/{version}'` → `server/nodus/routers/maintenance.py:254` (asterisk_drop)
- `POST '/asterisk/versions/switch'` → `server/nodus/routers/maintenance.py:268` (asterisk_switch)
- `DELETE '/asterisk/versions/switch/wait'` → `server/nodus/routers/maintenance.py:281` (asterisk_switch_wait_cancel)
- `POST '/asterisk/versions/confirm'` → `server/nodus/routers/maintenance.py:289` (asterisk_confirm)
- `POST '/asterisk/versions/revert'` → `server/nodus/routers/maintenance.py:297` (asterisk_revert)
- `GET '/asterisk/pair'` → `server/nodus/routers/maintenance.py:308` (asterisk_pair)
- `POST '/asterisk/pair/channel'` → `server/nodus/routers/maintenance.py:313` (asterisk_pair_channel)
- `POST '/asterisk/pair/peer'` → `server/nodus/routers/maintenance.py:335` (asterisk_peer)
- `GET '/moh'` → `server/nodus/routers/media.py:50` (get_moh)
- `PUT '/moh'` → `server/nodus/routers/media.py:62` (set_moh)
- `GET '/system-messages'` → `server/nodus/routers/media.py:102` (get_messages)
- `PUT '/system-messages'` → `server/nodus/routers/media.py:107` (set_messages)
- `GET '/sound-pack/sounds'` → `server/nodus/routers/media.py:127` (pack_sounds)
- `PUT '/system-messages/pack'` → `server/nodus/routers/media.py:140` (set_pack_messages)
- `GET '/sound-pack/audio'` → `server/nodus/routers/media.py:156` (pack_audio)
- `POST '/sound-test'` → `server/nodus/routers/media.py:174` (sound_test)
- `GET '/sound-pack'` → `server/nodus/routers/media.py:229` (pack_status)
- `POST '/sound-pack'` → `server/nodus/routers/media.py:234` (pack_upload)
- `DELETE '/sound-pack'` → `server/nodus/routers/media.py:261` (pack_delete)
- `PUT '/sound-language'` → `server/nodus/routers/media.py:271` (set_language)
- `GET '/api/metrics'` → `server/nodus/routers/metrics.py:22` (prometheus)
- `GET '/api/metrics.json'` → `server/nodus/routers/metrics.py:28` (zabbix)
- `GET '/api/quality'` → `server/nodus/routers/metrics.py:33` (quality)
- `GET '/monitor'` → `server/nodus/routers/monitor.py:212` (monitor)
- `POST '/monitor/spy'` → `server/nodus/routers/monitor.py:223` (spy)
- `GET '/network-scan/suggest'` → `server/nodus/routers/netscan.py:49` (suggest)
- `POST '/network-scan'` → `server/nodus/routers/netscan.py:54` (start_scan)
- `GET '/network-scan'` → `server/nodus/routers/netscan.py:67` (scan_result)
- `GET ''` → `server/nodus/routers/nodes.py:20` (nodes)
- `GET '/ranges'` → `server/nodus/routers/numbering.py:84` (list_ranges)
- `POST '/ranges'` → `server/nodus/routers/numbering.py:90` (create_range)
- `PUT '/ranges/{rid}'` → `server/nodus/routers/numbering.py:115` (update_range)
- `DELETE '/ranges/{rid}'` → `server/nodus/routers/numbering.py:142` (delete_range)
- `GET '/directions'` → `server/nodus/routers/numbering.py:195` (list_directions)
- `POST '/directions'` → `server/nodus/routers/numbering.py:203` (create_direction)
- `PUT '/directions/{did}'` → `server/nodus/routers/numbering.py:231` (update_direction)
- `DELETE '/directions/{did}'` → `server/nodus/routers/numbering.py:264` (delete_direction)
- `GET '/profiles'` → `server/nodus/routers/numbering.py:342` (list_profiles)
- `POST '/profiles'` → `server/nodus/routers/numbering.py:350` (create_profile)
- `PUT '/profiles/{pid}'` → `server/nodus/routers/numbering.py:377` (update_profile)
- `PUT '/profiles/{pid}/matrix'` → `server/nodus/routers/numbering.py:400` (set_matrix)
- `DELETE '/profiles/{pid}'` → `server/nodus/routers/numbering.py:433` (delete_profile)
- `GET '/exceptions'` → `server/nodus/routers/numbering.py:471` (list_exceptions)
- `POST '/exceptions'` → `server/nodus/routers/numbering.py:479` (create_exception)
- `DELETE '/exceptions/{rid}'` → `server/nodus/routers/numbering.py:505` (delete_exception)
- `GET '/dial/check'` → `server/nodus/routers/numbering.py:527` (dial_check)
- `GET '/status'` → `server/nodus/routers/onec.py:47` (status)
- `PUT '/password'` → `server/nodus/routers/onec.py:53` (set_password)
- `POST '/test'` → `server/nodus/routers/onec.py:62` (test)
- `POST '/preview'` → `server/nodus/routers/onec.py:67` (preview)
- `POST '/import'` → `server/nodus/routers/onec.py:72` (do_import)
- `POST '/file'` → `server/nodus/routers/onec.py:80` (from_file)
- `GET ''` → `server/nodus/routers/os_settings.py:48` (state)
- `GET '/change'` → `server/nodus/routers/os_settings.py:57` (change)
- `POST '/network'` → `server/nodus/routers/os_settings.py:63` (network)
- `POST '/system'` → `server/nodus/routers/os_settings.py:105` (system)
- `POST '/confirm'` → `server/nodus/routers/os_settings.py:139` (confirm)
- `POST '/revert'` → `server/nodus/routers/os_settings.py:158` (revert)
- `GET '/audience'` → `server/nodus/routers/paging.py:49` (audience)
- `POST ''` → `server/nodus/routers/paging.py:54` (start)
- `GET '/jobs'` → `server/nodus/routers/paging.py:81` (jobs)
- `GET '/jobs/{jid}'` → `server/nodus/routers/paging.py:87` (job)
- `POST '/jobs/{jid}/cancel'` → `server/nodus/routers/paging.py:95` (cancel)
- `GET '/profiles'` → `server/nodus/routers/phone_workspace.py:70` (profiles)
- `POST '/profiles'` → `server/nodus/routers/phone_workspace.py:105` (create_profile)
- `PUT '/profiles/{pid}'` → `server/nodus/routers/phone_workspace.py:110` (update_profile)
- `DELETE '/profiles/{pid}'` → `server/nodus/routers/phone_workspace.py:115` (delete_profile)
- `GET '/options'` → `server/nodus/routers/phone_workspace.py:137` (options)
- `POST '/connect'` → `server/nodus/routers/phone_workspace.py:172` (connect)
- `GET '/devices/{did}'` → `server/nodus/routers/phone_workspace.py:233` (overview)
- `POST '/assign/parse'` → `server/nodus/routers/phone_workspace.py:343` (parse_assignment)
- `POST '/assign'` → `server/nodus/routers/phone_workspace.py:440` (assign)
- `POST '/devices/{did}/replace'` → `server/nodus/routers/phone_workspace.py:538` (replace)
- `GET '/phone-timezones'` → `server/nodus/routers/phones.py:123` (timezones)
- `GET '/phone-catalog'` → `server/nodus/routers/phones.py:137` (phone_catalog)
- `GET '/phone-models'` → `server/nodus/routers/phones.py:143` (list_models)
- `GET '/phone-models/examples'` → `server/nodus/routers/phones.py:149` (model_examples)
- `POST '/phone-models/preview'` → `server/nodus/routers/phones.py:154` (preview_model)
- `POST '/phone-models'` → `server/nodus/routers/phones.py:169` (create_model)
- `PUT '/phone-models/{mid}'` → `server/nodus/routers/phones.py:199` (update_model)
- `DELETE '/phone-models/{mid}'` → `server/nodus/routers/phones.py:224` (delete_model)
- `GET '/devices'` → `server/nodus/routers/phones.py:417` (list_devices)
- `POST '/devices'` → `server/nodus/routers/phones.py:481` (create_device)
- `PUT '/devices/{did}'` → `server/nodus/routers/phones.py:488` (update_device)
- `PUT '/devices/{did}/keys'` → `server/nodus/routers/phones.py:515` (put_device_keys)
- `GET '/devices/{did}/keys.csv'` → `server/nodus/routers/phones.py:541` (export_device_keys)
- `POST '/devices/{did}/keys/parse'` → `server/nodus/routers/phones.py:572` (parse_device_keys)
- `DELETE '/devices/{did}'` → `server/nodus/routers/phones.py:638` (delete_device)
- `GET '/devices/{did}/config'` → `server/nodus/routers/phones.py:658` (device_config)
- `GET '/directory.xml'` → `server/nodus/routers/phones.py:696` (prov_directory_xml)
- `GET '/phonebook.xml'` → `server/nodus/routers/phones.py:702` (prov_phonebook_xml)
- `GET '/firmware/{name}'` → `server/nodus/routers/phones.py:708` (prov_firmware)
- `GET '/directory.csv'` → `server/nodus/routers/phones.py:723` (prov_directory_csv)
- `GET '/{filename}'` → `server/nodus/routers/phones.py:729` (prov_file)
- `GET '/key-templates'` → `server/nodus/routers/phones.py:813` (list_key_templates)
- `POST '/key-templates'` → `server/nodus/routers/phones.py:821` (create_key_template)
- `PUT '/key-templates/{tid}'` → `server/nodus/routers/phones.py:846` (update_key_template)
- `DELETE '/key-templates/{tid}'` → `server/nodus/routers/phones.py:864` (delete_key_template)
- `PUT '/phone-models/{mid}/firmware'` → `server/nodus/routers/phones.py:879` (upload_firmware)
- `DELETE '/phone-models/{mid}/firmware'` → `server/nodus/routers/phones.py:917` (delete_firmware)
- `POST '/devices/reboot'` → `server/nodus/routers/phones.py:947` (reboot_devices)
- `GET '/phone-reboot-schedule'` → `server/nodus/routers/phones.py:1026` (reboot_schedule)
- `PUT '/phone-reboot-schedule'` → `server/nodus/routers/phones.py:1031` (set_reboot_schedule)
- `POST '/devices/command'` → `server/nodus/routers/phones.py:1104` (device_command)
- `POST '/devices/import'` → `server/nodus/routers/phones.py:1233` (import_devices)
- `GET ''` → `server/nodus/routers/queue_reports.py:22` (get_report)
- `GET '/queues'` → `server/nodus/routers/queues.py:142` (list_queues)
- `POST '/queues'` → `server/nodus/routers/queues.py:149` (create_queue)
- `PUT '/queues/{qid}'` → `server/nodus/routers/queues.py:171` (update_queue)
- `DELETE '/queues/{qid}'` → `server/nodus/routers/queues.py:185` (delete_queue)
- `GET '/sounds'` → `server/nodus/routers/queues.py:275` (list_sounds)
- `POST '/sounds'` → `server/nodus/routers/queues.py:285` (upload_sound)
- `GET '/sounds/{sid}/audio'` → `server/nodus/routers/queues.py:327` (sound_audio)
- `DELETE '/sounds/{sid}'` → `server/nodus/routers/queues.py:336` (delete_sound)
- `GET '/ivr'` → `server/nodus/routers/queues.py:442` (list_ivr)
- `POST '/ivr'` → `server/nodus/routers/queues.py:447` (create_ivr)
- `PUT '/ivr/{mid}'` → `server/nodus/routers/queues.py:469` (update_ivr)
- `DELETE '/ivr/{mid}'` → `server/nodus/routers/queues.py:483` (delete_ivr)
- `GET ''` → `server/nodus/routers/rec_policy.py:51` (get_policy)
- `PUT ''` → `server/nodus/routers/rec_policy.py:56` (set_policy)
- `GET '/fields'` → `server/nodus/routers/reports.py:47` (fields)
- `POST '/run'` → `server/nodus/routers/reports.py:55` (run)
- `POST '/kpi'` → `server/nodus/routers/reports.py:60` (kpi)
- `POST '/export'` → `server/nodus/routers/reports.py:77` (export)
- `GET '/saved'` → `server/nodus/routers/reports.py:117` (saved)
- `POST '/saved'` → `server/nodus/routers/reports.py:127` (save)
- `PUT '/saved/{rid}'` → `server/nodus/routers/reports.py:143` (update)
- `DELETE '/saved/{rid}'` → `server/nodus/routers/reports.py:158` (delete)
- `GET '/outbound'` → `server/nodus/routers/reports.py:168` (outbound)
- `GET ''` → `server/nodus/routers/resources.py:17` (resources)
- `GET '/trunks'` → `server/nodus/routers/routing.py:149` (list_trunks)
- `POST '/trunks'` → `server/nodus/routers/routing.py:155` (create_trunk)
- `PUT '/trunks/{tid}'` → `server/nodus/routers/routing.py:178` (update_trunk)
- `DELETE '/trunks/{tid}'` → `server/nodus/routers/routing.py:213` (delete_trunk)
- `POST '/trunks/{tid}/check'` → `server/nodus/routers/routing.py:234` (check_trunk)
- `GET '/inbound-routes'` → `server/nodus/routers/routing.py:348` (list_inbound)
- `POST '/inbound-routes'` → `server/nodus/routers/routing.py:354` (create_inbound)
- `PUT '/inbound-routes-order'` → `server/nodus/routers/routing.py:378` (order_inbound)
- `PUT '/inbound-routes/{rid}'` → `server/nodus/routers/routing.py:398` (update_inbound)
- `DELETE '/inbound-routes/{rid}'` → `server/nodus/routers/routing.py:418` (delete_inbound)
- `GET '/outbound-routes'` → `server/nodus/routers/routing.py:513` (list_outbound)
- `POST '/outbound-routes'` → `server/nodus/routers/routing.py:519` (create_outbound)
- `PUT '/outbound-routes/{rid}'` → `server/nodus/routers/routing.py:549` (update_outbound)
- `DELETE '/outbound-routes/{rid}'` → `server/nodus/routers/routing.py:574` (delete_outbound)
- `GET '/routes/check-outbound'` → `server/nodus/routers/routing.py:594` (check_outbound)
- `GET '/routes/check-inbound'` → `server/nodus/routers/routing.py:603` (check_inbound)
- `GET '/search'` → `server/nodus/routers/search.py:17` (search)
- `GET '/bans'` → `server/nodus/routers/sipguard.py:28` (bans)
- `POST '/bans'` → `server/nodus/routers/sipguard.py:38` (add)
- `DELETE '/bans/{ban_id}'` → `server/nodus/routers/sipguard.py:58` (remove)
- `GET '/api/softphone/extensions'` → `server/nodus/routers/softphone.py:37` (extensions)
- `GET '/api/softphone/config'` → `server/nodus/routers/softphone.py:49` (config)
- `WEBSOCKET '/api/softphone/ws'` → `server/nodus/routers/softphone.py:80` (proxy)
- `GET '/info'` → `server/nodus/routers/system.py:133` (info)
- `GET '/update/kept/{part}'` → `server/nodus/routers/system.py:176` (kept_file)
- `GET '/log'` → `server/nodus/routers/system.py:193` (log)
- `PUT '/update/archive'` → `server/nodus/routers/system.py:201` (upload_update)
- `PUT '/update/signature'` → `server/nodus/routers/system.py:234` (upload_signature)
- `DELETE '/update/staged'` → `server/nodus/routers/system.py:243` (drop_update)
- `POST '/update/start'` → `server/nodus/routers/system.py:253` (start_update)
- `POST '/versions/refresh'` → `server/nodus/routers/system.py:279` (refresh_versions)
- `POST '/rollback'` → `server/nodus/routers/system.py:285` (rollback)
- `POST '/restore/stage'` → `server/nodus/routers/system.py:326` (stage_restore)
- `PUT '/restore/archive'` → `server/nodus/routers/system.py:339` (upload_restore)
- `DELETE '/restore/staged'` → `server/nodus/routers/system.py:348` (drop_restore)
- `POST '/restore/start'` → `server/nodus/routers/system.py:360` (start_restore)
- `GET ''` → `server/nodus/routers/tls.py:57` (state)
- `POST '/selfsigned'` → `server/nodus/routers/tls.py:74` (selfsigned)
- `POST '/csr'` → `server/nodus/routers/tls.py:82` (csr)
- `POST '/signed'` → `server/nodus/routers/tls.py:90` (signed)
- `POST '/upload'` → `server/nodus/routers/tls.py:98` (upload)
- `DELETE ''` → `server/nodus/routers/tls.py:106` (delete)
- `POST '/enable'` → `server/nodus/routers/tls.py:124` (enable)
- `POST '/disable'` → `server/nodus/routers/tls.py:134` (disable)
- `GET '/status'` → `server/nodus/routers/transcripts.py:21` (status)
- `GET ''` → `server/nodus/routers/transcripts.py:26` (items)
- `POST '/model'` → `server/nodus/routers/transcripts.py:37` (upload_model)
- `POST '/enable'` → `server/nodus/routers/transcripts.py:57` (enable)
- `POST '/disable'` → `server/nodus/routers/transcripts.py:65` (disable)
- `POST '/reload'` → `server/nodus/routers/transcripts.py:73` (reload)
- `GET '/log'` → `server/nodus/routers/transcripts.py:82` (worker_log)
- `POST '/{recording_id}/transcribe'` → `server/nodus/routers/transcripts.py:92` (transcribe_now)
- `POST '/{recording_id}/retry'` → `server/nodus/routers/transcripts.py:106` (retry)
- `GET '/users'` → `server/nodus/routers/users.py:88` (list_users)
- `POST '/users'` → `server/nodus/routers/users.py:94` (create_user)
- `PATCH '/users/{user_id}'` → `server/nodus/routers/users.py:124` (patch_user)
- `DELETE '/users/{user_id}'` → `server/nodus/routers/users.py:156` (delete_user)
- `POST '/users/{user_id}/reset-password'` → `server/nodus/routers/users.py:178` (reset_password)
- `POST '/users/{user_id}/unlock'` → `server/nodus/routers/users.py:196` (unlock)
- `POST '/users/{user_id}/reset-totp'` → `server/nodus/routers/users.py:206` (reset_totp)
- `GET '/permissions'` → `server/nodus/routers/users.py:218` (list_permissions)
- `GET '/roles'` → `server/nodus/routers/users.py:224` (list_roles)
- `PUT '/roles/{role_id}/permissions'` → `server/nodus/routers/users.py:239` (set_role_permissions)
- `GET '/boxes'` → `server/nodus/routers/voicemail.py:33` (boxes)
- `PUT '/boxes/{ext_id}'` → `server/nodus/routers/voicemail.py:77` (set_box)
- `GET '/messages'` → `server/nodus/routers/voicemail.py:104` (messages)
- `GET '/messages/{mid}/audio'` → `server/nodus/routers/voicemail.py:128` (audio)
- `POST '/messages/{mid}/unread'` → `server/nodus/routers/voicemail.py:140` (unread)
- `DELETE '/messages/{mid}'` → `server/nodus/routers/voicemail.py:148` (remove)
- `GET ''` → `server/nodus/routers/wallboard.py:19` (wallboard)
- `GET '/status'` → `server/nodus/routers/wizard.py:42` (status)
- `POST '/check'` → `server/nodus/routers/wizard.py:48` (check)
- `GET '/state'` → `server/nodus/routers/wizard.py:53` (state)
- `PUT '/settings'` → `server/nodus/routers/wizard.py:66` (put_settings)
- `POST '/ranges'` → `server/nodus/routers/wizard.py:75` (add_range)
- `DELETE '/ranges/{rid}'` → `server/nodus/routers/wizard.py:80` (drop_range)
- `POST '/extensions/preview'` → `server/nodus/routers/wizard.py:91` (preview)
- `POST '/extensions'` → `server/nodus/routers/wizard.py:106` (create_batch)
- `POST '/finish'` → `server/nodus/routers/wizard.py:142` (finish)
- `WEBSOCKET '/api/ws'` → `server/nodus/routers/ws.py:71` (live)

## Таблицы

- `roles` → `server/nodus/models/access.py:27` (Role)
- `permissions` → `server/nodus/models/access.py:35` (Permission)
- `role_permissions` → `server/nodus/models/access.py:42` (RolePermission)
- `users` → `server/nodus/models/access.py:52` (User)
- `user_totp` → `server/nodus/models/access.py:72` (UserTotp)
- `sessions` → `server/nodus/models/access.py:85` (Session)
- `audit_log` → `server/nodus/models/access.py:98` (AuditLog)
- `number_list_entries` → `server/nodus/models/antifraud.py:27` (NumberListEntry)
- `fraud_rules` → `server/nodus/models/antifraud.py:53` (FraudRule)
- `inbound_attempts` → `server/nodus/models/antifraud.py:71` (InboundAttempt)
- `fraud_events` → `server/nodus/models/antifraud.py:83` (FraudEvent)
- `fraud_complaints` → `server/nodus/models/antifraud.py:106` (FraudComplaint)
- `numberplan_ranges` → `server/nodus/models/antifraud.py:120` (NumberplanRange)
- `api_tokens` → `server/nodus/models/apitokens.py:24` (ApiToken)
- `ring_groups` → `server/nodus/models/callflow.py:25` (RingGroup)
- `ring_group_members` → `server/nodus/models/callflow.py:46` (RingGroupMember)
- `schedules` → `server/nodus/models/callflow.py:59` (Schedule)
- `schedule_holidays` → `server/nodus/models/callflow.py:84` (ScheduleHoliday)
- `conference_rooms` → `server/nodus/models/callflow.py:95` (ConferenceRoom)
- `conference_moderators` → `server/nodus/models/callflow.py:111` (ConferenceModerator)
- `conference_groups` → `server/nodus/models/callflow.py:125` (ConferenceGroup)
- `conference_group_members` → `server/nodus/models/callflow.py:134` (ConferenceGroupMember)
- `cdr` → `server/nodus/models/calls.py:29` (Cdr)
- `recordings` → `server/nodus/models/calls.py:77` (Recording)
- `recording_access_log` → `server/nodus/models/calls.py:102` (RecordingAccessLog)
- `recording_targets` → `server/nodus/models/calls.py:122` (RecordingTarget)
- `events` → `server/nodus/models/events.py:29` (Event)
- `notification_channels` → `server/nodus/models/events.py:61` (NotificationChannel)
- `call_forwards` → `server/nodus/models/forwarding.py:24` (CallForward)
- `number_ranges` → `server/nodus/models/numbering.py:27` (NumberRange)
- `extensions` → `server/nodus/models/numbering.py:42` (Extension)
- `groups` → `server/nodus/models/numbering.py:67` (Group)
- `extension_groups` → `server/nodus/models/numbering.py:85` (ExtensionGroup)
- `extension_secrets` → `server/nodus/models/numbering.py:95` (ExtensionSecret)
- `dial_directions` → `server/nodus/models/numbering.py:107` (DialDirection)
- `dial_profiles` → `server/nodus/models/numbering.py:122` (DialProfile)
- `dial_rules` → `server/nodus/models/numbering.py:136` (DialRule)
- `page_jobs` → `server/nodus/models/paging.py:26` (PageJob)
- `alert_scenarios` → `server/nodus/models/paging.py:69` (AlertScenario)
- `page_items` → `server/nodus/models/paging.py:97` (PageItem)
- `dispatch_favorites` → `server/nodus/models/paging.py:115` (DispatchFavorite)
- `phone_models` → `server/nodus/models/phones.py:26` (PhoneModel)
- `key_templates` → `server/nodus/models/phones.py:52` (KeyTemplate)
- `key_template_items` → `server/nodus/models/phones.py:62` (KeyTemplateItem)
- `phone_profiles` → `server/nodus/models/phones.py:78` (PhoneProfile)
- `devices` → `server/nodus/models/phones.py:91` (Device)
- `device_keys` → `server/nodus/models/phones.py:130` (DeviceKey)
- `directory_entries` → `server/nodus/models/phones.py:146` (DirectoryEntry)
- `ps_endpoints` → `server/nodus/models/pjsip.py:18` (PsEndpoint)
- `ps_aors` → `server/nodus/models/pjsip.py:59` (PsAor)
- `ps_auths` → `server/nodus/models/pjsip.py:73` (PsAuth)
- `ps_endpoint_id_ips` → `server/nodus/models/pjsip.py:84` (PsEndpointIdIp)
- `ps_registrations` → `server/nodus/models/pjsip.py:93` (PsRegistration)
- `ps_contacts` → `server/nodus/models/pjsip.py:109` (PsContact)
- `queues` → `server/nodus/models/pjsip.py:132` (AstQueue)
- `queue_members` → `server/nodus/models/pjsip.py:151` (AstQueueMember)
- `queue_log` → `server/nodus/models/queuelog.py:28` (QueueLog)
- `call_webhooks` → `server/nodus/models/queuelog.py:45` (CallWebhook)
- `webhook_outbox` → `server/nodus/models/queuelog.py:59` (WebhookOutbox)
- `sip_bans` → `server/nodus/models/queuelog.py:75` (SipBan)
- `transcripts` → `server/nodus/models/queuelog.py:93` (Transcript)
- `resource_samples` → `server/nodus/models/queuelog.py:112` (ResourceSample)
- `phone_seen` → `server/nodus/models/queuelog.py:125` (PhoneSeen)
- `firewall_nets` → `server/nodus/models/queuelog.py:137` (FirewallNet)
- `call_queues` → `server/nodus/models/queues.py:24` (CallQueue)
- `call_queue_members` → `server/nodus/models/queues.py:58` (CallQueueMember)
- `ivr_menus` → `server/nodus/models/queues.py:71` (IvrMenu)
- `ivr_options` → `server/nodus/models/queues.py:97` (IvrOption)
- `sound_files` → `server/nodus/models/queues.py:114` (SoundFile)
- `moh_tracks` → `server/nodus/models/queues.py:126` (MohTrack)
- `saved_reports` → `server/nodus/models/reports.py:14` (SavedReport)
- `trunks` → `server/nodus/models/routing.py:25` (Trunk)
- `inbound_routes` → `server/nodus/models/routing.py:52` (InboundRoute)
- `outbound_routes` → `server/nodus/models/routing.py:91` (OutboundRoute)
- `nodes` → `server/nodus/models/system.py:26` (Node)
- `settings` → `server/nodus/models/system.py:37` (Setting)
- `brand_logo` → `server/nodus/models/system.py:47` (BrandLogo)
- `update_history` → `server/nodus/models/system.py:57` (UpdateHistory)
- `install_info` → `server/nodus/models/system.py:70` (InstallInfo)
- `node_alerts` → `server/nodus/models/system.py:87` (NodeAlert)
- `station_secrets` → `server/nodus/models/system.py:99` (StationSecret)
- `tls_certificate` → `server/nodus/models/system.py:108` (TlsCertificate)
- `voicemail_boxes` → `server/nodus/models/voicemail.py:13` (VoicemailBox)
- `voicemail_messages` → `server/nodus/models/voicemail.py:28` (VoicemailMessage)
