<template>
  <header class="head">
    <div>
      <h1>Диспетчер</h1>
      <div class="muted sub">Табло добавочных, ваши вызовы и перевод на любой номер станции · отвечайте на своём телефоне, звонок виден здесь</div>
    </div>
    <label class="field">Мой добавочный
      <select title="Добавочный, с телефона которого вы отвечаете на звонки; запоминается в этом браузере" v-model="me" @change="remember">
        <option value="">— выберите —</option>
        <option v-for="b in board" :key="b.number" :value="b.number">{{ b.number }} {{ b.name }}</option>
      </select>
    </label>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="info" role="status" class="notice">{{ info }}</div>
  <div v-if="!live" role="alert" class="alert">Нет актуальной связи с Asterisk. Показаны последние сведения; перевод и перехват временно недоступны.</div>

  <SoftphonePanel @registered="onSoftphone" @released="softphoneNumber = ''" />

  <section class="card pad">
    <h2>Мои вызовы</h2>
    <div v-if="!me" class="muted">Выберите свой добавочный, чтобы видеть его вызовы</div>
    <div v-else-if="!calls.length" class="muted">Сейчас у номера {{ me }} вызовов нет</div>
    <div v-for="c in calls" :key="c.id" class="row" :class="{ ring: c.ringing }">
      <span class="mono strong">{{ c.peer }}</span>
      <span>{{ c.peer_name || "—" }}</span>
      <span class="muted">{{ c.incoming ? "входящий" : "исходящий" }} · {{ c.ringing ? "звонит" : "разговор" }} · {{ clock(c.seconds) }}</span>
    </div>
    <label v-if="transferCalls.length > 1" class="field wide">Какой разговор перевести
      <select v-model="selectedId" @change="pending = null" title="Выберите разговор: перевод затронет только его">
        <option value="">— выберите разговор —</option>
        <option v-for="c in transferCalls" :key="c.id" :value="String(c.id)">{{ c.peer }} {{ c.peer_name }} · {{ clock(c.seconds) }}</option>
      </select>
    </label>
    <div v-if="pending" class="confirm" role="region" aria-label="Подтверждение перевода" aria-live="polite">
      Перевести разговор с {{ selectedCall?.peer }} на <b>{{ pending.name }}</b> ({{ pending.number }})?
      <button title="Перевести разговор без предупреждения абонента-получателя" class="primary" :disabled="busy || !canTransfer" @click="doTransfer">Перевести</button>
      <button title="Отказаться от перевода" :disabled="busy" @click="pending = null">Отмена</button>
    </div>
  </section>

  <section :class="['card', 'pad', 'board-panel', density]">
    <h2>Табло добавочных <span class="muted small">{{ shown.length }} из {{ board.length }}</span></h2>
    <div class="bar">
      <label class="field wide">Найти на табло
        <input title="Найти добавочный по номеру, имени или текущему собеседнику, включая номера вне избранного" v-model="filter" placeholder="номер, имя или собеседник" autocomplete="off" />
      </label>
      <div class="chips" role="group" aria-label="Что показывать на табло">
        <button :class="['mini', { on: mode === 'fav' }]" :aria-pressed="mode === 'fav'" title="Только ваши избранные номера и тот, с кем вы сейчас разговариваете" @click="setMode('fav')">Избранные ({{ favs.size }})</button>
        <button :class="['mini', { on: mode === 'all' }]" :aria-pressed="mode === 'all'" title="Все добавочные станции" @click="setMode('all')">Все ({{ board.length }})</button>
      </div>
      <label class="field">Состояние
        <select v-model="stateFilter" @change="saveBoardPrefs" title="Скрыть отключённые телефоны или оставить только звонящие и занятые">
          <option value="all">Все состояния</option>
          <option value="online">В сети ({{ board.filter(b => !['offline', 'disabled'].includes(b.state)).length }})</option>
          <option value="ringing">Звонят</option>
          <option value="talking">Разговаривают</option>
        </select>
      </label>
      <label class="field">Порядок
        <select title="Порядок номеров: по частоте звонков, активности или номеру" v-model="sort" @change="saveBoardPrefs" aria-label="Порядок номеров">
          <option value="frequency">Частые за 7 дней</option>
          <option value="activity">Звонящие и занятые</option>
          <option value="number">По номеру</option>
        </select>
      </label>
      <div class="chips" role="group" aria-label="Размер плиток">
        <button title="Уменьшить плитки, чтобы видеть больше номеров" :aria-pressed="density === 'compact'" :class="['mini', { on: density === 'compact' }]" @click="setDensity('compact')">Компактно</button>
        <button title="Увеличить плитки номеров" :aria-pressed="density === 'comfortable'" :class="['mini', { on: density === 'comfortable' }]" @click="setDensity('comfortable')">Крупнее</button>
      </div>
    </div>
    <p class="muted board-hint">★ Избранные всегда выше остальных. Частота — завершённые разговоры за 7 дней; обновляется раз в минуту.</p>
    <details v-if="connections.length" class="connections" open>
      <summary>Кто с кем разговаривает · {{ connections.length }}</summary>
      <div class="pairs">
        <div v-for="c in connections" :key="c.id" class="pair">
          <div class="parties"><template v-for="(p, i) in c.participants" :key="p.number + p.name">
            <span v-if="i" class="between" aria-hidden="true">↔</span>
            <span :title="p.name"><b>{{ p.number || '—' }}</b><small>{{ p.name }}</small></span>
          </template></div>
          <span class="muted small" title="Время с начала вызова">{{ clock(c.seconds) }}</span>
        </div>
      </div>
    </details>
    <p v-if="mode === 'fav' && !filter.trim() && !favs.size" class="muted small">Избранных пока нет: нажмите «Все» или найдите номер в поиске выше и отметьте его звёздочкой ☆. Избранные запоминаются за вами и видны на любом компьютере.</p>
    <div class="tiles">
      <div v-for="b in shown" :key="b.number" class="tile" :class="b.state" :title="tileTitle(b)">
        <div class="top">
          <span class="mono strong">{{ b.number }}</span>
          <span v-if="(b.active_calls ?? 0) > 1" class="multi">{{ b.active_calls }} выз.</span>
          <button :class="['star', { on: favs.has(b.number) }]" :aria-pressed="favs.has(b.number)" :title="favs.has(b.number) ? `Убрать ${b.number} из избранного` : `Добавить ${b.number} в избранное: он всегда будет на табло`" :aria-label="favs.has(b.number) ? `Убрать ${b.number} из избранного` : `Добавить ${b.number} в избранное`" @click="toggleFav(b.number)">{{ favs.has(b.number) ? "★" : "☆" }}</button>
        </div>
        <div class="nm" :title="b.name">{{ b.name }}</div>
        <div class="st"><span>{{ b.state_title }}</span><span v-if="b.seconds" title="Время с начала вызова">{{ clock(b.seconds) }}</span></div>
        <div v-if="peerLabel(b)" class="peer" :title="peerLabel(b)"><span aria-hidden="true">{{ b.state === 'talking' ? '↔' : b.state === 'ringing' ? '←' : '→' }}</span> {{ peerLabel(b) }}</div>
        <div class="frequency">{{ b.calls_7d ?? 0 }} разг. / 7 дней</div>
        <div class="actions">
          <button v-if="b.state === 'ringing' && me && b.number !== me" title="Перехватить звонок, который сейчас звонит на этом номере: зазвонит ваш телефон" :disabled="busy || !live" @click="doPickup(b.number)">Перехватить</button>
          <button v-if="canTransfer && b.number !== me && (b.state === 'free' || b.state === 'ringing')" title="Перевести ваш текущий разговор на этот номер" :disabled="busy" @click="pending = { number: b.number, name: b.name }">Перевести сюда</button>
        </div>
      </div>
      <div v-if="!shown.length && (mode === 'all' || favs.size || filter.trim())" class="muted">Добавочных не найдено</div>
    </div>
  </section>

  <section class="card pad">
    <h2>Справочник</h2>
    <label class="field wide">Найти номер
      <input title="Номер или слова из имени, должности, подразделения, названия группы: например «бухг» или «иванов фин»" v-model="q" @input="search" placeholder="номер или слово, например: бухг" autocomplete="off" />
    </label>
    <table v-if="found.length">
      <thead><tr><th>Номер</th><th>Имя</th><th>Что это</th><th>Состояние</th><th></th></tr></thead>
      <tbody>
        <tr v-for="r in found" :key="r.kind + r.number + r.name">
          <td class="mono strong">{{ r.number }}</td>
          <td>{{ r.name }}<div v-if="r.extra" class="muted small">{{ r.extra }}</div></td>
          <td>{{ KINDS[r.kind] }}</td>
          <td>{{ r.state_title || "—" }}</td>
          <td class="actions">
            <button title="Перевести ваш текущий разговор на этот номер" :disabled="!canTransfer" @click="pending = r">Перевести сюда</button>
          </td>
        </tr>
      </tbody>
    </table>
    <div v-else-if="searching" role="status" class="muted">Поиск…</div>
    <div v-else-if="q.trim()" class="muted">Ничего не найдено</div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api } from "../api";
