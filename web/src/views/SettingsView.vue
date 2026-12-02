<template>
  <header v-if="!embedded" class="head">
    <div>
      <h1>{{ sectionOnly ? current.label : "Настройки станции" }}</h1>
      <div class="muted sub">Общие параметры, ёмкость, сеть и SIP. Параметры рабочих разделов доступны рядом с ними.</div>
    </div>
  </header>
  <ApplyBar v-if="!sectionOnly||tab==='phones'" :tick="applyTick" />
  <div v-if="!sectionOnly" class="tabs" role="tablist">
    <button :title="t.lead" v-for="t in visibleTabs" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="select(t.id)">{{ t.label }}</button>
  </div>
  <p v-if="dirty" role="status" class="alert">Есть несохранённые изменения</p>
  <p v-if="sectionOnly&&tab==='phones'" class="muted">Выдача настроек телефонам остаётся по HTTP. <a href="#/netsec" title="Открыть сети, которым разрешена выдача настроек телефонов">Сети телефонов</a> задаются в защите сети.</p>
  <section v-if="tab === 'disk'" class="card panel" aria-label="Состояние дисков">
    <div v-if="diskError" role="alert" class="alert">{{ diskError }}</div>
    <div v-for="p in disk?.partitions ?? []" :key="p.code" class="part">
      <div class="prow">
        <strong>{{ p.name }}</strong>
        <span class="muted mono">{{ p.path }}</span>
      </div>
      <template v-if="p.available">
        <div class="meter" role="progressbar" :aria-valuenow="p.percent" aria-valuemin="0" aria-valuemax="100"
          :aria-label="`${p.name}: занято ${p.percent} %`">
          <div :class="['fill', p.level]" :style="{ width: Math.min(100, p.percent) + '%' }"></div>
        </div>
        <div class="muted small">Занято {{ p.percent }} % · свободно {{ gb(p.free) }} из {{ gb(p.total) }}
          <span v-if="p.level === 'error'" class="lvl err">критично</span>
          <span v-else-if="p.level === 'warning'" class="lvl warn">мало места</span>
        </div>
      </template>
      <div v-else class="muted small">Раздел недоступен</div>
    </div>
    <div class="muted small" v-if="disk">
      Автоочистка записей: {{ disk.autoclean_enabled ? `с ${disk.autoclean_percent} % до ${disk.autoclean_target_percent} %, записи моложе ${disk.min_keep_days} сут. не удаляются` : "выключена" }}.
    </div>
    <div v-if="cleaned" role="status" class="ok-note">{{ cleaned }}</div>
    <div>
      <button title="Удалить старые записи разговоров, пока занятое место не опустится до целевого; удалённое не восстановить" type="button" class="danger" :disabled="cleaning" @click="cleanNow">Очистить записи сейчас</button>
    </div>
  </section>
  <section v-if="tab === 'rec'" class="card panel" aria-label="Политика записи">
    <h2>Что записывать</h2>
    <div class="muted">Режим задаётся отдельно для внутренних и внешних звонков. «Только выбранные» и «Все, кроме выбранных» работают по списку ниже: внутренний звонок попадает под список, если в нём участвует добавочный из списка; внешний — если он идёт через линию из списка или в нём участвует добавочный из списка. Запись конференций задаётся отдельно в настройках комнаты.</div>
    <div v-if="!policy?.enabled && policy" class="alert" role="note">Запись выключена общим выключателем (настройка recordings.enabled), режимы ниже не действуют.</div>
    <div v-if="policyError" role="alert" class="alert">{{ policyError }}</div>
    <template v-if="policy">
      <label class="setting-line">
        <span class="lbl">Внутренние звонки</span>
        <select title="Какие внутренние звонки записывать: все, никакие или только по списку ниже" v-model="policy.internal_mode" aria-label="Внутренние звонки">
          <option v-for="m in MODES" :key="m[0]" :value="m[0]">{{ m[1] }}</option>
        </select>
      </label>
      <label class="setting-line">
        <span class="lbl">Внешние звонки (через линии)</span>
        <select title="Какие внешние звонки через линии записывать: все, никакие или только по списку ниже" v-model="policy.external_mode" aria-label="Внешние звонки">
          <option v-for="m in MODES" :key="m[0]" :value="m[0]">{{ m[1] }}</option>
        </select>
      </label>
      <fieldset class="lst">
        <legend>Линии в списке <span class="muted">({{ policy.trunks.filter((t) => t.listed).length }})</span></legend>
        <label v-for="t in policy.trunks" :key="t.id" class="chk">
          <input :title="`Включить или исключить линию ${t.name} в списке записи`" type="checkbox" v-model="t.listed" /> {{ t.name }}
        </label>
        <div v-if="!policy.trunks.length" class="muted">Линий нет</div>
      </fieldset>
      <fieldset class="lst">
        <legend>Добавочные в списке <span class="muted">({{ policy.extensions.filter((e) => e.listed).length }})</span></legend>
        <input title="Фильтр списка добавочных по номеру или части имени" v-model="extFilter" type="search" placeholder="Номер или имя" aria-label="Поиск добавочного" />
        <div class="scroll">
          <label v-for="e in shownExts" :key="e.id" class="chk">
            <input :title="`Включить или исключить добавочный ${e.number} в списке записи`" type="checkbox" v-model="e.listed" /> <span class="mono">{{ e.number }}</span> {{ e.name }}
          </label>
          <div v-if="!shownExts.length" class="muted">Ничего не найдено</div>
        </div>
      </fieldset>
      <div v-if="policySaved" role="status" class="ok-note">Политика записи сохранена</div>
      <div><button title="Сохранить режимы записи и списки линий и добавочных; они действуют на новые звонки" type="button" class="primary" :disabled="policyBusy" @click="savePolicy">Сохранить политику</button></div>
    </template>
  </section>
  <form class="card panel" @submit.prevent="save">
    <div class="muted">{{ current.lead }}</div>
    <label v-for="f in current.fields" :key="f.key" class="setting-line">
      <span class="lbl">{{ f.label }}<span class="muted hint">{{ f.hint }}</span></span>
      <select :title="f.hint" v-if="opts(f)" :disabled="busy||!loaded" v-model="values[f.key]" :aria-label="f.label">
        <option v-for="c in opts(f)" :key="c[0]" :value="c[0]">{{ c[1] }}</option>
      </select>
      <input :title="f.hint" v-else :disabled="busy||!loaded" v-model="values[f.key]" :class="{ mono: f.number, num: f.number }"
        :inputmode="f.number ? 'numeric' : undefined" :aria-label="f.label" />
    </label>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="saved" role="status" class="ok-note">Сохранено</div>
    <div><button :title="['net','sip','phones'].includes(tab)?'Сохранить параметры; изменения портов требуют отдельного применения':'Сохранить параметры этого раздела'" class="primary" :disabled="busy||!loaded">Сохранить</button></div>
  </form>
  <BrandingPanel v-if="tab === 'gen'" />
  <section v-if="!sectionOnly" class="card panel"><h2>Настройки рабочих разделов</h2><p class="muted">Эти параметры перенесены к соответствующим функциям.</p><ul><li v-for="location in settingsLocations" :key="location.id"><a :href="can(location.permission)?location.href:`#/settings?section=${location.id}`" :title="`Открыть настройки: ${location.title}`">{{ location.title }}</a> · {{ location.owner }}</li></ul></section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { api, type DiskState, type RecPolicy, type SettingRow } from "../api";
