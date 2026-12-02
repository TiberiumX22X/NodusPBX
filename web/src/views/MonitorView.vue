<template>
  <header class="head">
    <div>
      <h1>Главная</h1>
      <div class="muted sub">Состояние добавочных и звонки сейчас · {{ live ? "обновляется сразу, как что-то изменилось" : "обновляется каждые 5 секунд" }}</div>
    </div>
    <div class="bar"><span class="muted small">{{ updated ? `Обновлено ${updated}` : "" }}</span></div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <p v-if="can('nodes.manage')"><a href="#/readiness" title="Открыть общую проверку настроек АТС без звонков и изменений">Проверить готовность АТС</a></p>
  <StationCard v-if="can('audit.view')" />

  <div v-if="data" class="stats">
    <section class="card stat" title="Сколько добавочных сейчас зарегистрировано; в скобках — всего включённых"><div class="n">{{ data.summary.online }}<span class="of"> из {{ data.summary.extensions - data.summary.disabled }}</span></div><div class="muted">добавочных в сети</div></section>
    <section class="card stat" title="Разговоры, которые идут в эту минуту"><div class="n">{{ data.summary.calls_now }}</div><div class="muted">звонков сейчас</div></section>
    <section class="card stat" title="Входящие звонки с 00:00, на которые никто не ответил"><div class="n">{{ data.summary.missed_today }}</div><div class="muted">пропущено сегодня</div></section>
    <section class="card stat" title="Все звонки с 00:00: внутренние, входящие и исходящие"><div class="n">{{ data.summary.calls_today }}</div><div class="muted">звонков сегодня</div></section>
    <section class="card stat" title="Доля пропущенных среди входящих звонков с 00:00"><div class="n">{{ data.summary.missed_share_today }}<span class="of"> %</span></div><div class="muted">доля пропущенных сегодня</div></section>
    <section class="card stat" title="Все звонки с понедельника 00:00"><div class="n">{{ data.summary.calls_week }}</div><div class="muted">звонков с понедельника (пропущено {{ data.summary.missed_week }})</div></section>
    <section class="card stat" title="Наибольшее число разговоров одновременно с 00:00"><div class="n">{{ data.summary.peak_today }}</div><div class="muted">пик одновременных звонков сегодня<span v-if="data.summary.peak_today_at"> (в {{ data.summary.peak_today_at }})</span></div></section>
    <section class="card stat" title="Исходящие и переадресованные наружу звонки на номера за границей с 00:00; подробности в разделе «Исходящие»"><div class="n">{{ data.summary.abroad_today }}</div><div class="muted">исходящих за рубеж сегодня</div></section>
    <section class="card stat" title="Звонки на платные номера 8-809 с 00:00; подробности в разделе «Исходящие»"><div class="n">{{ data.summary.premium_today }}</div><div class="muted">исходящих на платные номера сегодня</div></section>
    <section class="card stat" title="Звонки на мобильные номера с 00:00; подробности в разделе «Исходящие»"><div class="n">{{ data.summary.mobile_today }}</div><div class="muted">исходящих на мобильные сегодня</div></section>
    <section v-if="can('antifraud.view')" class="card stat" title="События антифрода с 00:00; подробности в разделе «Антифрод»"><div class="n">{{ data.summary.fraud_today }}</div><div class="muted">подозрительных звонков сегодня (отклонено или помечено: {{ data.summary.fraud_blocked_today }})</div></section>
  </div>

  <section v-if="data" class="card">
    <h2 class="pad">Звонки сегодня по часам</h2>
    <div class="hours" role="img" :aria-label="`Звонки сегодня по часам, всего ${hoursTotal}`">
      <div v-for="(n, h) in data.summary.hours_today" :key="h" class="col" :title="`${two(h)}:00–${two(h + 1)}:00 — звонков: ${n}`">
        <div class="plot"><div class="bar" :style="{ height: hoursMax ? Math.max(n ? 4 : 0, Math.round((100 * n) / hoursMax)) + '%' : '0%' }"></div></div>
        <div class="lbl">{{ h % 3 === 0 ? two(h) : "" }}</div>
      </div>
    </div>
  </section>

  <section v-if="data && data.summary.top_week.length" class="card">
    <h2 class="pad">Самые занятые добавочные с понедельника</h2>
    <div class="scroll">
      <table aria-label="Самые занятые добавочные">
        <thead><tr><th>Место</th><th>Номер</th><th>Имя</th><th>Звонков</th></tr></thead>
        <tbody>
          <tr v-for="(t, i) in data.summary.top_week" :key="t.number" :title="`Добавочный ${t.number}: ${t.calls} звонков с понедельника`">
            <td>{{ i + 1 }}</td><td class="mono">{{ t.number }}</td><td>{{ t.name === t.number ? "—" : t.name }}</td><td>{{ t.calls }}</td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>

  <section v-if="data" class="card scroll">
    <h2 class="pad">Звонки сейчас</h2>
    <p v-if="!data.calls.length" class="muted pad">Сейчас звонков нет</p>
    <table v-else>
      <thead><tr><th>Откуда</th><th>Куда</th><th>Тип</th><th>Идёт</th><th v-if="can('calls.monitor')">Подключиться</th></tr></thead>
      <tbody>
        <tr v-for="c in data.calls" :key="c.id">
          <td class="mono">{{ c.caller }}</td><td class="mono">{{ c.callee }}</td>
          <td>{{ DIR[c.direction] ?? c.direction }}</td><td class="nowrap">{{ dur(elapsed(c)) }}</td>
          <td v-if="can('calls.monitor')">
            <button :title="`Открыть окно подключения к разговору ${c.caller} — ${c.callee}`" class="mini" :aria-label="`Подключиться к разговору ${c.caller} — ${c.callee}`" @click="openSpy(c)">Подключиться</button>
          </td>
        </tr>
      </tbody>
    </table>
  </section>

  <section v-if="data" class="card">
    <div class="pad top">
      <h2>Добавочные</h2>
      <div class="chips" aria-label="Состояние">
        <button :title="`Показать добавочные в состоянии «${s.title}»`" v-for="s in filters" :key="s.id" :aria-pressed="state === s.id"
          :class="['mini', { on: state === s.id }]" @click="state = s.id">{{ s.title }} ({{ count(s.id) }})</button>
      </div>
      <input title="Фильтр списка добавочных по номеру или части имени" v-model="q" aria-label="Поиск по номеру или имени" placeholder="Номер или имя" />
    </div>
    <div class="scroll">
      <table>
        <thead><tr><th>Номер</th><th>Имя</th><th>Состояние</th><th>Регистраций</th><th>Телефон</th></tr></thead>
        <tbody>
          <template v-for="e in visible" :key="e.number">
            <tr>
              <td class="mono">{{ e.number }}</td><td>{{ e.name }}</td>
              <td><span class="dot" :style="{ background: COLOR[e.state] }"></span>{{ STATE[e.state] }}</td>
              <td>
                <template v-if="e.registrations > 1">
                  <button :title="`У ${e.number} несколько регистраций: показать, с каких адресов и на сколько они действуют`" class="mini" :aria-expanded="opened.has(e.number)" @click="toggleRegs(e.number)">{{ e.registrations }} · {{ opened.has(e.number) ? "Скрыть" : "Подробнее" }}</button>
                </template>
                <template v-else>{{ e.registrations || "—" }}</template>
              </td>
              <td class="muted small">{{ e.user_agent || "—" }}<span v-if="e.address"> · <PhoneIp :value="e.address" /></span></td>
            </tr>
            <tr v-if="opened.has(e.number)" class="regs">
              <td colspan="5">
                <table aria-label="Регистрации добавочного">
                  <thead><tr><th>Адрес телефона</th><th>Контакт</th><th>Телефон</th><th>Действует ещё</th></tr></thead>
                  <tbody>
                    <tr v-for="(c, i) in e.contacts" :key="i">
                      <td class="nowrap"><PhoneIp :value="c.address" /></td><td class="mono small">{{ c.uri }}</td>
                      <td class="small">{{ c.user_agent || "—" }}</td><td class="nowrap">{{ expires(c.expires_in) }}</td>
                    </tr>
                  </tbody>
                </table>
                <p class="muted small">Несколько регистраций бывают, когда телефон перезагрузился или сменил порт: старая запись исчезнет сама, когда выйдет её срок. Сколько регистраций допускается на добавочный, задаётся в его настройках.</p>
              </td>
            </tr>
          </template>
          <tr v-if="!shown.length"><td colspan="5" class="muted">Нет добавочных по этим условиям</td></tr>
        </tbody>
      </table>
    </div>
    <div v-if="shown.length > PAGE" class="pad more">
      <span class="muted small">Показано {{ visible.length }} из {{ shown.length }}</span>
      <button v-if="visible.length < shown.length" title="Показать ещё 20 добавочных списка" class="mini" @click="limit += 20">Показать ещё 20</button>
      <button v-if="visible.length < shown.length" title="Развернуть весь список добавочных" class="mini" @click="limit = shown.length">Показать все</button>
      <button v-else title="Свернуть список до первых десяти добавочных" class="mini" @click="limit = PAGE">Свернуть</button>
    </div>
  </section>

  <dialog ref="spyDlg" class="dlg" @close="spyError = ''; spyMsg = ''">
    <form class="form" @submit.prevent="startSpy">
      <h2>Подключиться к разговору</h2>
      <label class="field">К чьему разговору
        <select title="Абонент, к разговору которого подключиться" v-model="spy.target" required>
          <option v-for="n in spyTargets" :key="n" :value="n">{{ n }} · {{ nameOf(n) }}</option>
        </select>
      </label>
      <fieldset class="grp">
        <legend>Как подключиться</legend>
        <label v-for="m in MODES" :key="m.id" class="radio">
          <input :title="`Режим подключения: ${m.title.toLowerCase()}`" v-model="spy.mode" type="radio" :value="m.id" /><span><b>{{ m.title }}</b><span class="muted">{{ m.hint }}</span></span>
        </label>
      </fieldset>
      <label class="field">Ваш добавочный
        <select title="Ваш добавочный, на который станция позвонит для подключения" v-model="spy.supervisor" required>
          <option value="" disabled>Выберите</option>
          <option v-for="e in mine" :key="e.number" :value="e.number">{{ e.number }} · {{ e.name }}</option>
        </select>
      </label>
      <div class="muted">Станция позвонит на ваш телефон; ответьте, чтобы подключиться. Каждое подключение записывается в журнал действий.</div>
      <div v-if="spyError" role="alert" class="alert">{{ spyError }}</div>
      <div v-if="spyMsg" role="status" class="ok">{{ spyMsg }}</div>
      <div class="row">
        <button title="Закрыть окно без подключения к разговору" type="button" @click="spyDlg?.close()">Закрыть</button>
        <button title="Позвонить на ваш добавочный; после ответа вы услышите выбранный разговор" class="primary" :disabled="spyBusy">Позвонить мне</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import PhoneIp from "../components/PhoneIp.vue";
