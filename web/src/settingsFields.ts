// Описание настроек, которые правятся не в «Настройках», а в своих разделах (копии, архив, антифрод).
export interface Field {
  key: string; label: string; hint: string; number?: boolean; list?: boolean; bool?: boolean; tz?: boolean;
  choices?: [string, string][];
  // поле недоступно, когда функция вернула true (значения формы по ключам)
  off?: (v: Record<string, string>) => boolean;
}
export const ON_OFF: [string, string][] = [["true", "Включено"], ["false", "Выключено"]];
export function opts(f: Field): [string, string][] | undefined {
  return f.choices ?? (f.bool ? ON_OFF : undefined);
}
export const DAYS: [string, string][] = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"].map((d) => [d, d]);
export const ARCHIVE_LEAD = "Копирование записей и копий на NAS. По умолчанию выключено. SMB и NFS подключаются кнопками на этой же странице (пароль вводится там же).";
export const ARCHIVE_FIELDS: Field[] = [
      { key: "archive.enabled", label: "Отправлять во внешний архив", hint: "Работает на главном узле; на хранилище ничего не удаляется", bool: true },
      { key: "archive.mode", label: "Способ", hint: "SMB и NFS портал подключает сам (кнопка в «Копиях»); папка — уже смонтированная вручную; rsync — сервер rsync на NAS", choices: [["smb", "Сетевая папка SMB (Windows, QNAP)"], ["nfs", "Сетевая папка NFS"], ["path", "Смонтированная папка"], ["rsync", "Сервер rsync"]] },
      { key: "archive.path", label: "Папка хранилища (способ path)", hint: "Должна быть смонтирована; если её нет, копирование не идёт" },
      { key: "archive.host", label: "Адрес сервера хранилища", hint: "NAS или сервер: SMB, NFS или rsync, например 10.0.0.50" },
      { key: "archive.share", label: "Папка на сервере (SMB, NFS)", hint: "SMB: имя общей папки (pbx); NFS: путь экспорта (/volume1/pbx)" },
      { key: "archive.module", label: "Модуль rsync", hint: "Имя общей папки на NAS" },
      { key: "archive.user", label: "Пользователь (SMB, rsync)", hint: "SMB: логин, при домене ДОМЕН\\логин" },
      { key: "archive.sync_seconds", label: "Как часто отправлять, секунд", hint: "От 60", number: true },
];
export const BACKUP_LEAD = "Суточная копия базы, настроек и ключа шифрования на самом узле.";
export const BACKUP_FIELDS: Field[] = [
      { key: "backup.enabled", label: "Автоматические копии", hint: "Работает на главном узле; копии отдаются и резервному", bool: true },
      { key: "backup.schedule", label: "Как часто", hint: "Каждый день; раз в неделю в выбранный день; или по нескольким дням недели",
        choices: [["daily", "Каждый день"], ["weekly", "Раз в неделю"], ["days", "По выбранным дням недели"]] },
      { key: "backup.weekday", label: "День недели (раз в неделю)", hint: "Используется, если выбрано «Раз в неделю»", choices: DAYS,
        off: (v) => v["backup.schedule"] !== "weekly" },
      { key: "backup.days", label: "Дни недели (по выбранным дням)", hint: "Через запятую: пн, вт, ср, чт, пт, сб, вс; используется, если выбрано «По выбранным дням недели»", list: true,
        off: (v) => v["backup.schedule"] !== "days" },
      { key: "backup.hour", label: "Час суток", hint: "По времени станции, 0–23", number: true },
      { key: "backup.keep_days", label: "Хранить автоматические копии, суток", hint: "Ручные копии не удаляются сами", number: true },
      { key: "backup.dir", label: "Папка копий на узле", hint: "Абсолютный путь; доступ закрыт всем, кроме службы" },
];
export const FRAUD_LEAD = "Режим работы антифрода на станции.";
export const FRAUD_FIELDS: Field[] = [
      { key: "antifraud.mode", label: "Режим", hint: "Наблюдение только фиксирует, блокировка отклоняет звонки",
        choices: [["observe", "Наблюдение"], ["enforce", "Блокировка"]] },
      { key: "antifraud.observe_days", label: "Суток наблюдения перед блокировкой", hint: "0 — без периода наблюдения", number: true },
];
export const PHONENETS_LEAD = "Телефоны получают настройки по HTTP, в них есть пароли SIP, поэтому выдача разрешена только из этих сетей. Должны быть сети, где стоят телефоны; их же можно открыть службе «Портал» на вкладке «Сети и правила».";
export const PHONENETS_FIELDS: Field[] = [
  { key: "provisioning.allowed_networks", label: "Сети телефонов", hint: "CIDR через запятую, например 10.0.0.0/8, 192.168.0.0/16", list: true },
];
export const SIPGUARD_LEAD = "Станция считает неудачные входы по SIP с каждого адреса. Адреса локальных сетей станции и белого списка не блокируются никогда.";
export const SIPGUARD_FIELDS: Field[] = [
  { key: "sipguard.mode", label: "Режим", hint: "Блокировать — адрес закрывается; только следить — событие без блокировки; выключено — не считать",
    choices: [["block", "Блокировать"], ["watch", "Только следить"], ["off", "Выключено"]] },
  { key: "sipguard.max_failures", label: "Неудачных входов до блокировки", hint: "Сколько ошибок пароля с одного адреса за окно считается подбором", number: true },
  { key: "sipguard.window_seconds", label: "Окно подсчёта, секунд", hint: "За какое время считаются неудачные входы", number: true },
  { key: "sipguard.ban_minutes", label: "Срок блокировки, минут", hint: "0 — навсегда, пока не снимете вручную", number: true },
  { key: "sipguard.whitelist", label: "Белый список адресов", hint: "Адреса или сети CIDR через запятую, например 203.0.113.0/24; они не блокируются", list: true },
];
export const FIREWALL_LEAD = "Ограничения перебора и срок ожидания подтверждения. Сами сети и правила служб задаются выше.";
export const FIREWALL_FIELDS: Field[] = [
  { key: "firewall.confirm_seconds", label: "Ждать подтверждения, секунд", hint: "Если не подтвердить правила за это время, прежние вернутся сами", number: true },
  { key: "firewall.ssh_port", label: "Порт SSH", hint: "Порт, на котором слушает SSH станции", number: true },
  { key: "firewall.ssh_per_minute", label: "Новых подключений SSH в минуту с адреса", hint: "Выше — адрес временно блокируется", number: true },
  { key: "firewall.portal_per_minute", label: "Новых подключений к порталу в минуту с адреса", hint: "Выше — адрес временно блокируется", number: true },
  { key: "firewall.ban_minutes", label: "Срок блокировки перебора, минут", hint: "На сколько закрывается адрес, превысивший лимит", number: true },
  { key: "firewall.icmp", label: "Отвечать на ping", hint: "Выключено — станция не отвечает на проверку связи", bool: true },
];
export const TRANSCRIBE_LEAD = "Станция сама переводит записи разговоров в текст, без интернета. Нужна языковая модель Vosk для русского языка (архив .zip, загружается ниже).";
export const TRANSCRIBE_FIELDS: Field[] = [
  { key: "transcribe.enabled", label: "Расшифровывать записи", hint: "Включено — новые записи переводятся в текст по одной в фоне", bool: true },
  { key: "transcribe.min_seconds", label: "Не короче, секунд", hint: "Более короткие разговоры не расшифровываются", number: true },
  { key: "transcribe.days_back", label: "Брать записи не старше, суток", hint: "Старые записи в расшифровку не попадают", number: true },
];
export const RESOURCES_LEAD = "Станция раз в несколько минут замеряет память и открытые файлы своих служб. Если память растёт слишком быстро, появляется событие: так замечают утечку заранее.";
export const RESOURCES_FIELDS: Field[] = [
  { key: "resources.interval_seconds", label: "Замерять каждые, секунд", hint: "0 — не замерять; не чаще раза в минуту", number: true },
  { key: "resources.keep_days", label: "Хранить замеры, суток", hint: "Более старые замеры удаляются сами", number: true },
  { key: "resources.rss_warn_mb", label: "Предупреждать, если занято больше, МБ", hint: "Порог памяти одной службы", number: true },
  { key: "resources.growth_mb_day", label: "Предупреждать при росте быстрее, МБ в сутки", hint: "Рост считается по замерам за последние сутки; нужно не менее 6 часов данных", number: true },
  { key: "resources.fds_warn", label: "Предупреждать, если открыто файлов больше", hint: "Файлы и сетевые соединения одной службы", number: true },
];
export const LDAP_LEAD = "Справочник можно подтягивать из Active Directory или другого каталога LDAP. Нужна учётная запись только для чтения; пароль вводится ниже и хранится на станции в зашифрованном виде.";
export const LDAP_FIELDS: Field[] = [
  { key: "ldap.host", label: "Адрес сервера", hint: "Контроллер домена или сервер LDAP, например dc1.corp.local", },
  { key: "ldap.security", label: "Защита соединения", hint: "StartTLS или LDAPS защищают пароль; без защиты пароль идёт открытым текстом",
    choices: [["starttls", "StartTLS (порт 389)"], ["ldaps", "LDAPS (порт 636)"], ["none", "Без защиты"]] },
  { key: "ldap.port", label: "Порт", hint: "389 для LDAP и StartTLS, 636 для LDAPS", number: true },
  { key: "ldap.verify_cert", label: "Проверять сертификат сервера", hint: "Выключайте только если сертификат домена не выдан доверенным центром", bool: true },
  { key: "ldap.bind_dn", label: "Учётная запись для чтения", hint: "user@corp.local или полное имя CN=...,DC=..." },
  { key: "ldap.base_dn", label: "Ветка каталога (Base DN)", hint: "Откуда брать сотрудников, например OU=Staff,DC=corp,DC=local" },
  { key: "ldap.filter", label: "Фильтр", hint: "Какие записи брать; по умолчанию активные учётные записи людей AD" },
  { key: "ldap.attr_name", label: "Атрибут: ФИО", hint: "Обычно displayName" },
  { key: "ldap.attr_position", label: "Атрибут: должность", hint: "Обычно title" },
  { key: "ldap.attr_department", label: "Атрибут: подразделение", hint: "Обычно department" },
  { key: "ldap.attr_phone", label: "Атрибут: внутренний номер", hint: "Обычно telephoneNumber; номер сопоставляется с добавочными станции" },
  { key: "ldap.attr_mobile", label: "Атрибут: мобильный", hint: "Обычно mobile" },
  { key: "ldap.attr_email", label: "Атрибут: почта", hint: "Обычно mail" },
  { key: "ldap.remove_missing", label: "Убирать пропавших из справочника", hint: "Тех, кого совсем нет в каталоге, убрать и у себя; отключённые учётные записи только помечаются «Уволен»", bool: true },
  { key: "ldap.sync_hours", label: "Обновлять автоматически раз в, часов", hint: "0 — только вручную кнопкой", number: true },
];
export const ONEC_LEAD = "Станция читает сотрудников из 1С по OData. Администратор 1С публикует нужную таблицу и выдаёт пользователя «только чтение»; адрес, таблица и названия полей вводятся здесь. Уволенным считается сотрудник с заполненной датой увольнения.";
export const ONEC_FIELDS: Field[] = [
  { key: "onec.url", label: "Адрес OData", hint: "Например https://1c.corp.local/zup/odata/standard.odata" },
  { key: "onec.user", label: "Пользователь 1С", hint: "Учётная запись только для чтения" },
  { key: "onec.verify_cert", label: "Проверять сертификат сервера", hint: "Выключайте только если сертификат выдан не доверенным центром", bool: true },
  { key: "onec.entity", label: "Таблица", hint: "Например Catalog_Сотрудники" },
  { key: "onec.f_key", label: "Поле: ключ записи", hint: "Уникальный ключ, обычно Ref_Key" },
  { key: "onec.f_name", label: "Поле: ФИО", hint: "Обычно Description" },
  { key: "onec.f_position", label: "Поле: должность", hint: "Название поля в 1С" },
  { key: "onec.f_department", label: "Поле: подразделение", hint: "Название поля в 1С" },
  { key: "onec.f_phone", label: "Поле: внутренний номер", hint: "Сопоставляется с добавочными станции" },
  { key: "onec.f_mobile", label: "Поле: мобильный", hint: "Название поля в 1С" },
  { key: "onec.f_email", label: "Поле: почта", hint: "Название поля в 1С" },
  { key: "onec.f_dismissed", label: "Поле: дата увольнения", hint: "Пусто или 0001-01-01 — работает; любая дата или «Истина» — уволен" },
  { key: "onec.remove_missing", label: "Убирать пропавших из справочника", hint: "Тех, кого совсем нет в 1С, убрать и у себя", bool: true },
  { key: "onec.sync_hours", label: "Обновлять автоматически раз в, часов", hint: "0 — только вручную кнопкой", number: true },
];
export const SYSLOG_LEAD = "Станция отправляет журнал действий (входы, правки, команды) и события на ваш syslog-сервер в формате RFC 5424. Пересылаются только новые записи, пароли в текст не попадают. Сначала сохраните настройки, затем нажмите «Проверить отправку».";
export const SYSLOG_FIELDS: Field[] = [
  { key: "syslog.enabled", label: "Пересылать на внешний syslog", hint: "Выключено — ничего не отправляется; при включении старые записи не отправляются, только новые", bool: true },
  { key: "syslog.host", label: "Адрес сервера", hint: "IP-адрес или имя syslog-сервера, например 10.0.0.20" },
  { key: "syslog.port", label: "Порт", hint: "Обычно 514", number: true },
  { key: "syslog.protocol", label: "Протокол", hint: "UDP проще, но не подтверждает получение; TCP надёжнее", choices: [["udp", "UDP"], ["tcp", "TCP"]] },
];
