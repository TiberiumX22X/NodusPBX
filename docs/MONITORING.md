# Мониторинг: Prometheus и Zabbix

Станция отдаёт состояние по HTTP. Доступ — токен API с правом `reports.view`
(Пользователи → Токены API; можно ограничить сетью сервера мониторинга).

- Prometheus (текст): `GET /api/metrics`
- Zabbix (JSON): `GET /api/metrics.json` — плоский словарь вида `nodus_calls_active`,
  `nodus_extensions_offline`, `nodus_trunk_up_<имя линии>`, `nodus_disk_used_percent_<раздел>`.

Показатели: `nodus_up`, `nodus_extensions{state}`, `nodus_registrations`, `nodus_calls_active`,
`nodus_calls_today`, `nodus_calls_missed_today`, `nodus_trunk_up{trunk}`, `nodus_events_open{level}`,
`nodus_disk_used_percent{name}`, `nodus_alerts_active`, `nodus_voicemail_new`,
`nodus_quality_bad_calls_1h`.

## Prometheus

```yaml
scrape_configs:
  - job_name: nodus
    metrics_path: /api/metrics
    scheme: https
    authorization: {credentials: "<токен>"}
    static_configs: [{targets: ["pbx.example.local"]}]
```

## Zabbix

1. Элемент данных типа «HTTP-агент»: URL `https://pbx.example.local/api/metrics.json`,
   заголовок `Authorization: Bearer <токен>`, тип данных «Текст», интервал 1 мин.
2. Зависимые элементы с предобработкой «JSONPath»: `$.nodus_calls_active`,
   `$.nodus_extensions_offline` и т. д.
3. Триггеры, например: `nodus_up` нет данных 3 минуты; `nodus_trunk_up_<линия>` = 0;
   `nodus_disk_used_percent_recordings` > 90; `nodus_quality_bad_calls_1h` > 5.

Самоподписанный сертификат портала нужно доверить на сервере мониторинга (или использовать
`insecure_skip_verify` только на время проверки).
