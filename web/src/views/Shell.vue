<template>
  <WallboardView v-if="page === 'wallboard' && can('reports.view')" />
  <div v-else class="layout">
    <aside :class="['side', { open: menuOpen }]">
      <div class="top">
        <Brand class="brand" :size="28" />
        <StationDot v-if="can('audit.view')" />
        <button class="burger" type="button" :aria-expanded="menuOpen" aria-controls="main-nav" title="Показать или скрыть меню разделов" @click="menuOpen = !menuOpen">{{ menuOpen ? "✕ Закрыть" : "☰ Меню" }}</button>
      </div>
      <nav id="main-nav" aria-label="Разделы">
        <a title="Сводка по станции: статусы добавочных, транков и текущие звонки" v-if="can('reports.view')" href="#/monitor" :class="{ on: page === 'monitor' }"
          :aria-current="page === 'monitor' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 13h8V3H3zM13 21h8V11h-8zM13 3v6h8V3zM3 21h8v-6H3z" /></svg>Дашборд</a>
        <section v-if="(can('reports.view')) || (can('recordings.listen')) || (can('paging.send')) || (can('alert.send')) || (can('alert.manage')) || (can('voicemail.listen'))" class="grp">
          <button v-if="groupSize('Работа') > 1" type="button" class="group" :aria-expanded="isOpen('Работа')" title="Свернуть или раскрыть группу «Работа»" @click="toggle('Работа')"><span>Работа</span><span class="chev" aria-hidden="true">{{ isOpen('Работа') ? "▾" : "▸" }}</span></button>
          <div v-show="showGroup('Работа')" class="links">
        <a title="Список прошедших звонков с поиском и прослушиванием записей" v-if="can('reports.view')" href="#/calls" :class="{ on: page === 'calls' }"
          :aria-current="page === 'calls' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.3-1.2a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z" /></svg>Журнал звонков</a>
        <a title="Все записи разговоров одним списком с поиском по дате и номеру, прослушивание и скачивание" v-if="can('recordings.listen')" href="#/recordings" :class="{ on: page === 'recordings' }"
          :aria-current="page === 'recordings' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="2" width="6" height="12" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v4" /></svg>Записи разговоров</a>
        <a title="Статистика и отчёты по звонкам за выбранный период" v-if="can('reports.view')" href="#/reports" :class="{ on: page === 'reports' }"
          :aria-current="page === 'reports' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20V10M10 20V4M16 20v-8M22 20H2" /></svg>Отчёты</a>
        <a title="Сколько исходящих звонков уходит в город, на мобильные, за рубеж и на платные номера" v-if="can('reports.view')" href="#/outstats" :class="{ on: page === 'outstats' }"
          :aria-current="page === 'outstats' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7 17L17 7M9 7h8v8" /></svg>Исходящие</a>
        <a title="Табло для большого экрана: звонки, ожидающие вызовы, состояние добавочных и тревоги; открывается в новой вкладке" v-if="can('reports.view')" href="#/wallboard" target="_blank" rel="noopener" :class="{ on: page === 'wallboard' }"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="4" width="20" height="13" rx="1" /><path d="M8 21h8M12 17v4" /></svg>Табло</a>
        <a title="Отчёты по очередям: ожидание, потери, уровень сервиса, нагрузка по часам, операторы" v-if="can('reports.view')" href="#/queuereports" :class="{ on: page === 'queuereports' }"
          :aria-current="page === 'queuereports' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 20V10M10 20V4M16 20v-8M22 20H2" /></svg>Очереди и SLA</a>
        <a title="Качество связи: потери пакетов, джиттер и задержка по телефонам и линиям" v-if="can('reports.view')" href="#/quality" :class="{ on: page === 'quality' }"
          :aria-current="page === 'quality' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12h4l3-8 4 16 3-8h6" /></svg>Качество связи</a>
        <a title="Расшифровки: разговоры в виде текста и поиск по словам" v-if="can('recordings.listen')" href="#/transcripts" :class="{ on: page === 'transcripts' }"
          :aria-current="page === 'transcripts' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h10" /></svg>Расшифровки</a>
        <a title="Рабочее место диспетчера: табло добавочных, перевод и перехват вызовов, справочник номеров" v-if="can('dispatcher.use')" href="#/dispatch" :class="{ on: page === 'dispatch' }"
          :aria-current="page === 'dispatch' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1" /><rect x="14" y="3" width="7" height="7" rx="1" /><rect x="3" y="14" width="7" height="7" rx="1" /><rect x="14" y="14" width="7" height="7" rx="1" /></svg>Диспетчер</a>
        <a title="Аварийное оповещение одной кнопкой: пожар, ЧС, учебная тревога, информирование; отбой и журнал" v-if="can('alert.send') || can('alert.manage')" href="#/alert" :class="{ on: page === 'alert' }"
          :aria-current="page === 'alert' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l9.5 16.5h-19zM12 10v4M12 17v.5" /></svg>Тревога</a>
        <a title="Голосовые сообщения тем, кто не дозвонился: прослушивание, удаление, ящики и пересылка на почту" v-if="can('voicemail.listen') || can('extensions.edit')" href="#/voicemail" :class="{ on: page === 'voicemail' }"
          :aria-current="page === 'voicemail' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="6.5" cy="12" r="3.5" /><circle cx="17.5" cy="12" r="3.5" /><path d="M6.5 15.5h11" /></svg>Голосовая почта</a>
        <a title="Голосовое оповещение на группу телефонов" v-if="can('paging.send')" href="#/paging" :class="{ on: page === 'paging' }"
          :aria-current="page === 'paging' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 11v2a1 1 0 0 0 1 1h3l5 4V6L7 10H4a1 1 0 0 0-1 1zM16 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" /></svg>Оповещение</a>
          </div>
        </section>
        <section v-if="(can('extensions.edit')) || (can('extensions.edit')) || (can('extensions.edit'))" class="grp">
          <button v-if="groupSize('Номерной план') > 1" type="button" class="group" :aria-expanded="isOpen('Номерной план')" title="Свернуть или раскрыть группу «Номерной план»" @click="toggle('Номерной план')"><span>Номерной план</span><span class="chev" aria-hidden="true">{{ isOpen('Номерной план') ? "▾" : "▸" }}</span></button>
          <div v-show="showGroup('Номерной план')" class="links">
        <a title="Создание и редактирование абонентов и их добавочных номеров" v-if="can('extensions.edit')" href="#/extensions" :class="{ on: page === 'extensions' }"
          :aria-current="page === 'extensions' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M22 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8" /></svg>Добавочные</a>
        <a title="Диапазоны номеров и права абонентов на вызовы" v-if="can('extensions.edit')" href="#/numbering" :class="{ on: page === 'numbering' }"
          :aria-current="page === 'numbering' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9h16M4 15h16M10 3L8 21M16 3l-2 18" /></svg>Нумерация и права</a>
        <a title="Общий телефонный справочник организации" v-if="can('extensions.edit')" href="#/directory" :class="{ on: page === 'directory' }"
          :aria-current="page === 'directory' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 4h13a3 3 0 0 1 3 3v13H7a3 3 0 0 1-3-3zM8 9h8M8 13h8" /></svg>Справочник</a>
        <a title="Куда переадресованы вызовы добавочных: условия, даты, назначения" v-if="can('forwarding.edit')" href="#/forwarding" :class="{ on: page === 'forwarding' }"
          :aria-current="page === 'forwarding' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 4l5 5-5 5M20 9H9a5 5 0 0 0-5 5v5" /></svg>Переадресация</a>
          </div>
        </section>
        <section v-if="(can('devices.edit')) || (can('devices.edit')) || (can('devices.edit'))" class="grp">
          <button v-if="groupSize('Телефоны') > 1" type="button" class="group" :aria-expanded="isOpen('Телефоны')" title="Свернуть или раскрыть группу «Телефоны»" @click="toggle('Телефоны')"><span>Телефоны</span><span class="chev" aria-hidden="true">{{ isOpen('Телефоны') ? "▾" : "▸" }}</span></button>
          <div v-show="showGroup('Телефоны')" class="links">
        <a title="Автонастройка телефонов: устройства, модели с шаблонами и прошивки" v-if="can('devices.edit')" href="#/devices" :class="{ on: PHONE_PAGES.includes(page) }"
          :aria-current="PHONE_PAGES.includes(page) ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 2h14a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM12 18h.01" /></svg>Автонастройка телефонов</a>
          </div>
        </section>
        <section v-if="can('routes.edit')" class="grp">
          <button v-if="groupSize('Маршрутизация') > 1" type="button" class="group" :aria-expanded="isOpen('Маршрутизация')" title="Свернуть или раскрыть группу «Маршрутизация»" @click="toggle('Маршрутизация')"><span>Маршрутизация</span><span class="chev" aria-hidden="true">{{ isOpen('Маршрутизация') ? "▾" : "▸" }}</span></button>
          <div v-show="showGroup('Маршрутизация')" class="links">
        <a title="Внешние линии (транки) и правила маршрутизации звонков" v-if="can('routes.edit')" href="#/routing" :class="{ on: page === 'routing' }"
          :aria-current="page === 'routing' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12h16M4 6h16M4 18h16" /></svg>Транки и маршруты</a>
        <a title="Группы вызова, очереди и голосовые меню" v-if="can('routes.edit')" href="#/callflow" :class="{ on: page === 'callflow' }"
          :aria-current="page === 'callflow' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 3v12a3 3 0 0 0 3 3h9M15 14l3 4-3 4M6 3a2 2 0 1 0 0 .01" /></svg>Группы, очереди, меню</a>
        <a title="Свои записи, музыка ожидания, системные сообщения и русские голосовые подсказки" v-if="can('routes.edit')" href="#/sounds" :class="{ on: page === 'sounds' }"
          :aria-current="page === 'sounds' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10v4" /></svg>Звуки</a>
          </div>
        </section>
        <section v-if="can('routes.edit') || can('conferences.operate')" class="grp">
          <button v-if="groupSize('Конференции') > 1" type="button" class="group" :aria-expanded="isOpen('Конференции')" title="Свернуть или раскрыть группу «Конференции»" @click="toggle('Конференции')"><span>Конференции</span><span class="chev" aria-hidden="true">{{ isOpen('Конференции') ? "▾" : "▸" }}</span></button>
          <div v-show="showGroup('Конференции')" class="links">
        <a title="Упрощённый экран: кто в комнатах, заглушить, отключить, позвонить группе, закрыть" v-if="can('conferences.operate')" href="#/confop" :class="{ on: page === 'confop' }"
          :aria-current="page === 'confop' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v4" /></svg>Оператор конференций</a>
        <a title="Комнаты конференц-связи, группы участников и полное управление ими" v-if="can('routes.edit') || can('conferences.operate')" href="#/conferences" :class="{ on: page === 'conferences' }"
          :aria-current="page === 'conferences' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8M23 21v-2a4 4 0 0 0-3-3.9M16 3.1a4 4 0 0 1 0 7.8" /></svg>Комнаты и группы</a>
          </div>
        </section>
        <section v-if="(can('antifraud.view')) || (can('nodes.manage')) || (can('settings.edit')) || (can('users.manage'))" class="grp">
          <button v-if="groupSize('Безопасность') > 1" type="button" class="group" :aria-expanded="isOpen('Безопасность')" title="Свернуть или раскрыть группу «Безопасность»" @click="toggle('Безопасность')"><span>Безопасность</span><span class="chev" aria-hidden="true">{{ isOpen('Безопасность') ? "▾" : "▸" }}</span></button>
          <div v-show="showGroup('Безопасность')" class="links">
        <a title="Журнал и настройки защиты от мошеннических звонков" v-if="can('antifraud.view')" href="#/antifraud" :class="{ on: page === 'antifraud' }"
          :aria-current="page === 'antifraud' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7zM12 8v5M12 16h.01" /></svg>Антифрод</a>
        <a title="Какие сети могут обращаться к станции, защита SIP от подбора пароля, сети телефонов" v-if="can('nodes.manage') || can('antifraud.view') || can('settings.edit')" href="#/netsec" :class="{ on: page === 'netsec' }"
          :aria-current="page === 'netsec' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l8 4v5c0 5-3.5 8-8 9-4.5-1-8-4-8-9V7zM9 12l2 2 4-4" /></svg>Защита сети</a>
        <a title="Учётные записи администраторов портала и их права" v-if="can('users.manage')" href="#/users" :class="{ on: page === 'users' }"
          :aria-current="page === 'users' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8" /></svg>Пользователи</a>
          </div>
        </section>
        <section v-if="(can('audit.view') || can('settings.edit')) || (can('nodes.manage')) || (can('nodes.manage')) || (can('nodes.manage')) || (can('settings.edit'))" class="grp">
          <button v-if="groupSize('Система') > 1" type="button" class="group" :aria-expanded="isOpen('Система')" title="Свернуть или раскрыть группу «Система»" @click="toggle('Система')"><span>Система</span><span class="chev" aria-hidden="true">{{ isOpen('Система') ? "▾" : "▸" }}</span></button>
          <div v-show="showGroup('Система')" class="links">
        <a title="События и тревоги станции, открытые требуют внимания" v-if="can('audit.view') || can('settings.edit')" href="#/events" :class="{ on: page === 'events' }"
          :aria-current="page === 'events' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9M13.7 21a2 2 0 0 1-3.4 0" /></svg>События<span v-if="openEvents" class="badge" :aria-label="`Открытых событий: ${openEvents}`">{{ openEvents }}</span></a>
        <a title="Узлы станции и состояние отказоустойчивости" v-if="can('nodes.manage')" href="#/nodes" :class="{ on: page === 'nodes' }"
          :aria-current="page === 'nodes' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 5h8v5H3zM13 14h8v5h-8zM7 10v4h10" /></svg>Узлы</a>
        <a title="Резервные копии настроек: создание и восстановление" v-if="can('nodes.manage')" href="#/backups" :class="{ on: page === 'backups' }"
          :aria-current="page === 'backups' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12M7 10l5 5 5-5M4 19h16" /></svg>Копии</a>
        <a title="Проверка состояния, перезапуск служб и обновление станции" v-if="can('nodes.manage')" href="#/maintenance" :class="{ on: page === 'maintenance' }"
          :aria-current="page === 'maintenance' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.4 2.4-2.6-.6-.6-2.6z" /></svg>Обслуживание</a>
        <a title="Параметры станции: сеть, записи, безопасность" v-if="can('settings.edit')" href="#/settings" :class="{ on: page === 'settings' }"
          :aria-current="page === 'settings' ? 'page' : undefined"><svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></svg>Настройки</a>
          </div>
        </section>
      </nav>
      <div class="me">
        <div class="who">{{ session.fullName || session.login }}</div>
        <div class="muted role">{{ roleLabel }}</div>
        <button title="Подключить или отключить второй фактор (аутентификатор) для вашей учётной записи" @click="totpOpen = !totpOpen">Второй фактор</button>
        <button title="Завершить сеанс и вернуться на страницу входа" @click="logout">Выйти</button>
      </div>
    </aside>
    <main class="main">
      <GlobalSearch />
      <IdleLogout />
      <TotpPanel v-if="totpOpen" class="card pad" />
      <NetChangeBar />
      <FirewallBar />
      <MonitorView v-if="page === 'monitor' && can('reports.view')" />
      <CallsView v-else-if="page === 'calls' && can('reports.view')" />
      <RecordingsView v-else-if="page === 'recordings' && can('recordings.listen')" />
      <ReportsView v-else-if="page === 'reports' && can('reports.view')" />
      <VoicemailView v-else-if="page === 'voicemail' && (can('voicemail.listen') || can('extensions.edit'))" />
      <QueueReportsView v-else-if="page === 'queuereports' && can('reports.view')" />
      <QualityView v-else-if="page === 'quality' && can('reports.view')" />
      <TranscriptsView v-else-if="page === 'transcripts' && can('recordings.listen')" />
      <AlertView v-else-if="page === 'alert' && (can('alert.send') || can('alert.manage'))" />
      <PagingView v-else-if="page === 'paging' && can('paging.send')" />
      <ExtensionsView :key="routeKey" v-else-if="page === 'extensions' && can('extensions.edit')" />
      <DispatchView v-else-if="page === 'dispatch' && can('dispatcher.use')" />
      <OutboundStatsView v-else-if="page === 'outstats' && can('reports.view')" />
      <ForwardingView v-else-if="page === 'forwarding' && can('forwarding.edit')" />
      <DirectoryView :key="routeKey" v-else-if="page === 'directory' && can('extensions.edit')" />
      <PhonesView v-else-if="PHONE_PAGES.includes(page) && can('devices.edit')" :tab="page" />
      <RoutingView v-else-if="page === 'routing' && can('routes.edit')" />
      <NetSecView v-else-if="page === 'netsec' && (can('nodes.manage') || can('antifraud.view') || can('settings.edit'))" />
      <AntifraudView v-else-if="page === 'antifraud' && can('antifraud.view')" />
      <SoundsView v-else-if="page === 'sounds' && can('routes.edit')" />
      <CallflowView v-else-if="page === 'callflow' && can('routes.edit')" />
      <ConferenceOperatorView v-else-if="page === 'confop' && can('conferences.operate')" />
      <ConferencesView v-else-if="page === 'conferences' && (can('routes.edit') || can('conferences.operate'))" />
      <NumberingView v-else-if="page === 'numbering' && can('extensions.edit')" />
      <NodesView v-else-if="page === 'nodes' && can('nodes.manage')" />
      <BackupsView v-else-if="page === 'backups' && can('nodes.manage')" />
      <MaintenanceView v-else-if="page === 'maintenance' && can('nodes.manage')" />
      <EventsView v-else-if="page === 'events' && (can('audit.view') || can('settings.edit'))" />
      <SettingsView v-else-if="page === 'settings' && can('settings.edit')" />
      <UsersView v-else-if="page === 'users' && can('users.manage')" />
      <p v-else class="muted">Для вашей роли пока нет доступных разделов.</p>
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, reactive, ref, watch } from "vue";
import GlobalSearch from "../components/GlobalSearch.vue";
import IdleLogout from "../components/IdleLogout.vue";
import TotpPanel from "../components/TotpPanel.vue";
import NetChangeBar from "../components/NetChangeBar.vue";
import FirewallBar from "../components/FirewallBar.vue";
import Brand from "../components/Brand.vue";
import { api, type EventSummary } from "../api";
import { can, logout, session } from "../session";
import CallsView from "./CallsView.vue";
import RecordingsView from "./RecordingsView.vue";
import MonitorView from "./MonitorView.vue";
import StationDot from "../components/StationDot.vue";
import { refreshOverview } from "../stationStatus";
import EventsView from "./EventsView.vue";
import BackupsView from "./BackupsView.vue";
import MaintenanceView from "./MaintenanceView.vue";
import NodesView from "./NodesView.vue";
import ReportsView from "./ReportsView.vue";
import PagingView from "./PagingView.vue";
import AlertView from "./AlertView.vue";
import QualityView from "./QualityView.vue";
import TranscriptsView from "./TranscriptsView.vue";
import QueueReportsView from "./QueueReportsView.vue";
import VoicemailView from "./VoicemailView.vue";
import WallboardView from "./WallboardView.vue";
import PhonesView from "./PhonesView.vue";
import DirectoryView from "./DirectoryView.vue";
import SoundsView from "./SoundsView.vue";
import OutboundStatsView from "./OutboundStatsView.vue";
import DispatchView from "./DispatchView.vue";
import ForwardingView from "./ForwardingView.vue";
import ExtensionsView from "./ExtensionsView.vue";
import NumberingView from "./NumberingView.vue";
import AntifraudView from "./AntifraudView.vue";
import CallflowView from "./CallflowView.vue";
import ConferencesView from "./ConferencesView.vue";
import ConferenceOperatorView from "./ConferenceOperatorView.vue";
import RoutingView from "./RoutingView.vue";
import SettingsView from "./SettingsView.vue";
import UsersView from "./UsersView.vue";
import NetSecView from "./NetSecView.vue";