import { computed, onMounted, onUnmounted, reactive, ref, watch } from "vue";
import { api, type MonitorData } from "../api";
import { can } from "../session";
import StationCard from "../components/StationCard.vue";

const DIR: Record<string, string> = { internal: "Внутренний", inbound: "Входящий", outbound: "Исходящий" };
const STATE = { online: "В сети", busy: "Разговаривает", offline: "Не в сети", disabled: "Отключён" } as const;
const COLOR = { online: "var(--ok)", busy: "var(--amber)", offline: "var(--muted)", disabled: "var(--border)" } as const;
const filters = [
  { id: "all", title: "Все" }, { id: "online", title: "В сети" }, { id: "busy", title: "Разговаривают" },
  { id: "offline", title: "Не в сети" },
] as const;

const data = ref<MonitorData | null>(null);
const error = ref("");
const updated = ref("");
const state = ref<string>("all");
const q = ref("");

const count = (id: string) =>
  !data.value ? 0 : id === "all" ? data.value.extensions.length : data.value.extensions.filter((e) => e.state === id).length;
const shown = computed(() => (data.value?.extensions ?? []).filter((e) =>
  (state.value === "all" || e.state === state.value) &&
  (!q.value.trim() || e.number.includes(q.value.trim()) || e.name.toLowerCase().includes(q.value.trim().toLowerCase()))));
