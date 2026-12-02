// Общий каталог бокового меню и названий разделов. Серверные права остаются обязательными.
export interface MenuItem { id:string;title:string;tip:string;icon:string;permissions:string[];pages?:string[] }
export interface MenuGroup { id:string;title:string;items:MenuItem[] }
export const menuGroups:MenuGroup[] = [
  {
    "id": "section-0",
    "title": "",
    "items": [
      {
        "id": "monitor",
        "title": "Главная",
        "tip": "Сводка по станции: статусы добавочных, транков и текущие звонки",
        "icon": "M3 13h8V3H3zM13 21h8V11h-8zM13 3v6h8V3zM3 21h8v-6H3z",
        "permissions": [
          "reports.view"
        ]
      }
    ]
  },
  {
    "id": "section-1",
    "title": "Работа",
    "items": [
      {
        "id": "dispatch",
        "title": "Диспетчер",
        "tip": "Рабочее место диспетчера: табло добавочных, перевод и перехват вызовов, справочник номеров",
        "icon": "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
        "permissions": [
          "dispatcher.use"
        ]
      },
      {
        "id": "conferences",
        "title": "Конференции",
        "tip": "Управление конференциями, комнаты, группы, шаблоны, расписание и история",
        "icon": "M3 20v-2a4 4 0 0 1 4-4h4a4 4 0 0 1 4 4v2M9 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6M16 4a3 3 0 0 1 0 6M18 14a4 4 0 0 1 3 4v2",
        "permissions": [
          "routes.edit",
          "conferences.operate"
        ],
        "pages": [
          "conferences",
          "confop"
        ]
      },
      {
        "id": "wallboard",
        "title": "Табло",
        "tip": "Табло для большого экрана: звонки, ожидающие вызовы, состояние добавочных и тревоги; открывается в новой вкладке",
        "icon": "M2 4h20v13H2zM8 21h8M12 17v4",
        "permissions": [
          "reports.view"
        ]
      },
      {
        "id": "paging",
        "title": "Оповещение",
        "tip": "Голосовое оповещение на группу телефонов",
        "icon": "M3 11v2a1 1 0 0 0 1 1h3l5 4V6L7 10H4a1 1 0 0 0-1 1zM16 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12",
        "permissions": [
          "paging.send"
        ]
      },
      {
        "id": "alert",
        "title": "Аварийная тревога",
        "tip": "Аварийное оповещение одной кнопкой: пожар, ЧС, учебная тревога, информирование; отбой и журнал",
        "icon": "M12 3l9.5 16.5h-19zM12 10v4M12 17v.5",
        "permissions": [
          "alert.send",
          "alert.manage"
        ]
      },
      {
        "id": "voicemail",
        "title": "Голосовая почта",
        "tip": "Голосовые сообщения тем, кто не дозвонился: прослушивание, удаление, ящики и пересылка на почту",
        "icon": "M6.5 15.5a3.5 3.5 0 1 1 0-7 3.5 3.5 0 0 1 0 7h11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7",
        "permissions": [
          "voicemail.listen",
          "extensions.edit"
        ]
      }
    ]
  },
  {
    "id": "section-2",
    "title": "Сотрудники и номера",
    "items": [
      {
        "id": "extensions",
        "title": "Добавочные",
        "tip": "Добавочные, диапазоны и группы сотрудников",
        "icon": "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8",
        "permissions": [
          "extensions.edit"
        ],
        "pages": [
          "extensions"
        ]
      },
      {
        "id": "forwarding",
        "title": "Переадресация",
        "tip": "Куда направляются звонки сотрудников: условия, назначения и периоды",
        "icon": "M4 7h11a5 5 0 0 1 0 10H9M8 3 4 7l4 4M13 13l-4 4 4 4",
        "permissions": [
          "forwarding.edit"
        ]
      },
      {
        "id": "directory",
        "title": "Справочник",
        "tip": "Общий телефонный справочник организации",
        "icon": "M4 4h13a3 3 0 0 1 3 3v13H7a3 3 0 0 1-3-3zM8 9h8M8 13h8",
        "permissions": [
          "extensions.edit"
        ]
      }
    ]
  },
  {
    "id": "section-3",
    "title": "Телефоны",
    "items": [
      {
        "id": "devices",
        "title": "Автонастройка телефонов",
        "tip": "Автонастройка телефонов: устройства, модели с шаблонами и прошивки",
        "icon": "M4 9h16v12H4zM7 13h4M7 17h4M15 13h2M15 17h2M3 3h18v4H3z",
        "permissions": [
          "devices.edit"
        ],
        "pages": [
          "devices",
          "models",
          "firmware",
          "phoneprofiles",
          "keytemplates"
        ]
      }
    ]
  },
  {
    "id": "section-4",
    "title": "Маршрутизация",
    "items": [
      {
        "id": "routing",
        "title": "Линии и маршруты",
        "tip": "Внешние линии (транки) и правила маршрутизации звонков",
        "icon": "M3 6h7v5h11M3 18h7v-7M17 7l4 4-4 4",
        "permissions": [
          "routes.edit"
        ]
      },
      {
        "id": "callflow",
        "title": "Сценарии звонков",
        "tip": "Группы вызова, очереди и голосовые меню",
        "icon": "M6 3v12a3 3 0 0 0 3 3h9M15 14l3 4-3 4M6 3a2 2 0 1 0 0 .01",
        "permissions": [
          "routes.edit"
        ]
      },
      {
        "id": "numbering",
        "title": "Права звонков",
        "tip": "Направления набора, профили звонков, исключения и проверка прав",
        "icon": "M8 12a5 5 0 1 1 4 4l-7 5H2v-3l6-6M15 7h.01",
        "permissions": [
          "extensions.edit"
        ]
      }
    ]
  },
  {
    "id": "section-5",
    "title": "",
    "items": [
      {
        "id": "sounds",
        "title": "Звуки и сообщения",
        "tip": "Каталог звуков, назначения сообщений, собственные записи, музыка удержания и языковой пакет",
        "icon": "M4 10v4M8 7v10M12 4v16M16 8v8M20 10v4",
        "permissions": [
          "routes.edit"
        ]
      }
    ]
  },
  {
    "id": "section-6",
    "title": "Журнал и отчёты",
    "items": [
      {
        "id": "calls",
        "title": "Журнал звонков",
        "tip": "Список прошедших звонков с поиском и прослушиванием записей",
        "icon": "M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.3-1.2a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z",
        "permissions": [
          "reports.view"
        ]
      },
      {
        "id": "recordings",
        "title": "Записи разговоров",
        "tip": "Все записи разговоров одним списком с поиском по дате и номеру, прослушивание и скачивание",
        "icon": "M9 5a3 3 0 0 1 6 0v9a3 3 0 0 1-6 0zM5 11v3a7 7 0 0 0 14 0v-3M12 21v2",
        "permissions": [
          "recordings.listen"
        ]
      },
      {
        "id": "transcripts",
        "title": "Расшифровки",
        "tip": "Расшифровки: разговоры в виде текста и поиск по словам",
        "icon": "M4 6h16M4 12h16M4 18h10",
        "permissions": [
          "recordings.listen"
        ]
      },
      {
        "id": "reports",
        "title": "Отчёты",
        "tip": "Статистика и отчёты по звонкам за выбранный период",
        "icon": "M4 20V10M10 20V4M16 20v-8M22 20H2",
        "permissions": [
          "reports.view"
        ]
      },
      {
        "id": "outstats",
        "title": "Статистика исходящих",
        "tip": "Сколько исходящих звонков уходит в город, на мобильные, за рубеж и на платные номера",
        "icon": "M7 17L17 7M9 7h8v8",
        "permissions": [
          "reports.view"
        ]
      },
      {
        "id": "queuereports",
        "title": "Отчёты по очередям",
        "tip": "Ожидание, пропущенные вызовы, нагрузка операторов и доля ответов за заданное время (SLA)",
        "icon": "M3 4h11M3 8h8M3 12h5M3 16h4M16 10a6 6 0 1 0 0 12 6 6 0 0 0 0-12M16 13v3l2 1",
        "permissions": [
          "reports.view"
        ]
      },
      {
        "id": "quality",
        "title": "Качество связи",
        "tip": "Качество связи: потери пакетов, джиттер и задержка по телефонам и линиям",
        "icon": "M2 12h4l3-8 4 16 3-8h6",
        "permissions": [
          "reports.view"
        ]
      }
    ]
  },
  {
    "id": "section-7",
    "title": "Безопасность",
    "items": [
      {
        "id": "users",
        "title": "Пользователи и доступ",
        "tip": "Учётные записи пользователей портала, роли, права, политика входа и токены API",
        "icon": "M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8",
        "permissions": [
          "users.manage",
          "settings.edit"
        ]
      },
      {
        "id": "netsec",
        "title": "Защита сети",
        "tip": "Какие сети могут обращаться к станции, защита SIP от подбора пароля, сети телефонов",
        "icon": "M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7zM9 12l2 2 4-4",
        "permissions": [
          "nodes.manage",
          "antifraud.view",
          "settings.edit"
        ]
      },
      {
        "id": "antifraud",
        "title": "Антифрод",
        "tip": "Журнал и настройки защиты от мошеннических звонков",
        "icon": "M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7zM12 8v5M12 16h.01",
        "permissions": [
          "antifraud.view"
        ]
      },
      {
        "id": "certs",
        "title": "Сертификаты HTTPS",
        "tip": "Сертификат портала и включение HTTPS; автонастройка телефонов остаётся по HTTP",
        "icon": "M5 3h14v12M5 3v18h6M8 7h8M8 10h5M16 12l2 2 3 1-1 3v4l-4-2-4 2v-4l-1-3 3-1z",
        "permissions": [
          "nodes.manage"
        ]
      },
      {
        "id": "audit",
        "title": "Журнал действий",
        "tip": "Кто, когда и какие настройки изменял: поиск по пользователю, действию и времени",
        "icon": "M9 4H5v17h14V4h-4M9 2h6v4H9zM8 10h8M8 14h8M8 18h5",
        "permissions": [
          "audit.view"
        ]
      }
    ]
  },
  {
    "id": "section-8",
    "title": "Система",
    "items": [
      {
        "id": "readiness",
        "title": "Проверка готовности",
        "tip": "Проверить настройки и локальное состояние без звонков и изменений",
        "icon": "M9 4H5v17h14V4h-4M9 2h6v4H9zM8 13l3 3 5-6",
        "permissions": [
          "nodes.manage"
        ]
      },
      {
        "id": "events",
        "title": "События",
        "tip": "События и тревоги станции, открытые требуют внимания",
        "icon": "M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0",
        "permissions": [
          "audit.view",
          "settings.edit"
        ]
      },
      {
        "id": "nodes",
        "title": "Узлы и резервирование",
        "tip": "Узлы станции и состояние отказоустойчивости",
        "icon": "M3 5h8v5H3zM13 14h8v5h-8zM7 10v4h10",
        "permissions": [
          "nodes.manage"
        ]
      },
      {
        "id": "backups",
        "title": "Резервные копии",
        "tip": "Резервные копии настроек: создание и восстановление",
        "icon": "M3 4h18v5H3zM5 9v12h14V9M9 13h6M12 13v5M9 16l3 3 3-3",
        "permissions": [
          "nodes.manage"
        ]
      },
      {
        "id": "maintenance",
        "title": "Диагностика и службы",
        "tip": "Журналы, трассировка SIP, службы, ресурсы и отчёт для поддержки",
        "icon": "M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.4 2.4-2.6-.6-.6-2.6z",
        "permissions": [
          "nodes.manage"
        ]
      },
      {
        "id": "settings",
        "title": "Настройки станции",
        "tip": "Общие параметры, ёмкость, параметры подключения и SIP, состояние дисков; IP-адреса — в «Сеть и время»",
        "icon": "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z",
        "permissions": [
          "settings.edit"
        ]
      },
      {
        "id": "os",
        "title": "Сеть и время",
        "tip": "Сетевые интерфейсы, общий IP телефонии, имя узла, часовой пояс и синхронизация времени",
        "icon": "M3 3h8v6H3zM7 9v5H3v6h8v-6H7M11 6h4M18 8a5 5 0 1 0 0 10 5 5 0 0 0 0-10M18 10v3l2 1",
        "permissions": [
          "nodes.manage"
        ]
      },
      {
        "id": "update",
        "title": "Обновление станции",
        "tip": "Установка пакета обновления, ход выполнения и откат",
        "icon": "M20 7v5h-5M4 17v-5h5M6 7a7 7 0 0 1 12-2l2 2M4 17l2 2a7 7 0 0 0 12-2",
        "permissions": [
          "nodes.manage"
        ]
      },
      {
        "id": "config",
        "title": "Перенос настроек",
        "tip": "Экспорт и импорт конфигурации; не заменяет резервную копию и не переносит звуковые файлы и записи",
        "icon": "M3 3h8v6H3zM13 15h8v6h-8zM14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7",
        "permissions": [
          "nodes.manage"
        ]
      }
    ]
  }
];
export function visibleMenu(can:(permission:string)=>boolean):MenuGroup[]{
  return menuGroups.map(group=>({...group,items:group.items.filter(item=>item.permissions.some(can))})).filter(group=>group.items.length);
}
export function itemActive(item:MenuItem,page:string):boolean{return (item.pages??[item.id]).includes(page);}
export function menuGroupFor(page:string):string|undefined{return menuGroups.find(group=>group.items.some(item=>itemActive(item,page)))?.id;}
