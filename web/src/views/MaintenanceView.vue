<template>
  <header class="head">
    <div>
      <h1>Обслуживание</h1>
      <div class="muted sub">Журналы, трассировка SIP, сеть и время ОС, службы, запросы Asterisk, обновление и сертификаты</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button v-for="t in TABS" :key="t.id" :title="TAB_TIPS[t.id]" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.label }}</button>
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <section v-if="tab === 'log'" class="card pad" aria-label="Системный журнал">
    <div class="filters">
      <label class="field">Журнал
        <select title="Какой журнал показать: Asterisk, портал или фоновая служба (расшифровка, копии, звонки)" v-model="logSource" aria-label="Источник журнала">
          <option value="asterisk">Asterisk</option>
          <option value="nodus">Служба NodusPBX (портал)</option>
          <option value="agi">Фоновая служба (расшифровка, копии, звонки)</option>
        </select>
      </label>
      <label class="field">Уровень
        <select title="Показывать только строки выбранного уровня важности" v-model="logLevel" aria-label="Уровень">
          <option value="">Все</option>
          <template v-if="logSource === 'asterisk'"><option v-for="l in LEVELS" :key="l" :value="l">{{ l }}</option></template>
          <template v-else><option value="ERROR">Только ошибки</option><option value="WARNING">Предупреждения и ошибки</option></template>
        </select>
      </label>
      <label class="field">Содержит
        <input title="Оставить только строки с этим текстом, например номер или IP-адрес; Enter — показать" v-model="logContains" maxlength="200" placeholder="номер, слово, адрес" @keyup.enter="loadLog" />
      </label>
      <label class="field">Строк
        <input title="Сколько последних строк журнала загрузить, от 10 до 2000" v-model.number="logLines" type="number" min="10" max="2000" class="num" />
      </label>
      <button title="Загрузить конец журнала с учётом выбранных фильтров" class="primary" :disabled="busy" @click="loadLog">Показать</button>
    </div>
    <pre class="logbox mono" aria-label="Строки журнала">{{ logText || "Нажмите «Показать»" }}</pre>
    <p class="muted small">Показан конец журнала (последние строки, не больше выбранного числа). Фильтры применяются к этим строкам.</p>
  </section>

  <SyslogPanel v-if="tab === 'log'" />

  <UpdateTab v-if="tab === 'update'" />
  <CertsTab v-if="tab === 'certs'" />
  <OsTab v-if="tab === 'os'" />
  <ServicesTab v-if="tab === 'services'" />
  <AsteriskTab v-if="tab === 'asterisk'" />
  <ConfigTab v-if="tab === 'config'" />
  <ResourcesTab v-if="tab === 'resources'" />

  <section v-if="tab === 'support'" class="panel" aria-label="Отчёт для поддержки">
    <h2>Отчёт для поддержки</h2>
    <p class="muted small">Один файл со всем, что нужно, чтобы разобраться в проблеме: версия, диски, состояние служб, настройки станции, зарегистрированные телефоны, события, последние действия в портале и хвосты журналов Asterisk и NodusPBX. Пароли, ключи и токены в файл не попадают.</p>
    <div>
      <a class="btn primary" href="/api/maintenance/support-report" download title="Собрать и скачать отчёт одним файлом, чтобы отправить его в поддержку">Скачать отчёт</a>
    </div>
  </section>

  <section v-if="tab === 'trace'" class="card pad" aria-label="Трассировка SIP">
    <p v-if="state.on" role="status" class="ok">
      Трассировка включена{{ state.host ? ` для ${state.host}` : "" }}, осталось {{ left }}.
    </p>
    <p v-else class="muted">Трассировка выключена. При включении станция записывает все SIP-сообщения; это замедляет работу и забивает журнал, поэтому включайте на короткое время.</p>
    <div class="filters">
      <label class="field">Минут
        <input title="Через сколько минут трассировка выключится сама, от 1 до 240" v-model.number="minutes" type="number" min="1" max="240" class="num" :disabled="state.on" />
      </label>
      <label class="field">Только адрес (пусто — все)
        <input title="Записывать SIP только для этого IP-адреса, например 192.168.1.50; пусто — для всех" v-model="host" class="mono" placeholder="192.168.1.50" :disabled="state.on" />
      </label>
      <button title="Начать запись SIP-сообщений; нагружает станцию и растит журнал, включайте ненадолго" v-if="!state.on" class="primary" :disabled="busy" @click="start">Включить трассировку</button>
      <button title="Остановить запись SIP-сообщений; уже записанное останется доступным" v-else class="danger" :disabled="busy" @click="stop">Выключить</button>
    </div>
    <div class="filters">
      <label class="field">Найти в сообщениях
        <input title="Показать только сообщения с этим текстом, например Call-ID или номер; Enter — искать" v-model="traceContains" maxlength="200" placeholder="Call-ID, номер, метод" @keyup.enter="loadTrace" />
      </label>
      <button title="Перезагрузить записанные SIP-сообщения" :disabled="busy" @click="loadTrace">Обновить</button>
      <a title="Скачать записанную трассировку SIP текстовым файлом" class="btn" :href="downloadUrl" download="sip-trace.txt">Скачать</a>
    </div>
    <ol class="msgs" aria-label="SIP-сообщения">
      <li v-for="(m, i) in msgs" :key="i" :class="m.direction">
        <details>
          <summary>
            <span class="mono">{{ m.time }}</span>
            <b>{{ m.direction === "in" ? "← от" : "→ к" }} {{ m.peer }}</b>
            <span class="mono sum">{{ m.summary }}</span>
          </summary>
          <pre class="mono">{{ m.text }}</pre>
        </details>
      </li>
      <li v-if="!msgs.length" class="muted">Сообщений нет</li>
    </ol>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api, type SipMsg, type TraceState } from "../api";