import ApplyBar from "../components/ApplyBar.vue";
import BrandingPanel from "../components/BrandingPanel.vue";
import { loadBrand } from "../branding";
import { can, refresh } from "../session";
import {settingsLocations} from "../settingsLocations";
import {confirmDiscard,useUnsavedChanges} from "../unsavedChanges";
const props=defineProps<{section?:string;embedded?:boolean}>();
const emit=defineEmits<{dirty:[value:boolean]}>();

import { opts, type Field } from "../settingsFields";
const TABS: { id: string; label: string; lead: string; fields: Field[] }[] = [
  {
    id: "gen", label: "Общие", lead: "Название и региональные параметры станции.",
    fields: [
      { key: "station.name", label: "Название станции", hint: "Показывается в шапке и в письмах" },
      { key: "station.timezone", label: "Часовой пояс", tz: true, hint: "Выберите город; влияет на журнал и расписания" },
    ],
  },
  {
    id: "login", label: "Вход", lead: "Автовыход при бездействии и второй фактор. Автовыход действует на новые входы и открытые страницы.",
    fields: [
      { key: "auth.idle_timeout_minutes", label: "Автовыход при бездействии, минут", hint: "Если на странице ничего не делать, портал сам завершит сеанс; 0 — не выходить", number: true },
      { key: "auth.totp_allow_skip", label: "Второй фактор можно пропустить", hint: "Включено: при входе есть кнопка «Пропустить», а подключить второй фактор можно позже в меню «Второй фактор». Выключено: без второго фактора войти нельзя", bool: true },
    ],
  },
  {
    id: "cap", label: "Ёмкость", lead: "Распределение одновременных звонков между пулами. Сумма пулов не больше общего числа.",
    fields: [
      { key: "calls.max_concurrent", label: "Всего звонков", hint: "Одновременных вызовов на станции", number: true },
      { key: "paging.sip_pool", label: "Пул оповещения", hint: "Каналы, доступные для оповещения", number: true },
      { key: "calls.pool_regular", label: "Пул обычных звонков", hint: "Каналы для обычных разговоров", number: true },
      { key: "extensions.default_max_registrations", label: "Регистраций на номер", hint: "Сколько устройств на один номер по умолчанию", number: true },
    ],
  },
  {
    id: "net", label: "Сеть", lead: "Как станция слушает SIP и какой адрес сообщает абонентам вне локальных сетей (второй сетевой порт или NAT). Изменения вступают в силу после кнопки «Применить сейчас» вверху страницы (Asterisk перезапустится, разговоры на узле прервутся).",
    fields: [
      { key: "network.sip_bind", label: "Адрес SIP на станции", hint: "0.0.0.0 — все интерфейсы; конкретный адрес — только эта сеть" },
      { key: "network.local_nets", label: "Локальные сети", hint: "CIDR через запятую; для их абонентов внешний адрес не подставляется", list: true },
      { key: "network.wan_address", label: "Внешний адрес (WAN / NAT)", hint: "IPv4 для абонентов вне локальных сетей; пусто — не используется" },
      { key: "network.rtp_start", label: "RTP: начало диапазона", hint: "Порты голоса; на межсетевом экране открыть весь диапазон (UDP)", number: true },
      { key: "network.rtp_end", label: "RTP: конец диапазона", hint: "Нужно не меньше двух портов на каждый одновременный разговор", number: true },
    ],
  },
  {
    id: "sip", label: "SIP", lead: "Порты, сроки регистрации, таймеры сессий и метки DSCP. Сроки регистрации, таймеры, проверка телефонов, DSCP голоса и предел длительности применяются сразу; порты и DSCP сигнализации — после кнопки «Применить сейчас» вверху страницы (разговоры на узле прервутся). Внешний адрес для NAT задаётся на вкладке «Сеть». Порт, который получают телефоны, указан в настройках автонастройки телефонов и должен совпадать с портом UDP.",
    fields: [
      { key: "sip.udp_port", label: "Порт UDP", hint: "Обычно 5060", number: true },
      { key: "sip.tcp_port", label: "Порт TCP", hint: "0 — TCP выключен", number: true },
      { key: "sip.tls_port", label: "Порт TLS", hint: "Работает, если на станции есть сертификат; отличается от порта TCP", number: true },
      { key: "sip.reg_min", label: "Регистрация: минимум, с", hint: "Телефоны с меньшим сроком получают отказ", number: true },
      { key: "sip.reg_default", label: "Регистрация: по умолчанию, с", hint: "Если телефон не просит срок", number: true },
      { key: "sip.reg_max", label: "Регистрация: максимум, с", hint: "Больший срок урезается до этого", number: true },
      { key: "asterisk.qualify_seconds", label: "Проверка телефонов, с", hint: "Как часто станция проверяет доступность телефонов и линий; 0 — не проверять", number: true },
      { key: "sip.timers", label: "Таймеры сессий SIP", hint: "Помогают убирать «зависшие» вызовы после обрыва связи",
        choices: [["no", "Выключены"], ["yes", "По запросу"], ["forced", "Всегда"]] },
      { key: "sip.session_expires", label: "Период обновления сессии, с", hint: "От 90", number: true },
      { key: "sip.session_min_se", label: "Минимальный период обновления, с", hint: "От 90, не больше периода", number: true },
      { key: "sip.dscp_signaling", label: "DSCP сигнализации", hint: "Метка приоритета в сети; cs0 — без метки",
        choices: [["cs0", "cs0 (нет)"], ["cs3", "cs3"], ["af31", "af31"], ["cs5", "cs5"], ["af41", "af41"], ["ef", "ef"]] },
      { key: "sip.dscp_audio", label: "DSCP голоса", hint: "Обычно ef; cs0 — без метки",
        choices: [["cs0", "cs0 (нет)"], ["cs3", "cs3"], ["af31", "af31"], ["cs5", "cs5"], ["af41", "af41"], ["ef", "ef"]] },
      { key: "transfer.callerid_mode", label: "Номер при переводе вслепую", hint: "Что видит тот, кому переводят: номер звонившего или номер переводящего. Для внешних звонящих «переводящего» нужно, чтобы перевод на внешний номер шёл с правами переводящего",
        choices: [["original", "Номер звонившего"], ["transferrer", "Номер переводящего"]] },
      { key: "sip.send_pai", label: "Имя и номер в заголовке PAI", hint: "Кроме обычного заголовка From передавать имя и номер звонящего в P-Asserted-Identity. Включайте, если внешний шлюз или оператор берёт имя оттуда; внутренние имена при этом уходят наружу",
        choices: [["no", "Нет"], ["yes", "Да"]] },
      { key: "calls.max_duration_seconds", label: "Предел длительности вызова, с", hint: "Защита от зависших звонков (10800 — три часа); 0 — без предела", number: true },
    ],
  },
  {
    id: "phones", label: "Телефоны", lead: "Как телефоны получают настройки по MAC и справочник. Сети, из которых выдаются настройки, задаются в разделе «Защита сети».",
    fields: [
      { key: "provisioning.enabled", label: "Выдача настроек телефонам", hint: "Выключено — телефоны получают отказ", bool: true,
        choices: [["true", "Включена"], ["false", "Выключена"]] },
      { key: "provisioning.sip_server", label: "Адрес SIP-сервера", hint: "Что получают телефоны: имя или IP" },
      { key: "provisioning.sip_port", label: "Порт SIP", hint: "Обычно 5060", number: true },
      { key: "provisioning.ntp_server", label: "Сервер времени", hint: "Можно оставить пустым" },
      { key: "provisioning.base_url", label: "HTTP-адрес автонастройки", hint: "Например http://10.0.0.5:8000; отдельная HTTP-служба телефонов, HTTPS портала на неё не влияет" },
      { key: "provisioning.http_port", label: "Порт HTTP-автонастройки", hint: "После изменения обновите адрес выше и DHCP option 66, затем примените сетевые настройки", number: true },
    ],
  },
  {
    id: "page", label: "Оповещение", lead: "Параметры вызовов и групповой рассылки (multicast) для оповещения.",
    fields: [
      { key: "paging.timeout", label: "Сколько звонить на телефон, с", hint: "От 5 до 120", number: true },
      { key: "paging.multicast_address", label: "Адрес multicast", hint: "Например 224.0.1.75; пусто — групповая рассылка выключена" },
      { key: "paging.multicast_port", label: "Порт multicast", hint: "Тот же, что настроен на телефонах", number: true },
      { key: "paging.multicast_ttl", label: "TTL multicast", hint: "Сколько сетевых переходов проходит поток (1 — только своя сеть)", number: true },
    ],
  },
  {
    id: "rec", label: "Записи", lead: "Хранение записей разговоров.",
    fields: [
      { key: "recordings.retention_days", label: "Срок хранения, суток", hint: "Старые записи удаляются автоматически", number: true },
      { key: "recordings.sync_seconds", label: "Копирование на второй узел, секунд", hint: "Как часто главный узел отдаёт новые записи резервному; 0 — не копировать", number: true },
    ],
  },
  {
    id: "vm", label: "Голосовая почта", lead: "Где хранятся голосовые сообщения, сколько и как долго.",
    fields: [
      { key: "voicemail.dir", label: "Папка сообщений", hint: "Абсолютный путь; пишет Asterisk, читает портал" },
      { key: "voicemail.keep_days", label: "Срок хранения, суток", hint: "Старые сообщения удаляются автоматически", number: true },
      { key: "voicemail.max_seconds", label: "Длительность сообщения, секунд", hint: "Запись обрывается по истечении времени", number: true },
    ],
  },
  {
    id: "queues", label: "Очереди", lead: "Уровень сервиса для отчётов по очередям и недельное письмо.",
    fields: [
      { key: "queues.sla_seconds", label: "SLA: ответить за, секунд", hint: "Звонок считается обслуженным вовремя, если ответили за это время", number: true },
      { key: "queues.report_email", label: "Недельный отчёт на почту", hint: "Адреса через запятую; по понедельникам с 8:00 уходят итоги прошлой недели; пусто — не слать" },
    ],
  },
  {
    id: "quality", label: "Качество связи", lead: "Пороги, выше которых звонок считается плохим.",
    fields: [
      { key: "quality.loss_pct", label: "Потери пакетов, %", hint: "Выше — звонок с плохим качеством", number: true },
      { key: "quality.jitter_ms", label: "Джиттер, мс", hint: "Выше — звонок с плохим качеством", number: true },
      { key: "quality.rtt_ms", label: "Задержка туда-обратно, мс", hint: "Выше — звонок с плохим качеством", number: true },
    ],
  },
  {
    id: "disk", label: "Диск", lead: "Контроль свободного места на узле и автоочистка записей. Предупреждения попадают в центр событий.",
    fields: [
      { key: "disk.check_seconds", label: "Проверять диск, секунд", hint: "0 — не проверять", number: true },
      { key: "disk.warn_percent", label: "Предупреждение, занято %", hint: "Событие уровня «предупреждение»", number: true },
      { key: "disk.critical_percent", label: "Ошибка, занято %", hint: "Событие уровня «ошибка»; больше порога предупреждения", number: true },
      { key: "disk.db_path", label: "Папка данных базы", hint: "Раздел с этой папкой проверяется; пусто — не проверять" },
      { key: "disk.autoclean_enabled", label: "Автоочистка записей", hint: "Когда раздел записей заполнен, удалять самые старые записи этого узла (сначала уже отправленные в архив)", bool: true,
        choices: [["true", "Включена"], ["false", "Выключена"]] },
      { key: "disk.autoclean_percent", label: "Начинать очистку, занято %", hint: "Раздел записей", number: true },
      { key: "disk.autoclean_target_percent", label: "Чистить до, занято %", hint: "Меньше порога начала очистки", number: true },
      { key: "disk.min_keep_days", label: "Не удалять записи моложе, суток", hint: "Защита свежих записей; 0 — без защиты", number: true },
    ],
  },
  {
    id: "events", label: "События", lead: "Контроль линий и телефонов, срок хранения закрытых событий.",
    fields: [
      { key: "monitoring.trunk_check_seconds", label: "Проверять линии, секунд", hint: "Автоматическая проверка связи с провайдером; 0 — не проверять", number: true },
      { key: "monitoring.phone_offline_minutes", label: "Телефон не отвечает дольше, минут", hint: "Событие по добавочному, который уже был в сети, а потом пропал; 0 — не следить", number: true },
      { key: "monitoring.phones_drop_percent", label: "Пропала регистрация у, % телефонов", hint: "Событие, если за 5 минут столько телефонов разом перестали отвечать (сбой сети или коммутатора); 0 — не следить", number: true },
      { key: "security.fail_burst", label: "Неудачных входов за 5 минут до события", hint: "Событие о подборе пароля к порталу; 0 — не следить", number: true },
      { key: "logs.warn_mb", label: "Журналы станции больше, МБ", hint: "Событие, если журналы Asterisk и системы разрослись; 0 — не следить", number: true },
      { key: "events.retention_days", label: "Хранить закрытые события, суток", hint: "Открытые события не удаляются", number: true },
    ],
  },
];

