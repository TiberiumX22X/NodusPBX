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
    <div v-if="pending" class="confirm">
      Перевести текущий разговор на <b>{{ pending.name }}</b> ({{ pending.number }})?
      <button title="Перевести разговор без предупреждения абонента-получателя" class="primary" :disabled="busy" @click="doTransfer">Перевести</button>
      <button title="Отказаться от перевода" :disabled="busy" @click="pending = null">Отмена</button>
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
    <div v-else-if="q.trim()" class="muted">Ничего не найдено</div>
  </section>

  <section class="card pad">
    <h2>Табло добавочных</h2>
    <div class="bar">
      <label class="field wide">Найти на табло
        <input title="Найти добавочный по номеру или имени среди всех, даже если его нет в избранном; звёздочкой его можно добавить в избранное" v-model="filter" placeholder="номер или имя" autocomplete="off" />
      </label>
      <div class="chips" role="group" aria-label="Что показывать на табло">
        <button :class="['mini', { on: mode === 'fav' }]" :aria-pressed="mode === 'fav'" title="Только ваши избранные номера и тот, с кем вы сейчас разговариваете" @click="setMode('fav')">Избранные ({{ favs.size }})</button>
        <button :class="['mini', { on: mode === 'all' }]" :aria-pressed="mode === 'all'" title="Все добавочные станции" @click="setMode('all')">Все ({{ board.length }})</button>
      </div>
    </div>
    <p v-if="mode === 'fav' && !filter.trim() && !favs.size" class="muted small">Избранных пока нет: нажмите «Все» или найдите номер в поиске выше и отметьте его звёздочкой ☆. Избранные запоминаются за вами и видны на любом компьютере.</p>
    <div class="tiles">
      <div v-for="b in shown" :key="b.number" class="tile" :class="b.state" :title="`${b.number} ${b.name}: ${b.state_title}`">
        <div class="top">
          <span class="mono strong">{{ b.number }}</span>
          <button :class="['star', { on: favs.has(b.number) }]" :aria-pressed="favs.has(b.number)" :title="favs.has(b.number) ? `Убрать ${b.number} из избранного` : `Добавить ${b.number} в избранное: он всегда будет на табло`" :aria-label="favs.has(b.number) ? `Убрать ${b.number} из избранного` : `Добавить ${b.number} в избранное`" @click="toggleFav(b.number)">{{ favs.has(b.number) ? "★" : "☆" }}</button>
        </div>
        <div class="nm">{{ b.name }}</div>
        <div class="st">{{ b.state_title }}<template v-if="b.peer"> · {{ b.peer }} {{ b.peer_name }}</template><template v-if="b.seconds"> · {{ clock(b.seconds) }}</template></div>
        <div class="actions">
          <button v-if="b.state === 'ringing' && me && b.number !== me" title="Перехватить звонок, который сейчас звонит на этом номере: зазвонит ваш телефон" :disabled="busy" @click="doPickup(b.number)">Перехватить</button>
          <button v-if="canTransfer && b.number !== me && (b.state === 'free' || b.state === 'ringing')" title="Перевести ваш текущий разговор на этот номер" :disabled="busy" @click="pending = { number: b.number, name: b.name }">Перевести сюда</button>
        </div>
      </div>
      <div v-if="!shown.length && (mode === 'all' || favs.size || filter.trim())" class="muted">Добавочных не найдено</div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api } from "../api";
import SoftphonePanel from "./SoftphonePanel.vue";

interface Tile { number: string; name: string; state: string; state_title: string; peer: string; peer_name: string; seconds: number }
interface Call { id: number; peer: string; peer_name: string; direction: string; incoming: boolean; ringing: boolean; seconds: number }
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
const pending = ref<{ number: string; name: string } | null>(null);
let timer: number | undefined;
let searchTimer: number | undefined;

const clock = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const canTransfer = computed(() => calls.value.some((c) => !c.ringing));
const MODE_KEY = "nodus.dispatch.mode";
const mode = ref<"fav" | "all">("fav");
const favs = ref<Set<string>>(new Set());
// на табло: избранные, номера из моих вызовов (с кем говорю или кто звонит) и мой собственный
const shown = computed(() => {
  const t = filter.value.trim().toLowerCase();
  if (t) return board.value.filter((b) => `${b.number} ${b.name}`.toLowerCase().includes(t));
  if (mode.value === "all") return board.value;
  const keep = new Set([...favs.value, ...calls.value.map((c) => c.peer)]);
  return board.value.filter((b) => keep.has(b.number));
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
  try { localStorage.setItem(KEY, me.value); } catch { /* без запоминания */ }
  poll();
}
async function poll() {
  if (document.hidden) return;
  try {
    const d = await api<{ board: Tile[]; calls: Call[] }>("GET", `/api/dispatch/state?ext=${encodeURIComponent(me.value)}`);
    board.value = d.board;
    calls.value = d.calls;
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
}
function search() {
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(async () => {
    if (!q.value.trim()) { found.value = []; return; }
    try { found.value = await api<Found[]>("GET", `/api/dispatch/directory?q=${encodeURIComponent(q.value)}`); } catch (e) { error.value = (e as Error).message; }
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
const doTransfer = () => pending.value && act("/api/dispatch/transfer", { ext: me.value, target: pending.value.number });
const doPickup = (target: string) => act("/api/dispatch/pickup", { ext: me.value, target });

onMounted(() => {
  try { me.value = localStorage.getItem(KEY) ?? ""; } catch { /* без хранилища */ }
  loadFavs();
  poll();
  timer = window.setInterval(poll, 2000);
});
onUnmounted(() => { window.clearInterval(timer); window.clearTimeout(searchTimer); });
</script>

<style scoped>
.wide { max-width: 420px; margin-bottom: 8px; }
.row { display: flex; flex-wrap: wrap; gap: 12px; align-items: baseline; padding: 6px 0; border-top: 1px solid var(--border); }
.row.ring { color: var(--warn-fg); }
.confirm { margin-top: 10px; padding: 10px; background: var(--warn-bg); color: var(--warn-fg); border-radius: 6px; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 10px; }
.tile { border: 1px solid var(--border); border-left-width: 5px; border-radius: 8px; padding: 8px 10px; background: var(--surface); }
.bar { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; margin-bottom: 8px; }
.bar .wide { margin-bottom: 0; }
.chips { display: flex; gap: 8px; }
.mini.on { background: var(--primary); color: var(--on-primary); border-color: var(--primary); }
.tile .top { display: flex; justify-content: space-between; align-items: center; }
.star { border: 0; background: transparent; font-size: 20px; line-height: 1; min-height: 32px; min-width: 32px; padding: 0; cursor: pointer; color: var(--muted); }
.star.on { color: var(--amber); }
.tile .nm { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.tile .st { font-size: 13px; color: var(--muted, #667); min-height: 18px; }
.tile .actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.tile.free { border-left-color: var(--ok); }
.tile.ringing { border-left-color: #d99a1e; background: var(--warn-bg); }
.tile.talking, .tile.calling { border-left-color: var(--err); }
.tile.offline, .tile.disabled { opacity: 0.6; border-left-color: var(--border); }
</style>
