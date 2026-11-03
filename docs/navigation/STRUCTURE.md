# Структура версии 0066

Кеши, navigation и генерируемые сборки исключены; бинарные пакеты и web/dist сгруппированы.

```text
NodusPBX/
├── .gitignore
├── AGENTS.md
├── CLAUDE.md
├── Makefile
├── README.md
├── STATE.md
├── alembic.ini
├── deploy/
│   ├── ast-build.sh
│   ├── ast-verify-sig.sh
│   ├── ast_conftrial.py
│   ├── asterisk/
│   │   ├── confbridge.conf.tpl
│   │   ├── extconfig.conf.tpl
│   │   ├── extensions.conf.tpl
│   │   ├── http.conf.tpl
│   │   ├── manager.conf.tpl
│   │   ├── modules.conf.tpl
│   │   ├── musiconhold.conf.tpl
│   │   ├── odbc.ini.tpl
│   │   ├── pjsip.conf.tpl
│   │   ├── res_odbc.conf.tpl
│   │   ├── sorcery.conf.tpl
│   │   ├── tcp.tpl
│   │   └── tls.tpl
│   ├── asterisk-common.sh
│   ├── asterisk-setup.sh
│   ├── asterisk-versions.json
│   ├── build-asterisk.sh
│   ├── ha/
│   │   └── keepalived.conf.tpl
│   ├── install.sh
│   ├── lib.sh
│   ├── nodus-agi.service
│   ├── nodus-apply.path
│   ├── nodus-apply.service
│   ├── nodus-ast-boot.service
│   ├── nodus-cli
│   ├── nodus-cores.path
│   ├── nodus-cores.service
│   ├── nodus-fw.service
│   ├── nodus-ha
│   ├── nodus-ha-boot.service
│   ├── nodus-ha-handover.service
│   ├── nodus-net-guard.service
│   ├── nodus.service
│   ├── peer-gate.sh
│   ├── postgresql-ha-boot.conf
│   ├── restore.sh
│   ├── root-helper.sh
│   └── update.sh
├── docs/
│   ├── ANTIFRAUD.md
│   ├── API.md
│   ├── APPLY.md
│   ├── ARCHIVE.md
│   ├── BACKLOG-YEASTAR.md
│   ├── BACKUP.md
│   ├── CERTS.md
│   ├── CONFERENCES.md
│   ├── EVENTS.md
│   ├── HA.md
│   ├── MAINTENANCE.md
│   ├── MEDIA.md
│   ├── MONITORING.md
│   ├── NO-COMMANDS.md
│   ├── OS.md
│   ├── PHONE-WORKSPACE.md
│   ├── PROVISIONING.md
│   ├── RECORDING.md
│   ├── SIP.md
│   ├── SOFTPHONE.md
│   ├── SOUNDS.md
│   ├── SOURCES.md
│   ├── SPEC.md
│   ├── UPDATE.md
│   ├── WEBHOOKS.md
│   └── WIZARD.md
├── migrations/
│   ├── .gitkeep
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
│       ├── 0001_core_schema.py
│       ├── 0002_seed_and_audit_guard.py
│       ├── 0003_auth.py
│       ├── 0004_numbering.py
│       ├── 0005_station_name.py
│       ├── 0006_phones_directory.py
│       ├── 0007_trunks_routes.py
│       ├── 0008_antifraud.py
│       ├── 0009_callflow.py
│       ├── 0010_pjsip.py
│       ├── 0011_calls.py
│       ├── 0012_prov_url.py
│       ├── 0013_queues.py
│       ├── 0014_paging.py
│       ├── 0015_reports.py
│       ├── 0016_recsync.py
│       ├── 0017_backups.py
│       ├── 0018_events.py
│       ├── 0019_archive.py
│       ├── 0020_api_tokens.py
│       ├── 0021_grandstream.py
│       ├── 0022_network.py
│       ├── 0023_disk.py
│       ├── 0024_recording_policy.py
│       ├── 0025_media.py
│       ├── 0026_conference_ext.py
│       ├── 0027_sip_settings.py
│       ├── 0028_transfer_callerid.py
│       ├── 0029_maintenance.py
│       ├── 0030_wizard.py
│       ├── 0031_system_update.py
│       ├── 0032_secrets_tls.py
│       ├── 0033_os_settings.py
│       ├── 0034_queue_members_reason_paused.py
│       ├── 0035_numberplan_rules.py
│       ├── 0036_idle_backup_schedule_confop.py
│       ├── 0037_user_soft_delete.py
│       ├── 0038_recordings_delete.py
│       ├── 0039_device_modules.py
│       ├── 0040_call_forwards.py
│       ├── 0041_sound_language.py
│       ├── 0042_dispatcher_permission.py
│       ├── 0043_webrtc.py
│       ├── 0044_cdr_forwarded.py
│       ├── 0045_alerts.py
│       ├── 0046_voicemail.py
│       ├── 0047_queue_reports_webhooks.py
│       ├── 0048_call_quality.py
│       ├── 0049_sipguard.py
│       ├── 0050_transcripts.py
│       ├── 0051_resources.py
│       ├── 0052_ldap.py
│       ├── 0053_directory_status.py
│       ├── 0054_firewall.py
│       ├── 0055_transcribe_manual.py
│       ├── 0056_phone_seen.py
│       ├── 0057_syslog_logins_boot.py
│       ├── 0058_message_packs.py
│       ├── 0059_moh_pack_tracks.py
│       ├── 0060_caller_name_pai.py
│       ├── 0061_asterisk_gpg.py
│       ├── 0062_antifraud_outbound.py
│       ├── 0063_dispatch_favorites.py
│       ├── 0064_phone_reboot_schedule.py
│       ├── 0065_brand_logo.py
│       └── 0066_phone_workspace.py
├── scripts/
│   ├── check_dups.py
│   ├── check_offline.py
│   └── check_tips.py
├── server/
│   ├── nodus/
│   │   ├── __init__.py
│   │   ├── agi_server.py
│   │   ├── alert_service.py
│   │   ├── ami.py
│   │   ├── antifraud_service.py
│   │   ├── apply_service.py
│   │   ├── archive_service.py
│   │   ├── ast_switch.py
│   │   ├── asterisk_sync.py
│   │   ├── asterisk_versions.py
│   │   ├── audit.py
│   │   ├── auth_service.py
│   │   ├── backup_service.py
│   │   ├── callflow_service.py
│   │   ├── callplan.py
│   │   ├── cdr_review.py
│   │   ├── cdr_service.py
│   │   ├── cli.py
│   │   ├── clock.py
│   │   ├── conference_service.py
│   │   ├── config_service.py
│   │   ├── cores_apply.py
│   │   ├── cores_service.py
│   │   ├── countries.py
│   │   ├── csvsafe.py
│   │   ├── db.py
│   │   ├── dbsetup.py
│   │   ├── deps.py
│   │   ├── diag_service.py
│   │   ├── disk_service.py
│   │   ├── dispatch_service.py
│   │   ├── events_service.py
│   │   ├── firewall_service.py
│   │   ├── forward_service.py
│   │   ├── fw_apply.py
│   │   ├── ha.py
│   │   ├── ha_params.py
│   │   ├── health_service.py
│   │   ├── hints_service.py
│   │   ├── join_package.py
│   │   ├── ldap_service.py
│   │   ├── logwatch.py
│   │   ├── main.py
│   │   ├── maintenance_service.py
│   │   ├── media_service.py
│   │   ├── metrics_service.py
│   │   ├── models/
│   │   │   ├── __init__.py
│   │   │   ├── access.py
│   │   │   ├── antifraud.py
│   │   │   ├── apitokens.py
│   │   │   ├── callflow.py
│   │   │   ├── calls.py
│   │   │   ├── events.py
│   │   │   ├── forwarding.py
│   │   │   ├── numbering.py
│   │   │   ├── paging.py
│   │   │   ├── phones.py
│   │   │   ├── pjsip.py
│   │   │   ├── queuelog.py
│   │   │   ├── queues.py
│   │   │   ├── reports.py
│   │   │   ├── routing.py
│   │   │   ├── system.py
│   │   │   └── voicemail.py
│   │   ├── mount_params.py
│   │   ├── netscan_service.py
│   │   ├── notify_service.py
│   │   ├── numbering_service.py
│   │   ├── numberplan.py
│   │   ├── onec_service.py
│   │   ├── os_apply.py
│   │   ├── os_service.py
│   │   ├── outbound_stats.py
│   │   ├── paging_service.py
│   │   ├── paths.py
│   │   ├── peer_channel.py
│   │   ├── phone_catalog.py
│   │   ├── phone_profiles.py
│   │   ├── provisioning.py
│   │   ├── provisioning_grandstream.py
│   │   ├── quality_service.py
│   │   ├── queue_report_service.py
│   │   ├── reboot_service.py
│   │   ├── recording_policy.py
│   │   ├── recsync.py
│   │   ├── release.py
│   │   ├── report_service.py
│   │   ├── resource_service.py
│   │   ├── routers/
│   │   │   ├── __init__.py
│   │   │   ├── admin.py
│   │   │   ├── alerts.py
│   │   │   ├── antifraud.py
│   │   │   ├── apitokens.py
│   │   │   ├── apply.py
│   │   │   ├── archive.py
│   │   │   ├── auth.py
│   │   │   ├── backups.py
│   │   │   ├── branding.py
│   │   │   ├── call_webhooks.py
│   │   │   ├── callflow.py
│   │   │   ├── calls.py
│   │   │   ├── conference.py
│   │   │   ├── config.py
│   │   │   ├── diag.py
│   │   │   ├── directory.py
│   │   │   ├── disk.py
│   │   │   ├── dispatch.py
│   │   │   ├── events.py
│   │   │   ├── extensions.py
│   │   │   ├── firewall.py
│   │   │   ├── firmware.py
│   │   │   ├── forwarding.py
│   │   │   ├── ha_setup.py
│   │   │   ├── ldap.py
│   │   │   ├── maintenance.py
│   │   │   ├── media.py
│   │   │   ├── metrics.py
│   │   │   ├── monitor.py
│   │   │   ├── netscan.py
│   │   │   ├── nodes.py
│   │   │   ├── numbering.py
│   │   │   ├── onec.py
│   │   │   ├── os_settings.py
│   │   │   ├── paging.py
│   │   │   ├── phone_workspace.py
│   │   │   ├── phones.py
│   │   │   ├── queue_reports.py
│   │   │   ├── queues.py
│   │   │   ├── rec_policy.py
│   │   │   ├── reports.py
│   │   │   ├── resources.py
│   │   │   ├── routing.py
│   │   │   ├── search.py
│   │   │   ├── sipguard.py
│   │   │   ├── softphone.py
│   │   │   ├── system.py
│   │   │   ├── tls.py
│   │   │   ├── transcripts.py
│   │   │   ├── users.py
│   │   │   ├── voicemail.py
│   │   │   ├── wallboard.py
│   │   │   ├── wizard.py
│   │   │   └── ws.py
│   │   ├── routing_service.py
│   │   ├── secrets_store.py
│   │   ├── security.py
│   │   ├── settings_store.py
│   │   ├── sipguard_service.py
│   │   ├── sound_pack.py
│   │   ├── spy_service.py
│   │   ├── stale_calls.py
│   │   ├── station.py
│   │   ├── stationtime.py
│   │   ├── support_report.py
│   │   ├── syslog_service.py
│   │   ├── throttle.py
│   │   ├── timezones.json
│   │   ├── tls_service.py
│   │   ├── transcribe_service.py
│   │   ├── trunk_probe.py
│   │   ├── upload.py
│   │   ├── voicemail_service.py
│   │   ├── webhook_service.py
│   │   └── wizard_service.py
│   ├── pyproject.toml
│   └── tests/
│       ├── __init__.py
│       ├── conftest.py
│       ├── helpers.py
│       ├── sipua.py
│       ├── test_admin.py
│       ├── test_agi_server.py
│       ├── test_alerts.py
│       ├── test_antifraud.py
│       ├── test_apitokens.py
│       ├── test_apply.py
│       ├── test_archive.py
│       ├── test_archive_mount.py
│       ├── test_ast_switch.py
│       ├── test_asterisk_sync.py
│       ├── test_asterisk_versions.py
│       ├── test_auth.py
│       ├── test_backups.py
│       ├── test_branding.py
│       ├── test_callflow.py
│       ├── test_callplan.py
│       ├── test_calls.py
│       ├── test_cli.py
│       ├── test_conference.py
│       ├── test_config_export.py
│       ├── test_cores.py
│       ├── test_countries.py
│       ├── test_dbsetup.py
│       ├── test_diag.py
│       ├── test_disk.py
│       ├── test_dispatch.py
│       ├── test_events.py
│       ├── test_firewall.py
│       ├── test_firmware.py
│       ├── test_forwarding.py
│       ├── test_grandstream.py
│       ├── test_ha.py
│       ├── test_ha_setup.py
│       ├── test_hardening.py
│       ├── test_health.py
│       ├── test_hints.py
│       ├── test_ldap.py
│       ├── test_live_asterisk.py
│       ├── test_live_ha.py
│       ├── test_logwatch.py
│       ├── test_maintenance.py
│       ├── test_media.py
│       ├── test_monitor.py
│       ├── test_netscan.py
│       ├── test_network.py
│       ├── test_numbering.py
│       ├── test_numberplan.py
│       ├── test_onec.py
│       ├── test_os_apply.py
│       ├── test_os_settings.py
│       ├── test_outbound_stats.py
│       ├── test_paging.py
│       ├── test_paths.py
│       ├── test_peer_channel.py
│       ├── test_phone_catalog.py
│       ├── test_phone_workspace.py
│       ├── test_phones.py
│       ├── test_quality_metrics.py
│       ├── test_queue_reports.py
│       ├── test_queues.py
│       ├── test_rec_policy.py
│       ├── test_recsync.py
│       ├── test_release.py
│       ├── test_reports.py
│       ├── test_resources.py
│       ├── test_root_helper.py
│       ├── test_routing.py
│       ├── test_schema.py
│       ├── test_settings.py
│       ├── test_sip_settings.py
│       ├── test_sipguard.py
│       ├── test_softphone.py
│       ├── test_sound_pack.py
│       ├── test_spy.py
│       ├── test_stale_calls.py
│       ├── test_support_report.py
│       ├── test_system.py
│       ├── test_tls.py
│       ├── test_transcribe.py
│       ├── test_users.py
│       ├── test_vm_fixes.py
│       ├── test_voicemail.py
│       ├── test_web_mount.py
│       └── test_wizard.py
├── tests_e2e/
│   ├── e2e.py
│   ├── phone_workspace.py
│   ├── run_e2e.py
│   └── test_deploy.sh
└── web/
    ├── index.html
    ├── package-lock.json
    ├── package.json
    ├── public/
    │   └── favicon.svg
    ├── src/
    │   ├── App.vue
    │   ├── api.ts
    │   ├── archive.test.ts
    │   ├── branding.test.ts
    │   ├── branding.ts
    │   ├── cdrReview.test.ts
    │   ├── certs.test.ts
    │   ├── components/
    │   │   ├── ApplyBar.vue
    │   │   ├── AsteriskPairPanel.vue
    │   │   ├── AsteriskVersionsPanel.vue
    │   │   ├── AuthCard.vue
    │   │   ├── Brand.vue
    │   │   ├── BrandingPanel.vue
    │   │   ├── ChangeBar.vue
    │   │   ├── CoresPanel.vue
    │   │   ├── FirewallBar.vue
    │   │   ├── GlobalSearch.vue
    │   │   ├── HaSetup.vue
    │   │   ├── IdleLogout.vue
    │   │   ├── JobProgress.vue
    │   │   ├── KeysEditor.vue
    │   │   ├── NetChangeBar.vue
    │   │   ├── PhoneAssignment.vue
    │   │   ├── PhoneCard.vue
    │   │   ├── PhoneConnect.vue
    │   │   ├── PhoneControl.vue
    │   │   ├── PhoneIp.vue
    │   │   ├── PhoneParams.vue
    │   │   ├── RebootSchedule.vue
    │   │   ├── ScanDialog.vue
    │   │   ├── SettingsForm.vue
    │   │   ├── StationCard.vue
    │   │   ├── StationDot.vue
    │   │   ├── SyslogPanel.vue
    │   │   ├── TimezonePicker.vue
    │   │   ├── TotpPanel.vue
    │   │   └── TranscribeButton.vue
    │   ├── diag.test.ts
    │   ├── env.d.ts
    │   ├── format.ts
    │   ├── ha.test.ts
    │   ├── idle.test.ts
    │   ├── jobProgress.test.ts
    │   ├── keyGrid.test.ts
    │   ├── keyGrid.ts
    │   ├── keysEditor.test.ts
    │   ├── labels.ts
    │   ├── layoutCss.test.ts
    │   ├── login.test.ts
    │   ├── main.ts
    │   ├── media.test.ts
    │   ├── numberplan.test.ts
    │   ├── os.test.ts
    │   ├── pairAsterisk.test.ts
    │   ├── pairAsterisk.ts
    │   ├── phoneCommands.ts
    │   ├── phoneControl.test.ts
    │   ├── phoneIp.test.ts
    │   ├── phoneIp.ts
    │   ├── phoneWorkspace.test.ts
    │   ├── phoneWorkspace.ts
    │   ├── phones.test.ts
    │   ├── rebootSchedule.test.ts
    │   ├── scan.test.ts
    │   ├── session.test.ts
    │   ├── session.ts
    │   ├── settingsFields.test.ts
    │   ├── settingsFields.ts
    │   ├── setup.test.ts
    │   ├── softphone.test.ts
    │   ├── softphone.ts
    │   ├── stationStatus.test.ts
    │   ├── stationStatus.ts
    │   ├── style.css
    │   ├── system.ts
    │   ├── tableCards.test.ts
    │   ├── tableCards.ts
    │   ├── timezones.test.ts
    │   ├── timezones.ts
    │   ├── update.test.ts
    │   ├── uploadCheck.test.ts
    │   ├── uploadCheck.ts
    │   └── views/
    │       ├── AlertView.vue
    │       ├── AntifraudView.vue
    │       ├── ApiTokensTab.vue
    │       ├── AsteriskTab.vue
    │       ├── AuditTab.vue
    │       ├── BackupsView.vue
    │       ├── CallWebhooksTab.vue
    │       ├── CallflowView.vue
    │       ├── CallsView.vue
    │       ├── CertsTab.vue
    │       ├── ChangePasswordView.vue
    │       ├── CheckTab.vue
    │       ├── ConferenceOperatorView.vue
    │       ├── ConferencesView.vue
    │       ├── ConfigTab.vue
    │       ├── DevicesView.vue
    │       ├── DirectoryView.vue
    │       ├── DispatchView.vue
    │       ├── EnrollView.vue
    │       ├── EventsView.vue
    │       ├── ExtensionsTab.vue
    │       ├── ExtensionsView.vue
    │       ├── FirewallTab.vue
    │       ├── FirmwareView.vue
    │       ├── ForwardingView.vue
    │       ├── GroupsTab.vue
    │       ├── InboundTab.vue
    │       ├── IvrTab.vue
    │       ├── KeyTemplatesView.vue
    │       ├── LdapPanel.vue
    │       ├── LevelsTab.vue
    │       ├── ListsView.vue
    │       ├── LoginView.vue
    │       ├── MaintenanceView.vue
    │       ├── MediaTab.vue
    │       ├── ModelsView.vue
    │       ├── MonitorView.vue
    │       ├── MonitoringTab.vue
    │       ├── NetSecView.vue
    │       ├── NodesView.vue
    │       ├── NumberingView.vue
    │       ├── NumberplanTab.vue
    │       ├── OnecPanel.vue
    │       ├── OsTab.vue
    │       ├── OutboundStatsView.vue
    │       ├── OutboundTab.vue
    │       ├── PagingView.vue
    │       ├── PhoneProfilesView.vue
    │       ├── PhonesView.vue
    │       ├── PolicyTab.vue
    │       ├── QualityView.vue
    │       ├── QueueReportsView.vue
    │       ├── QueuesTab.vue
    │       ├── RangesTab.vue
    │       ├── RecordingsView.vue
    │       ├── ReportsView.vue
    │       ├── ResourcesTab.vue
    │       ├── RingGroupsTab.vue
    │       ├── RolesTab.vue
    │       ├── RouteCheck.vue
    │       ├── RoutingView.vue
    │       ├── SchedulesTab.vue
    │       ├── ServicesTab.vue
    │       ├── SettingsView.vue
    │       ├── SetupView.vue
    │       ├── Shell.vue
    │       ├── SipGuardTab.vue
    │       ├── SoftphonePanel.vue
    │       ├── SoundPackTab.vue
    │       ├── SoundsTab.vue
    │       ├── SoundsView.vue
    │       ├── TranscriptsView.vue
    │       ├── TrunksTab.vue
    │       ├── UpdateTab.vue
    │       ├── UsersTab.vue
    │       ├── UsersView.vue
    │       ├── VoicemailView.vue
    │       └── WallboardView.vue
    ├── tsconfig.json
    └── vite.config.ts
```

Дополнительно: deploy/wheels — полный кеш зависимостей; web/dist — готовый веб; docs/navigation — карта, память и протоколы.