const requested=props.section??new URLSearchParams(window.location.hash.split("?")[1]).get("section")??"";
const sectionOnly=TABS.some(t=>t.id===requested);
const visibleTabs=TABS.filter(t=>!settingsLocations.some(location=>location.id===t.id));
const tab = ref(sectionOnly?requested:"gen");
const loaded=ref(false);
const current = computed(() => TABS.find((t) => t.id === tab.value)!);
const values = reactive<Record<string, string>>({});
const original = reactive<Record<string, unknown>>({});
const error = ref("");
const saved = ref(false);
const applyTick = ref(0);
const busy = ref(false);

async function load() {
  try {
    const rows = await api<SettingRow[]>("GET", "/api/settings");
    for (const r of rows) {
      original[r.key] = r.value;
      values[r.key] = Array.isArray(r.value) ? r.value.join(", ") : String(r.value ?? "");
    }
    loaded.value=true;
    if(tab.value==="rec")await loadPolicy();
    if(tab.value==="disk")await loadDisk();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function show(key: string): string {
  const v = original[key];
  return Array.isArray(v) ? v.join(", ") : String(v ?? "");
}

const disk = ref<DiskState | null>(null);
const diskError = ref("");
const cleaned = ref("");
const cleaning = ref(false);
const gb = (b: number) => (b >= 2 ** 30 ? (b / 2 ** 30).toFixed(1) + " ГБ" : Math.round(b / 2 ** 20) + " МБ");

async function loadDisk() {
  diskError.value = "";
  try {
    disk.value = await api<DiskState>("GET", "/api/disk");
  } catch (e) {
    diskError.value = (e as Error).message;
  }
}

async function cleanNow() {
  if (!window.confirm("Удалить самые старые записи этого узла до целевого заполнения диска? Это необратимо.")) return;
  cleaning.value = true;
  cleaned.value = "";
  diskError.value = "";
  try {
    const r = await api<{ deleted: number; bytes: number }>("POST", "/api/disk/autoclean", { confirm: true });
    cleaned.value = r.deleted ? `Удалено записей: ${r.deleted} (${gb(r.bytes)})` : "Удалять нечего: занято меньше целевого значения или остались только свежие записи";
    await loadDisk();
  } catch (e) {
    diskError.value = (e as Error).message;
  } finally {
    cleaning.value = false;
  }
}

const MODES: [string, string][] = [
  ["all", "Все звонки"], ["none", "Не записывать"], ["selected", "Только выбранные"], ["except", "Все, кроме выбранных"],
];
const policy = ref<RecPolicy | null>(null);
const policyBaseline=ref("");
const policyError = ref("");
const policySaved = ref(false);
const policyBusy = ref(false);
const extFilter = ref("");
const shownExts = computed(() => {
  const q = extFilter.value.trim().toLowerCase();
  const all = policy.value?.extensions ?? [];
  return (q ? all.filter((e) => e.number.includes(q) || e.name.toLowerCase().includes(q)) : all).slice(0, 300);
});

async function loadPolicy() {
  policyError.value = "";
  policySaved.value = false;
  try {
    policy.value = await api<RecPolicy>("GET", "/api/recording-policy");
    policyBaseline.value=JSON.stringify(policy.value);
  } catch (e) {
    policyError.value = (e as Error).message;
  }
}

async function savePolicy() {
  if (!policy.value) return;
  policyBusy.value = true;
  policyError.value = "";
  policySaved.value = false;
  try {
    policy.value = await api<RecPolicy>("PUT", "/api/recording-policy", {
      internal_mode: policy.value.internal_mode,
      external_mode: policy.value.external_mode,
      extension_ids: policy.value.extensions.filter((e) => e.listed).map((e) => e.id),
      trunk_ids: policy.value.trunks.filter((t) => t.listed).map((t) => t.id),
    });
    policyBaseline.value=JSON.stringify(policy.value);
    policySaved.value = true;
  } catch (e) {
    policyError.value = (e as Error).message;
  } finally {
    policyBusy.value = false;
  }
}

const dirty=computed(()=>loaded.value&&(current.value.fields.some(f=>(values[f.key]??"").trim()!==show(f.key))||!!policyBaseline.value&&JSON.stringify(policy.value)!==policyBaseline.value));
const leaving=computed(()=>dirty.value||busy.value||policyBusy.value);
useUnsavedChanges(leaving);
watch(dirty,value=>emit("dirty",value));

function select(id: string) {
  if(id===tab.value||busy.value||policyBusy.value)return;
  if(dirty.value&&!confirmDiscard())return;
  policy.value=null;policyBaseline.value="";
  tab.value = id;
  if (id === "rec") void loadPolicy();
  if (id === "disk") void loadDisk();
  error.value = "";
  saved.value = false;
  for (const f of current.value.fields) values[f.key] = show(f.key);
}

async function save() {
  error.value = "";
  saved.value = false;
  const out: Record<string, unknown> = {};
  for (const f of current.value.fields) {
    const text = (values[f.key] ?? "").trim();
    if (f.bool) {
      if ((text === "true") !== original[f.key]) out[f.key] = text === "true";
    } else if (f.list) {
      const items = text.split(/[,;\s]+/).filter(Boolean);
      if (JSON.stringify(items) !== JSON.stringify(original[f.key])) out[f.key] = items;
    } else if (f.number) {
      if (!/^\d+$/.test(text)) {
        error.value = `«${f.label}»: нужно целое число`;
        return;
      }
      if (Number(text) !== original[f.key]) out[f.key] = Number(text);
    } else if (text !== original[f.key]) {
      out[f.key] = text;
    }
  }
  if (!Object.keys(out).length) {
    saved.value = true;
    return;
  }
  busy.value = true;
  try {
    await api("PUT", "/api/settings", { values: out });
    Object.assign(original, out);
    for (const f of current.value.fields) values[f.key] = show(f.key);
    saved.value = true;
    applyTick.value++;
    await refresh();
    if ("station.name" in out) await loadBrand();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.lbl { display: flex; flex-direction: column; gap: 2px; }
.hint { font-size: 13px; }
.num { width: 120px; text-align: right; }
.part { display: flex; flex-direction: column; gap: 6px; }
.prow { display: flex; flex-wrap: wrap; gap: 4px 12px; justify-content: space-between; align-items: baseline; }
.meter { height: 10px; border-radius: 5px; background: var(--soft); overflow: hidden; }
.fill { height: 100%; background: var(--primary); }
.fill.warning { background: var(--amber); }
.fill.error { background: var(--err); }
.small { font-size: 13px; }
.lst { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; display: flex; flex-direction: column; gap: 6px; }
.lst legend { padding: 0 6px; font-weight: 600; }
.chk { display: flex; gap: 8px; align-items: center; min-height: 32px; }
.chk input { min-height: 0; width: 18px; height: 18px; }
.scroll { max-height: 240px; overflow: auto; display: flex; flex-direction: column; }
.lvl { margin-left: 8px; font-weight: 600; }
.lvl.err { color: var(--err); }
.lvl.warn { color: var(--warn-fg); }
</style>