import UpdateTab from "./UpdateTab.vue";
import CertsTab from "./CertsTab.vue";
import OsTab from "./OsTab.vue";
import ServicesTab from "./ServicesTab.vue";
import SyslogPanel from "../components/SyslogPanel.vue";
import AsteriskTab from "./AsteriskTab.vue";
import ConfigTab from "./ConfigTab.vue";
import ResourcesTab from "./ResourcesTab.vue";

const TAB_TIPS: Record<string, string> = {
  log: "Последние строки системных журналов Asterisk и NodusPBX",
  trace: "Запись и просмотр SIP-сообщений для поиска неисправностей",
  os: "Адрес, шлюз и DNS узла с автооткатом, имя хоста, часовой пояс и серверы времени",
  services: "Состояние служб узла и перезапуск кнопкой",
  asterisk: "Запросы к Asterisk только на чтение: регистрации, каналы, очереди, транспорты",
  certs: "Сертификат станции: самоподписанный, запрос в УЦ или свой; включение HTTPS портала",
  resources: "Память и открытые файлы служб станции, рост за сутки и пороги предупреждений о возможной утечке",
  config: "Выгрузка всей настройки станции одним зашифрованным файлом и загрузка её на эту или другую станцию",
  support: "Один файл с состоянием станции и журналами для поддержки, без паролей",
  update: "Обновление станции файлом, откат к прежней версии и состояние последней операции",
};
const TABS = [{ id: "log", label: "Журнал" }, { id: "trace", label: "Трассировка SIP" }, { id: "update", label: "Обновление" }, { id: "certs", label: "Сертификаты" }, { id: "os", label: "Система (ОС)" }, { id: "services", label: "Службы" }, { id: "asterisk", label: "Asterisk" }, { id: "resources", label: "Ресурсы" }, { id: "config", label: "Конфигурация" }, { id: "support", label: "Для поддержки" }];
const LEVELS = ["ERROR", "WARNING", "NOTICE", "VERBOSE", "DEBUG"];
const tab = ref("log");
const error = ref("");
const busy = ref(false);

const logSource = ref("asterisk");
const logLevel = ref("");
watch(logSource, () => { logLevel.value = ""; }); // уровни Asterisk и журнала служб разные
const logContains = ref("");
const logLines = ref(200);
const logText = ref("");

async function guard(fn: () => Promise<void>) {
  error.value = "";
  busy.value = true;
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const loadLog = () => guard(async () => {
  const q = new URLSearchParams({ source: logSource.value, lines: String(logLines.value),
    contains: logContains.value, level: logLevel.value });
  const r = await api<{ lines: string[] }>("GET", `/api/maintenance/log?${q}`);
  logText.value = r.lines.join("\n");
});

const state = ref<TraceState>({ on: false, seconds_left: 0 });
const msgs = ref<SipMsg[]>([]);
const minutes = ref(10);
const host = ref("");
const traceContains = ref("");
const left = computed(() => {
  const s = state.value.seconds_left;
  return s >= 60 ? `${Math.floor(s / 60)} мин ${s % 60} с` : `${s} с`;
});
const downloadUrl = computed(() => `/api/maintenance/trace/download?contains=${encodeURIComponent(traceContains.value)}`);
let timer: number | undefined;

const loadTrace = () => guard(async () => {
  const q = new URLSearchParams({ contains: traceContains.value });
  const r = await api<{ state: TraceState; messages: SipMsg[] }>("GET", `/api/maintenance/trace?${q}`);
  state.value = r.state;
  msgs.value = r.messages;
});
const start = () => guard(async () => {
  state.value = await api<TraceState>("POST", "/api/maintenance/trace/start", { minutes: minutes.value, host: host.value });
  msgs.value = [];
});
const stop = () => guard(async () => {
  state.value = await api<TraceState>("POST", "/api/maintenance/trace/stop");
  const r = await api<{ messages: SipMsg[] }>("GET", "/api/maintenance/trace");
  msgs.value = r.messages;
});
onMounted(() => {
  void loadTrace();
  timer = window.setInterval(() => { if (state.value.on && tab.value === "trace") void loadTrace(); }, 5000);
});
onBeforeUnmount(() => window.clearInterval(timer));
</script>

<style scoped>
.filters { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; }
.num { width: 96px; text-align: right; }
.logbox { margin: 0; max-height: 480px; overflow: auto; white-space: pre-wrap; word-break: break-all;
  background: var(--soft); border-radius: 8px; padding: 12px; font-size: 12px; }
.small { font-size: 13px; }
.msgs { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px;
  max-height: 520px; overflow: auto; }
.msgs li { border: 1px solid var(--border); border-radius: 8px; padding: 6px 10px; }
.msgs li.out { border-left: 4px solid var(--primary); }
.msgs li.in { border-left: 4px solid var(--amber); }
.msgs summary { cursor: pointer; display: flex; flex-wrap: wrap; gap: 4px 12px; align-items: baseline; }
.sum { color: var(--muted); }
.msgs pre { margin: 8px 0 0; white-space: pre-wrap; word-break: break-all; font-size: 12px; }
.btn { display: inline-flex; align-items: center; min-height: 40px; padding: 0 16px; border: 1px solid var(--border);
  border-radius: 8px; text-decoration: none; color: inherit; background: var(--surface); }
</style>