const PAGE = 10; // на дашборде сначала первые десять: длинный список закрывает остальное
const limit = ref(PAGE);
const visible = computed(() => shown.value.slice(0, limit.value));
watch([state, q], () => { limit.value = PAGE; });
const opened = reactive(new Set<string>());
function toggleRegs(n: string) { if (opened.has(n)) opened.delete(n); else opened.add(n); }
const expires = (sec: number) => (sec >= 3600 ? `${Math.floor(sec / 3600)} ч ${Math.floor((sec % 3600) / 60)} мин` : `${Math.floor(sec / 60)} мин ${sec % 60} с`);
const two = (n: number) => String(n).padStart(2, "0");
const hoursTotal = computed(() => (data.value?.summary.hours_today ?? []).reduce((a, b) => a + b, 0));
const hoursMax = computed(() => Math.max(0, ...(data.value?.summary.hours_today ?? [])));
const dur = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;

async function load() {
  try {
    data.value = await api<MonitorData>("GET", "/api/monitor");
    updated.value = new Date().toLocaleTimeString("ru-RU");
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
}
const MODES = [
  { id: "listen", title: "Слушать", hint: "Вас не слышит никто." },
  { id: "whisper", title: "Подсказка", hint: "Вас слышит только сотрудник, собеседник — нет." },
  { id: "barge", title: "Вмешательство", hint: "Вас слышат оба участника разговора." },
] as const;
const spyDlg = ref<HTMLDialogElement | null>(null);
const spy = reactive({ target: "", mode: "listen", supervisor: "" });
const spyTargets = ref<string[]>([]);
const spyError = ref("");
const spyMsg = ref("");
const spyBusy = ref(false);
const mine = computed(() => (data.value?.extensions ?? []).filter((e) => e.state === "online"));
const nameOf = (n: string) => data.value?.extensions.find((e) => e.number === n)?.name ?? "";
function openSpy(c: { caller: string; callee: string }) {
  const known = new Set((data.value?.extensions ?? []).map((e) => e.number));
  spyTargets.value = [c.caller, c.callee].filter((n) => known.has(n));
  spy.target = spyTargets.value[0] ?? "";
  try { spy.supervisor = localStorage.getItem("nodus.supervisor") ?? spy.supervisor; } catch { /* без хранилища */ }
  spyDlg.value?.showModal();
}
async function startSpy() {
  spyError.value = ""; spyMsg.value = ""; spyBusy.value = true;
  try {
    const r = await api<{ message: string }>("POST", "/api/monitor/spy", { ...spy });
    spyMsg.value = r.message;
    try { localStorage.setItem("nodus.supervisor", spy.supervisor); } catch { /* без хранилища */ }
  } catch (e) {
    spyError.value = (e as Error).message;
  } finally {
    spyBusy.value = false;
  }
}
// Живая лента (WebSocket); если она недоступна, работает опрос раз в 5 секунд
const live = ref(false);
const now = ref(Date.now());
const elapsed = (c: { since: string; seconds: number }) =>
  Math.max(0, Math.floor((now.value - new Date(c.since).getTime()) / 1000) || c.seconds);
let timer: ReturnType<typeof setInterval> | undefined;
let tick: ReturnType<typeof setInterval> | undefined;
let sock: WebSocket | undefined;
let retry: ReturnType<typeof setTimeout> | undefined;
let gone = false;
function connect() {
  if (gone || typeof WebSocket === "undefined") return;
  const proto = location.protocol === "https:" ? "wss" : "ws";
  sock = new WebSocket(`${proto}://${location.host}/api/ws`);
  sock.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.type === "monitor") {
      data.value = msg.data as MonitorData;
      updated.value = new Date().toLocaleTimeString("ru-RU");
      error.value = ""; live.value = true;
    }
  };
  sock.onclose = (e) => {
    live.value = false;
    if (!gone && e.code !== 4401 && e.code !== 4403) retry = setTimeout(connect, 5000);
  };
}
onMounted(() => {
  load();
  connect();
  timer = setInterval(() => { if (!document.hidden && !live.value) load(); }, 5000);
  tick = setInterval(() => { now.value = Date.now(); }, 1000);
});
onUnmounted(() => {
  gone = true;
  clearInterval(timer); clearInterval(tick); clearTimeout(retry); sock?.close();
});
</script>

<style scoped>
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; }
.stat { padding: 16px; }
.n { font-size: 32px; font-weight: 600; color: var(--head); }
.hours { display: flex; align-items: stretch; gap: 4px; height: 140px; padding: 0 16px 16px; }
.col { flex: 1; display: flex; flex-direction: column; justify-content: flex-end; min-width: 0; }
.col .plot { border-bottom: 1px solid var(--border); flex: 1; display: flex; align-items: flex-end; min-height: 0; }
.col .bar { width: 100%; background: var(--primary); border-radius: 3px 3px 0 0; }
.col .lbl { height: 18px; font-size: 11px; color: var(--muted); text-align: center; }
.regs td { background: var(--bg); }
.of { font-size: 16px; font-weight: 400; color: var(--muted); }
.top { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: space-between; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.mini.on { background: var(--primary); color: var(--on-primary); border-color: var(--primary); }
.more { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
</style>