const page = ref("");
const routeKey = ref("");
const PHONE_PAGES = ["devices", "models", "firmware", "phoneprofiles", "keytemplates"];
const menuOpen = ref(false); // на узком экране меню свёрнуто и раскрывается кнопкой
const totpOpen = ref(false);

// ---- группы бокового меню: сворачиваются, раскрыта группа текущей страницы ----
const GROUP_OF: Record<string, string> = {"calls": "Работа", "recordings": "Работа", "reports": "Работа", "outstats": "Работа", "dispatch": "Работа", "paging": "Работа", "alert": "Работа", "quality": "Работа", "transcripts": "Работа", "queuereports": "Работа", "voicemail": "Работа", "extensions": "Номерной план", "numbering": "Номерной план", "directory": "Номерной план", "forwarding": "Номерной план", "devices": "Телефоны", "phoneprofiles": "Телефоны", "models": "Телефоны", "firmware": "Телефоны", "routing": "Маршрутизация", "callflow": "Маршрутизация", "sounds": "Маршрутизация", "conferences": "Конференции", "confop": "Конференции", "antifraud": "Безопасность", "netsec": "Безопасность", "users": "Безопасность", "events": "Система", "nodes": "Система", "backups": "Система", "maintenance": "Система", "settings": "Система"};
const MENU_KEY = "nodus.menu";
function savedMenu(): Record<string, boolean> {
  try { return JSON.parse(localStorage.getItem(MENU_KEY) || "{}"); } catch { return {}; }
}
const menuState = reactive<Record<string, boolean>>(savedMenu());
const isOpen = (g: string) => menuState[g] !== false && (menuState[g] === true || GROUP_OF[page.value] === g);
// Сколько ссылок группы видно пользователю: у группы из одного пункта заголовок-спойлер не нужен
const PAGE_ALLOWED: Record<string, () => boolean> = { netsec: () => can('nodes.manage') || can('antifraud.view') || can('settings.edit'), monitor: () => can('reports.view'), calls: () => can('reports.view'), recordings: () => can('recordings.listen'), reports: () => can('reports.view'), outstats: () => can('reports.view'), dispatch: () => can('dispatcher.use'), paging: () => can('paging.send'), queuereports: () => can('reports.view'), quality: () => can('reports.view'), transcripts: () => can('recordings.listen'), alert: () => can('alert.send') || can('alert.manage'), voicemail: () => can('voicemail.listen') || can('extensions.edit'), extensions: () => can('extensions.edit'), numbering: () => can('extensions.edit'), directory: () => can('extensions.edit'), forwarding: () => can('forwarding.edit'), devices: () => can('devices.edit'), models: () => can('devices.edit'), firmware: () => can('devices.edit'), routing: () => can('routes.edit'), callflow: () => can('routes.edit'), sounds: () => can('routes.edit'), conferences: () => can('routes.edit') || can('conferences.operate'), confop: () => can('conferences.operate'), antifraud: () => can('antifraud.view'), users: () => can('users.manage'), events: () => can('audit.view') || can('settings.edit'), nodes: () => can('nodes.manage'), backups: () => can('nodes.manage'), maintenance: () => can('nodes.manage'), settings: () => can('settings.edit') };
const groupSize = (g: string) => Object.keys(GROUP_OF).filter((p) => GROUP_OF[p] === g && PAGE_ALLOWED[p]?.()).length;
const showGroup = (g: string) => groupSize(g) <= 1 || isOpen(g);
function toggle(g: string) {
  menuState[g] = !isOpen(g);
  try { localStorage.setItem(MENU_KEY, JSON.stringify(menuState)); } catch { /* без запоминания */ }
}
watch(page, (p) => { if (GROUP_OF[p]) menuState[GROUP_OF[p]] = true; }); // открываем группу страницы
watch(page, () => { totpOpen.value = false; }); // панель закрывается при переходе на другую страницу
const ROLES: Record<string, string> = {
  administrator: "Администратор", operator: "Оператор", dispatcher: "Диспетчер", auditor: "Аудитор",
  conference_operator: "Оператор конференций",
};
const roleLabel = computed(() => ROLES[session.role] ?? session.role);

