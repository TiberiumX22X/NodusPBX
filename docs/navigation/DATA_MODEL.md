# Карта данных

Декларации ORM __tablename__; ограничения, поля и связи смотреть в модели. PJSIP, views и объекты SQL могут создаваться отдельно миграциями.

| Таблица | Модель:строка |
|---|---|
| `roles` | `server/nodus/models/access.py:28` |
| `permissions` | `server/nodus/models/access.py:36` |
| `role_permissions` | `server/nodus/models/access.py:43` |
| `users` | `server/nodus/models/access.py:53` |
| `user_totp` | `server/nodus/models/access.py:75` |
| `sessions` | `server/nodus/models/access.py:86` |
| `password_recovery` | `server/nodus/models/access.py:101` |
| `audit_log` | `server/nodus/models/access.py:115` |
| `number_list_entries` | `server/nodus/models/antifraud.py:30` |
| `fraud_rules` | `server/nodus/models/antifraud.py:56` |
| `inbound_attempts` | `server/nodus/models/antifraud.py:74` |
| `fraud_events` | `server/nodus/models/antifraud.py:84` |
| `fraud_complaints` | `server/nodus/models/antifraud.py:109` |
| `numberplan_ranges` | `server/nodus/models/antifraud.py:123` |
| `api_tokens` | `server/nodus/models/apitokens.py:25` |
| `ring_groups` | `server/nodus/models/callflow.py:28` |
| `ring_group_members` | `server/nodus/models/callflow.py:47` |
| `schedules` | `server/nodus/models/callflow.py:62` |
| `schedule_holidays` | `server/nodus/models/callflow.py:85` |
| `conference_rooms` | `server/nodus/models/callflow.py:96` |
| `conference_moderators` | `server/nodus/models/callflow.py:114` |
| `conference_groups` | `server/nodus/models/callflow.py:128` |
| `conference_group_members` | `server/nodus/models/callflow.py:135` |
| `cdr` | `server/nodus/models/calls.py:32` |
| `recordings` | `server/nodus/models/calls.py:78` |
| `recording_access_log` | `server/nodus/models/calls.py:105` |
| `recording_targets` | `server/nodus/models/calls.py:125` |
| `conference_templates` | `server/nodus/models/conferences.py:13` |
| `conference_schedules` | `server/nodus/models/conferences.py:23` |
| `conference_runs` | `server/nodus/models/conferences.py:36` |
| `conference_legs` | `server/nodus/models/conferences.py:51` |
| `events` | `server/nodus/models/events.py:32` |
| `notification_channels` | `server/nodus/models/events.py:66` |
| `call_forwards` | `server/nodus/models/forwarding.py:28` |
| `number_ranges` | `server/nodus/models/numbering.py:28` |
| `extensions` | `server/nodus/models/numbering.py:43` |
| `groups` | `server/nodus/models/numbering.py:68` |
| `extension_groups` | `server/nodus/models/numbering.py:86` |
| `extension_secrets` | `server/nodus/models/numbering.py:98` |
| `dial_directions` | `server/nodus/models/numbering.py:110` |
| `dial_profiles` | `server/nodus/models/numbering.py:125` |
| `dial_rules` | `server/nodus/models/numbering.py:142` |
| `page_jobs` | `server/nodus/models/paging.py:27` |
| `alert_scenarios` | `server/nodus/models/paging.py:72` |
| `page_items` | `server/nodus/models/paging.py:98` |
| `dispatch_favorites` | `server/nodus/models/paging.py:118` |
| `phone_models` | `server/nodus/models/phones.py:29` |
| `key_templates` | `server/nodus/models/phones.py:63` |
| `key_template_items` | `server/nodus/models/phones.py:71` |
| `phone_profiles` | `server/nodus/models/phones.py:89` |
| `devices` | `server/nodus/models/phones.py:102` |
| `device_keys` | `server/nodus/models/phones.py:141` |
| `directory_entries` | `server/nodus/models/phones.py:157` |
| `ps_endpoints` | `server/nodus/models/pjsip.py:19` |
| `ps_aors` | `server/nodus/models/pjsip.py:60` |
| `ps_auths` | `server/nodus/models/pjsip.py:74` |
| `ps_endpoint_id_ips` | `server/nodus/models/pjsip.py:85` |
| `ps_registrations` | `server/nodus/models/pjsip.py:94` |
| `ps_contacts` | `server/nodus/models/pjsip.py:112` |
| `queues` | `server/nodus/models/pjsip.py:135` |
| `queue_members` | `server/nodus/models/pjsip.py:167` |
| `queue_log` | `server/nodus/models/queuelog.py:29` |
| `call_webhooks` | `server/nodus/models/queuelog.py:46` |
| `webhook_outbox` | `server/nodus/models/queuelog.py:60` |
| `sip_bans` | `server/nodus/models/queuelog.py:78` |
| `transcripts` | `server/nodus/models/queuelog.py:96` |
| `resource_samples` | `server/nodus/models/queuelog.py:115` |
| `phone_seen` | `server/nodus/models/queuelog.py:128` |
| `firewall_nets` | `server/nodus/models/queuelog.py:140` |
| `call_queues` | `server/nodus/models/queues.py:27` |
| `call_queue_members` | `server/nodus/models/queues.py:59` |
| `ivr_menus` | `server/nodus/models/queues.py:74` |
| `ivr_options` | `server/nodus/models/queues.py:98` |
| `sound_files` | `server/nodus/models/queues.py:117` |
| `moh_tracks` | `server/nodus/models/queues.py:129` |
| `saved_reports` | `server/nodus/models/reports.py:15` |
| `trunks` | `server/nodus/models/routing.py:28` |
| `inbound_routes` | `server/nodus/models/routing.py:55` |
| `outbound_routes` | `server/nodus/models/routing.py:94` |
| `nodes` | `server/nodus/models/system.py:27` |
| `settings` | `server/nodus/models/system.py:40` |
| `brand_logo` | `server/nodus/models/system.py:50` |
| `update_history` | `server/nodus/models/system.py:58` |
| `install_info` | `server/nodus/models/system.py:73` |
| `node_alerts` | `server/nodus/models/system.py:90` |
| `station_secrets` | `server/nodus/models/system.py:102` |
| `tls_certificate` | `server/nodus/models/system.py:112` |
| `voicemail_boxes` | `server/nodus/models/voicemail.py:14` |
| `voicemail_messages` | `server/nodus/models/voicemail.py:29` |