import SoftphonePanel from "./SoftphonePanel.vue";

interface Party { number: string; name: string }
interface Connection { id: string; participants: Party[]; seconds: number }
interface Tile { number: string; name: string; state: string; state_title: string; peer: string; peer_name: string; seconds: number; peers?: Party[]; active_calls?: number; calls_7d?: number; talk_seconds_7d?: number }
interface Call { id: number | string; channel?: string; can_transfer?: boolean; peer: string; peer_name: string; direction: string; incoming: boolean; ringing: boolean; seconds: number }
interface Found { kind: string; number: string; name: string; extra: string; state: string; state_title: string }
const KINDS: Record<string, string> = {
  extension: "Добавочный", person: "Сотрудник", mobile: "Мобильный", ring_group: "Группа вызова",
  queue: "Очередь", ivr: "Голосовое меню", conference: "Конференция",
};
const KEY = "nodus.dispatch.ext";
const board = ref<Tile[]>([]);
const calls = ref<Call[]>([]);
const found = ref<Found[]>([]);
const me = ref("");
const q = ref("");
const filter = ref("");
const error = ref("");
const info = ref("");
const busy = ref(false);
const live = ref(true);
const selectedId = ref("");
const stateFilter = ref("all");
const sort = ref("frequency");
const density = ref<"compact" | "comfortable">("compact");
const connections = ref<Connection[]>([]);
const searching = ref(false);
const pending = ref<{ number: string; name: string } | null>(null);
let timer: number | undefined;
let searchTimer: number | undefined;

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const transferCalls = computed(() => calls.value.filter(c => c.can_transfer ?? !c.ringing));
const selectedCall = computed(() => transferCalls.value.find(c => String(c.id) === selectedId.value));
const canTransfer = computed(() => live.value && !!selectedCall.value);
const MODE_KEY = "nodus.dispatch.mode";
const mode = ref<"fav" | "all">("fav");
const favs = ref<Set<string>>(new Set());
const peerLabel = (b: Tile) => (b.peers?.length ? b.peers : b.peer ? [{ number: b.peer, name: b.peer_name }] : []).map(p => [p.number, p.name].filter(Boolean).join(' ')).join(', ');
const tileTitle = (b: Tile) => `${b.number} ${b.name}: ${b.state_title}${peerLabel(b) ? ' · ' + peerLabel(b) : ''}. За 7 дней: ${b.calls_7d ?? 0} разговоров, ${Math.round((b.talk_seconds_7d ?? 0) / 60)} мин.`;
const stateOrder: Record<string, number> = { ringing: 0, talking: 1, calling: 2, free: 3, offline: 4, disabled: 5 };
const PREFS_KEY = "nodus.dispatch.board.preferences.v1";
function saveBoardPrefs() {
  try { localStorage.setItem(PREFS_KEY, JSON.stringify({ sort: sort.value, density: density.value, state: stateFilter.value })); } catch { /* storage unavailable */ }
}
function setDensity(value: "compact" | "comfortable") { density.value = value; saveBoardPrefs(); }
function restoreBoardPrefs() {
  try {
    const p = JSON.parse(localStorage.getItem(PREFS_KEY) ?? '{}');
    if (['frequency', 'activity', 'number'].includes(p.sort)) sort.value = p.sort;
    if (['compact', 'comfortable'].includes(p.density)) density.value = p.density;
    if (['all', 'online', 'ringing', 'talking'].includes(p.state)) stateFilter.value = p.state;
  } catch { /* use defaults */ }
}
// на табло: избранные, номера из моих вызовов (с кем говорю или кто звонит) и мой собственный
const shown = computed(() => {
  const t = filter.value.trim().toLowerCase();
  const keep = new Set([...favs.value, me.value, ...calls.value.map((c) => c.peer)]);
  return board.value.filter(b => {
    if (stateFilter.value === "online" && ['offline', 'disabled'].includes(b.state)) return false;
    if (['ringing', 'talking'].includes(stateFilter.value) && b.state !== stateFilter.value) return false;
    if (t) return `${b.number} ${b.name} ${peerLabel(b)}`.toLowerCase().includes(t);
    return mode.value === "all" || keep.has(b.number);
  }).sort((a, b) => {
    const pinned = Number(favs.value.has(b.number)) - Number(favs.value.has(a.number));
    if (pinned) return pinned;
    if (sort.value === 'frequency') {
      const n = (b.calls_7d ?? 0) - (a.calls_7d ?? 0) || (b.talk_seconds_7d ?? 0) - (a.talk_seconds_7d ?? 0);
      if (n) return n;
    }
    if (sort.value === 'activity') {
      const n = (stateOrder[a.state] ?? 6) - (stateOrder[b.state] ?? 6);
      if (n) return n;
    }
    return a.number.localeCompare(b.number, 'ru', { numeric: true });
  });
});
function setMode(m: "fav" | "all") {
  mode.value = m;
  try { localStorage.setItem(MODE_KEY, m); } catch { /* без запоминания */ }
}
async function loadFavs() {
  try {
    favs.value = new Set(await api<string[]>("GET", "/api/dispatch/favorites"));
    let saved = "";
    try { saved = localStorage.getItem(MODE_KEY) ?? ""; } catch { /* без хранилища */ }
    mode.value = saved === "all" || saved === "fav" ? saved : favs.value.size ? "fav" : "all";
  } catch (e) {
    error.value = (e as Error).message;
  }
}
async function toggleFav(n: string) {
  const on = favs.value.has(n);
  try {
    await api(on ? "DELETE" : "PUT", `/api/dispatch/favorites/${encodeURIComponent(n)}`);
    const next = new Set(favs.value);
    if (on) next.delete(n); else next.add(n);
    favs.value = next;
  } catch (e) {
    error.value = (e as Error).message;
  }
}