function readHash() {
  routeKey.value = location.hash;
  menuOpen.value = false;
  let wanted = location.hash.replace(/^#\//, "").split("?")[0] ?? "";
  if (wanted === "lists") wanted = "antifraud"; // списки теперь вкладка антифрода
  page.value = wanted || (can("extensions.edit") ? "extensions"
    : can("conferences.operate") ? "confop" : can("reports.view") ? "calls"
    : can("dispatcher.use") ? "dispatch" : "users");
}
const openEvents = ref(0);
let timer: number | undefined;
async function pollEvents() {
  if (!can("audit.view")) return;
  refreshOverview();
  try { openEvents.value = (await api<EventSummary>("GET", "/api/events/summary")).open; } catch { /* не мешаем работе */ }
}
onMounted(() => {
  readHash(); window.addEventListener("hashchange", readHash);
  pollEvents(); timer = window.setInterval(pollEvents, 30000);
});
onUnmounted(() => { window.removeEventListener("hashchange", readHash); window.clearInterval(timer); });
</script>

<style scoped>
.layout { display: flex; flex-wrap: wrap; min-height: 100vh; }
.side { flex: 0 0 248px; background: var(--surface); border-right: 1px solid var(--border);
  padding: 20px 16px; display: flex; flex-direction: column; gap: 24px; }
.brand :deep(.name) { font-size: 20px; }
.ic { flex: none; }
nav { display: flex; flex-direction: column; gap: 4px; flex: 1; }
.grp:not(:first-child) { margin-top: 8px; }
.grp .links { display: flex; flex-direction: column; gap: 4px; }
.group { width: 100%; display: flex; justify-content: space-between; align-items: center; min-height: 44px;
  font-size: 14px; font-weight: 600; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em;
  padding: 0 12px; background: none; border: 0; cursor: pointer; text-align: left; }
.group:hover { color: var(--text); }
.chev { font-size: 18px; }
nav a { min-height: 40px; display: flex; align-items: center; gap: 12px; padding: 0 12px; border-radius: 8px;
  color: var(--text); text-decoration: none; }
nav a.on { background: var(--soft); color: var(--primary); font-weight: 600; }
.badge { margin-left: auto; min-width: 22px; padding: 1px 7px; border-radius: 11px; background: var(--primary);
  color: var(--on-primary); font-size: 12px; text-align: center; }
.me { display: flex; flex-direction: column; gap: 6px; }
.who { font-weight: 600; }
.role { font-size: 13px; }
.main { flex: 999 1 560px; min-width: 0; padding: 24px 32px; display: flex; flex-direction: column; gap: 20px; }
.top { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.burger { display: none; }
@media (max-width: 720px) {
  .side { flex-basis: 100%; border-right: 0; border-bottom: 1px solid var(--border); padding: 10px 16px;
    gap: 12px; position: sticky; top: 0; z-index: 5; max-height: 100vh; overflow-y: auto; }
  .burger { display: inline-flex; align-items: center; min-width: 44px; }
  .side nav, .side .me { display: none; }
  .side.open nav, .side.open .me { display: flex; }
  nav a { min-height: 44px; }
  .main { padding: 16px; }
}
</style>