## Миграции

- `migrations/versions/0001_core_schema.py`
- `migrations/versions/0002_seed_and_audit_guard.py`
- `migrations/versions/0003_auth.py`
- `migrations/versions/0004_numbering.py`
- `migrations/versions/0005_station_name.py`
- `migrations/versions/0006_phones_directory.py`
- `migrations/versions/0007_trunks_routes.py`
- `migrations/versions/0008_antifraud.py`
- `migrations/versions/0009_callflow.py`
- `migrations/versions/0010_pjsip.py`
- `migrations/versions/0011_calls.py`
- `migrations/versions/0012_prov_url.py`
- `migrations/versions/0013_queues.py`
- `migrations/versions/0014_paging.py`
- `migrations/versions/0015_reports.py`
- `migrations/versions/0016_recsync.py`
- `migrations/versions/0017_backups.py`
- `migrations/versions/0018_events.py`
- `migrations/versions/0019_archive.py`
- `migrations/versions/0020_api_tokens.py`
- `migrations/versions/0021_grandstream.py`
- `migrations/versions/0022_network.py`
- `migrations/versions/0023_disk.py`
- `migrations/versions/0024_recording_policy.py`
- `migrations/versions/0025_media.py`
- `migrations/versions/0026_conference_ext.py`
- `migrations/versions/0027_sip_settings.py`
- `migrations/versions/0028_transfer_callerid.py`
- `migrations/versions/0029_maintenance.py`
- `migrations/versions/0030_wizard.py`
- `migrations/versions/0031_system_update.py`
- `migrations/versions/0032_secrets_tls.py`
- `migrations/versions/0033_os_settings.py`
- `migrations/versions/0034_queue_members_reason_paused.py`
- `migrations/versions/0035_numberplan_rules.py`
- `migrations/versions/0036_idle_backup_schedule_confop.py`
- `migrations/versions/0037_user_soft_delete.py`
- `migrations/versions/0038_recordings_delete.py`
- `migrations/versions/0039_device_modules.py`
- `migrations/versions/0040_call_forwards.py`
- `migrations/versions/0041_sound_language.py`
- `migrations/versions/0042_dispatcher_permission.py`
- `migrations/versions/0043_webrtc.py`
- `migrations/versions/0044_cdr_forwarded.py`
- `migrations/versions/0045_alerts.py`
- `migrations/versions/0046_voicemail.py`
- `migrations/versions/0047_queue_reports_webhooks.py`
- `migrations/versions/0048_call_quality.py`
- `migrations/versions/0049_sipguard.py`
- `migrations/versions/0050_transcripts.py`
- `migrations/versions/0051_resources.py`
- `migrations/versions/0052_ldap.py`
- `migrations/versions/0053_directory_status.py`
- `migrations/versions/0054_firewall.py`
- `migrations/versions/0055_transcribe_manual.py`
- `migrations/versions/0056_phone_seen.py`
- `migrations/versions/0057_syslog_logins_boot.py`
- `migrations/versions/0058_message_packs.py`
- `migrations/versions/0059_moh_pack_tracks.py`
- `migrations/versions/0060_caller_name_pai.py`
- `migrations/versions/0061_asterisk_gpg.py`
- `migrations/versions/0062_antifraud_outbound.py`
- `migrations/versions/0063_dispatch_favorites.py`
- `migrations/versions/0064_phone_reboot_schedule.py`
- `migrations/versions/0065_brand_logo.py`
- `migrations/versions/0066_phone_workspace.py`
- `migrations/versions/0067_event_suppression.py`
- `migrations/versions/0068_http_provisioning.py`
- `migrations/versions/0069_password_recovery.py`
- `migrations/versions/0070_conference_planner.py`
- `migrations/versions/0071_conference_start_modes.py`
- `migrations/versions/0072_numbering_workspace.py`
- `migrations/versions/0073_forwarding_periods.py`
- `migrations/versions/0074_sound_library.py`
- `migrations/versions/0075_phone_key_layout.py`
- `migrations/versions/0076_phone_model_archive.py`
- `migrations/versions/0077_fanvil_params.py`