const softphoneNumber = ref("");
function onSoftphone(n: string) { // после подключения телефона в браузере панель работает с его номером
  softphoneNumber.value = n;
  me.value = n;
  remember();
}
function remember() {
  calls.value = []; selectedId.value = ""; pending.value = null;
  try { localStorage.setItem(KEY, me.value); } catch { /* без запоминания */ }
  poll();
}
let pollId = 0;
async function poll() {
  if (document.hidden) return;
  const id = ++pollId;
  try {
    const d = await api<{ board: Tile[]; calls: Call[]; live?: boolean; connections?: Connection[] }>("GET", `/api/dispatch/state?ext=${encodeURIComponent(me.value)}`);
    if (id !== pollId) return;
    board.value = d.board;
    calls.value = d.calls;
    connections.value = d.connections ?? [];
    live.value = d.live !== false;
    if (!transferCalls.value.some(c => String(c.id) === selectedId.value)) {
      selectedId.value = transferCalls.value.length === 1 ? String(transferCalls.value[0]!.id) : "";
      pending.value = null;
    }
    error.value = "";
  } catch (e) {
    if (id !== pollId) return;
    live.value = false;
    error.value = (e as Error).message;
  }
}
let searchId = 0;
function search() {
  window.clearTimeout(searchTimer);
  const id = ++searchId, query = q.value.trim();
  found.value = []; searching.value = !!query;
  searchTimer = window.setTimeout(async () => {
    if (!query) return;
    try {
      const rows = await api<Found[]>("GET", `/api/dispatch/directory?q=${encodeURIComponent(query)}`);
      if (id === searchId) found.value = rows;
    } catch (e) { if (id === searchId) error.value = (e as Error).message; }
    finally { if (id === searchId) searching.value = false; }
  }, 250);
}
async function act(url: string, body: unknown) {
  busy.value = true;
  error.value = "";
  info.value = "";
  try {
    info.value = (await api<{ message: string }>("POST", url, body)).message;
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
    pending.value = null;
    poll();
  }
}
const doTransfer = () => pending.value && canTransfer.value && act("/api/dispatch/transfer", { ext: me.value, target: pending.value.number, channel: selectedCall.value?.channel ?? "" });
const doPickup = (target: string) => act("/api/dispatch/pickup", { ext: me.value, target });

onMounted(() => {
  restoreBoardPrefs();
  try { me.value = localStorage.getItem(KEY) ?? ""; } catch { /* без хранилища */ }
  loadFavs();
  poll();
  timer = window.setInterval(poll, 2000);
});
onUnmounted(() => { ++pollId; ++searchId; window.clearInterval(timer); window.clearTimeout(searchTimer); });
</script>

<style scoped>
.wide { max-width: 420px; margin-bottom: 8px; }
.row { display: flex; flex-wrap: wrap; gap: 12px; align-items: baseline; padding: 6px 0; border-top: 1px solid var(--border); }
.row.ring { color: var(--warn-fg); }
.confirm { position: fixed; bottom: 18px; left: 16px; right: 16px; width: fit-content; max-width: calc(100vw - 32px); margin: 0 auto; padding: 12px 16px; background: var(--warn-bg); color: var(--warn-fg); border: 1px solid var(--border); border-radius: 8px; box-shadow: 0 6px 28px #0003; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; z-index: 100; box-sizing: border-box; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(144px, 1fr)); gap: 6px; }
.tile { border: 1px solid var(--border); border-left-width: 4px; border-radius: 6px; padding: 6px 8px; background: var(--surface); min-width: 0; }
.bar { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; margin-bottom: 8px; }
.bar .wide { margin-bottom: 0; }
.chips { display: flex; gap: 8px; }
.mini.on { background: var(--primary); color: var(--on-primary); border-color: var(--primary); }
.tile .top { display: flex; gap: 4px; align-items: center; }
.tile .strong { font-size: 18px; }
.star { margin-left: auto; border: 0; background: transparent; font-size: 18px; line-height: 1; min-height: 28px; min-width: 28px; padding: 0; cursor: pointer; color: var(--muted); }
.star.on { color: var(--amber); }
.tile .nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; line-height: 1.5; }
.tile .st { font-size: 11px; color: var(--muted, #667); min-height: 17px; display: flex; justify-content: space-between; gap: 3px; }
.tile .st > span { white-space: nowrap; }
.tile .st > span:first-child { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
.tile .peer { font-size: 12px; margin-top: 2px; overflow-wrap: anywhere; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.tile .frequency { font-size: 10px; color: var(--muted); margin-top: 3px; }
.tile .multi { color: var(--warn-fg); font-size: 10px; }
.tile .actions { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 5px; }
.tile .actions:empty { display: none; }
.tile .actions button { min-height: 28px; padding: 3px 6px; font-size: 11px; width: 100%; }
.board-panel h2 .small { font-size: 12px; font-weight: 400; }
.board-panel .bar { gap: 10px; }
.board-panel .field { font-size: 12px; gap: 4px; }
.board-panel .field input, .board-panel .field select, .board-panel .chips button { min-height: 34px; font-size: 12px; padding: 4px 8px; }
.board-panel .wide { max-width: 230px; }
.board-hint { font-size: 11px; margin: 0 0 10px; }
.connections { margin: 10px 0; padding: 8px 10px; background: var(--soft); border-radius: 6px; }
.connections summary { font-size: 13px; cursor: pointer; font-weight: 500; }
.pairs { margin-top: 8px; display: grid; grid-template-columns: repeat(auto-fill, minmax(min(260px, 100%), 1fr)); gap: 8px; }
.pair { display: flex; align-items: center; justify-content: space-between; gap: 8px; border: 1px solid var(--border); border-radius: 6px; padding: 6px 8px; }
.parties { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; min-width: 0; }
.parties > span:not(.between) { display: flex; flex-direction: column; }
.parties small { font-size: 11px; color: var(--muted); overflow-wrap: anywhere; }
.between { color: var(--primary); }
.comfortable .tiles { grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; }
.comfortable .tile { padding: 10px 12px; }
.comfortable .tile .strong { font-size: 24px; }
.comfortable .tile .nm, .comfortable .tile .peer { font-size: 14px; }
.comfortable .tile .st, .comfortable .tile .frequency { font-size: 12px; }
.comfortable .tile .actions button { min-height: 34px; font-size: 12px; }
.tile.free { border-left-color: var(--ok); }
.tile.ringing { border-left-color: #d99a1e; background: var(--warn-bg); }
.tile.talking, .tile.calling { border-left-color: var(--err); }
.tile.offline, .tile.disabled { opacity: 0.6; border-left-color: var(--border); }
</style>
