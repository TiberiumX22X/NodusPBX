<template>
  <div :class="['wb', density, { alarm: d?.alerts.length }]">
    <header class="top">
      <div><h1>Телефония · табло</h1><div :class="['updated', { stale }]">{{ updateLabel }}</div></div>
      <div class="clock" aria-live="off">{{ clock }}</div>
      <a title="Вернуться к обычному порталу" class="back" href="#/monitor">Выйти из табло</a>
    </header>
    <div v-if="error" role="alert" class="err">{{ error }}</div>
    <div v-else-if="stale" role="alert" class="err">Нет свежего состояния Asterisk. Сведения на табло могут быть устаревшими.</div>
    <div v-for="a in d?.alerts ?? []" :key="a.id" class="banner" role="alert">
      ТРЕВОГА · {{ a.scenario }} · {{ a.kind_title }} · дозвонились {{ a.answered }} из {{ a.total }}
    </div>
    <section class="nums" aria-label="Сводка">
      <div class="n"><b>{{ d?.summary.calls_now ?? '—' }}</b><span>Разговоров сейчас</span></div>
      <div :class="['n', { warn: (d?.waiting.length ?? 0) > 0 }]"><b>{{ d ? d.waiting.length : '—' }}</b>
        <span>Ждут ответа<template v-if="d?.waiting.length"> · до {{ longest }} с</template></span></div>
      <div class="n"><b>{{ d?.summary.calls_today ?? '—' }}</b><span>Звонков за день</span></div>
      <div class="n"><b>{{ d?.summary.missed_today ?? '—' }}</b><span>Пропущено за день</span></div>
      <div class="n"><b>{{ d?.counts.free ?? '—' }}</b><span>Свободны</span></div>
      <div class="n"><b>{{ d?.counts.offline ?? '—' }}</b><span>Не в сети</span></div>
    </section>

    <details v-if="d?.connections?.length" class="connections" open>
      <summary>Кто с кем разговаривает · {{ d.connections.length }}</summary>
      <div class="pairs">
        <div v-for="c in d.connections" :key="c.id" class="pair">
          <div class="parties">
            <template v-for="(p, i) in c.participants" :key="p.number + p.name">
              <span v-if="i" class="between" aria-hidden="true">↔</span>
              <span :title="p.name"><b>{{ p.number || '—' }}</b><small>{{ p.name }}</small></span>
            </template>
          </div>
          <span class="duration" title="Время с начала вызова">{{ duration(c.seconds) }}</span>
        </div>
      </div>
    </details>

    <section class="board" aria-label="Добавочные">
      <div class="toolbar">
        <label class="search">Найти<input v-model="query" placeholder="номер, имя или собеседник" autocomplete="off" title="Поиск также находит номер, с которым сейчас разговаривают" /></label>
        <label>Показать<select title="Отбор номеров по состоянию или закреплению" v-model="stateFilter" @change="savePrefs" aria-label="Состояние номеров">
          <option value="all">Все ({{ d?.board.length ?? 0 }})</option>
          <option value="online">В сети</option><option value="ringing">Звонят</option>
          <option value="talking">Разговаривают</option><option value="pinned">Закреплённые</option>
        </select></label>
        <label>Порядок<select title="Порядок номеров: по частоте звонков, активности или номеру" v-model="sort" @change="savePrefs" aria-label="Порядок номеров">
          <option value="frequency">Частые за 7 дней</option><option value="activity">Звонящие и занятые</option>
          <option value="number">По номеру</option>
        </select></label>
        <div class="density" role="group" aria-label="Размер плиток">
          <button title="Уменьшить плитки, чтобы видеть больше номеров" :aria-pressed="density === 'compact'" @click="setDensity('compact')">Компактно</button>
          <button title="Увеличить плитки номеров" :aria-pressed="density === 'comfortable'" @click="setDensity('comfortable')">Крупнее</button>
        </div>
        <span class="visible-count">{{ shown.length }} из {{ d?.board.length ?? 0 }}</span>
      </div>
      <p class="hint">Частота — завершённые разговоры за 7 дней, обновляется раз в минуту. Закреплённые ★ всегда выше остальных.</p>
      <div class="grid" role="list">
        <div v-for="b in shown" :key="b.number" :class="['t', b.state]" :title="tileTitle(b)" role="listitem">
          <div class="tile-top"><b class="tn">{{ b.number }}</b>
            <span v-if="(b.active_calls ?? 0) > 1" class="multi">{{ b.active_calls }} выз.</span>
            <button class="pin" :aria-pressed="pins.has(b.number)" :aria-label="`${pins.has(b.number) ? 'Открепить' : 'Закрепить'} ${b.number}`" :title="pins.has(b.number) ? 'Убрать закрепление' : 'Закрепить номер в начале табло'" @click="togglePin(b.number)">{{ pins.has(b.number) ? '★' : '☆' }}</button>
          </div>
          <div class="tname" :title="b.name">{{ b.name }}</div>
          <div class="status-line"><span class="ts">{{ b.state_title }}</span><span v-if="b.seconds" class="duration" title="Время с начала вызова">{{ duration(b.seconds) }}</span></div>
          <div v-if="peers(b).length" class="peer" :title="peerLabel(b)"><span aria-hidden="true">{{ b.state === 'talking' ? '↔' : b.state === 'ringing' ? '←' : '→' }}</span> {{ peerLabel(b) }}</div>
          <div class="frequency">{{ b.calls_7d ?? 0 }} разг. / 7 дней</div>
        </div>
      </div>
      <p v-if="d && !shown.length" class="quiet">Номеров по этому фильтру нет. Измените поиск или выберите «Все».</p>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api } from "../api";

interface Party { number: string; name: string }
interface Board { number: string; name: string; state: string; state_title: string; peer: string; peer_name?: string; seconds?: number; peers?: Party[]; active_calls?: number; calls_7d?: number; talk_seconds_7d?: number }
interface Data {
  summary: { calls_now: number; calls_today: number; missed_today: number };
  counts: Record<string, number>; waiting: { caller: string; seconds: number }[]; board: Board[];
  alerts: { id: number; scenario: string; kind_title: string; answered: number; total: number }[];
  connections?: { id: string; participants: Party[]; seconds: number }[]; live?: boolean;
}
const PREFS = "nodus.wallboard.preferences.v1";
const d = ref<Data | null>(null), error = ref(""), clock = ref("");
const query = ref(""), stateFilter = ref("all"), sort = ref("frequency");
const density = ref<"compact" | "comfortable">("compact");
const pins = ref(new Set<string>()), lastUpdated = ref(0), now = ref(Date.now());
const longest = computed(() => Math.max(0, ...(d.value?.waiting.map(w => w.seconds) ?? [0])));
const stale = computed(() => !!d.value && (d.value.live === false || now.value - lastUpdated.value > 10000 || !!error.value));
const updateLabel = computed(() => lastUpdated.value ? `${stale.value ? 'Данные устарели' : 'Обновлено'} · ${new Date(lastUpdated.value).toLocaleTimeString('ru-RU')}` : 'Загрузка…');
const peers = (b: Board): Party[] => b.peers?.length ? b.peers : b.peer ? [{ number: b.peer, name: b.peer_name ?? '' }] : [];
const peerLabel = (b: Board) => peers(b).map(p => [p.number, p.name].filter(Boolean).join(' ')).join(', ');
const duration = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
const tileTitle = (b: Board) => `${b.number} ${b.name}: ${b.state_title}${peerLabel(b) ? ' · ' + peerLabel(b) : ''}. За 7 дней: ${b.calls_7d ?? 0} разговоров, ${Math.round((b.talk_seconds_7d ?? 0) / 60)} мин.`;
const priority: Record<string, number> = { ringing: 0, talking: 1, calling: 2, free: 3, offline: 4, disabled: 5 };
const shown = computed(() => {
  const q = query.value.trim().toLocaleLowerCase('ru-RU');
  return (d.value?.board ?? []).filter(b => {
    if (stateFilter.value === 'online' && ['offline', 'disabled'].includes(b.state)) return false;
    if (stateFilter.value === 'pinned' && !pins.value.has(b.number)) return false;
    if (['ringing', 'talking'].includes(stateFilter.value) && b.state !== stateFilter.value) return false;
    return !q || `${b.number} ${b.name} ${peerLabel(b)}`.toLocaleLowerCase('ru-RU').includes(q);
  }).sort((a, b) => {
    const pinned = Number(pins.value.has(b.number)) - Number(pins.value.has(a.number));
    if (pinned) return pinned;
    if (sort.value === 'frequency') {
      const n = (b.calls_7d ?? 0) - (a.calls_7d ?? 0) || (b.talk_seconds_7d ?? 0) - (a.talk_seconds_7d ?? 0);
      if (n) return n;
    }
    if (sort.value === 'activity') {
      const n = (priority[a.state] ?? 6) - (priority[b.state] ?? 6);
      if (n) return n;
    }
    return a.number.localeCompare(b.number, 'ru', { numeric: true });
  });
});
function savePrefs() {
  try { localStorage.setItem(PREFS, JSON.stringify({ sort: sort.value, filter: stateFilter.value, density: density.value, pins: [...pins.value] })); } catch { /* read-only browser storage */ }
}
function setDensity(value: "compact" | "comfortable") { density.value = value; savePrefs(); }
function togglePin(number: string) {
  const next = new Set(pins.value); if (next.has(number)) next.delete(number); else next.add(number);
  pins.value = next; savePrefs();
}
function restorePrefs() {
  try {
    const p = JSON.parse(localStorage.getItem(PREFS) ?? '{}');
    if (['frequency', 'activity', 'number'].includes(p.sort)) sort.value = p.sort;
    if (['all', 'online', 'ringing', 'talking', 'pinned'].includes(p.filter)) stateFilter.value = p.filter;
    if (['compact', 'comfortable'].includes(p.density)) density.value = p.density;
    if (Array.isArray(p.pins)) pins.value = new Set(p.pins.filter((n: unknown) => typeof n === 'string' && /^\+?[0-9*#]{1,31}$/.test(n)));
  } catch { /* use defaults */ }
}
let t1: number | undefined, t2: number | undefined, loading = false, alive = true;
async function load() {
  if (loading || !alive) return;
  loading = true;
  try {
    const result = await api<Data>('GET', '/api/wallboard');
    if (alive) { d.value = result; lastUpdated.value = Date.now(); error.value = ''; }
  } catch (e) { if (alive) error.value = `Нет связи с порталом: ${(e as Error).message}`; }
  finally { loading = false; }
}
const tick = () => { now.value = Date.now(); clock.value = new Date(now.value).toLocaleTimeString('ru-RU'); };
const visible = () => { if (!document.hidden) void load(); };
onMounted(() => { restorePrefs(); void load(); tick(); t1 = window.setInterval(load, 3000); t2 = window.setInterval(tick, 1000); document.addEventListener('visibilitychange', visible); });
onUnmounted(() => { alive = false; window.clearInterval(t1); window.clearInterval(t2); document.removeEventListener('visibilitychange', visible); });
</script>

<style scoped>
.wb { min-height: 100vh; padding: 16px 22px; background: #0f1b1e; color: #eaf4f5; display: flex; flex-direction: column; gap: 14px; box-sizing: border-box; }
.wb.alarm { background: #3a0f0f; }
.top { display: flex; align-items: center; gap: 20px; }
.top > div:first-child { flex: 1; }
.top h1 { margin: 0; font-size: 22px; color: #eaf4f5; }
.updated, .back, .hint, .visible-count { color: #a7c7cc; font-size: 12px; }
.updated.stale { color: #ffd087; }
.clock { font-size: 28px; font-variant-numeric: tabular-nums; }
.back { font-size: 13px; }
.err { background: #7a2a1a; padding: 10px 16px; border-radius: 8px; }
.banner { background: #c0392b; color: #fff; font-size: 28px; font-weight: 700; padding: 14px 20px; border-radius: 10px; text-align: center; }
.nums { display: grid; grid-template-columns: repeat(auto-fit, minmax(145px, 1fr)); gap: 8px; }
.n { background: #17292d; border-radius: 8px; padding: 10px 12px; display: flex; flex-direction: column; gap: 3px; }
.n b { font-size: 32px; line-height: 1; font-variant-numeric: tabular-nums; }
.n span { font-size: 13px; color: #a7c7cc; }
.n.warn { background: #8a5a00; }
.n.warn span { color: #ffe3a3; }
.connections { background: #17292d; padding: 10px 12px; border-radius: 8px; }
.connections summary { cursor: pointer; font-size: 13px; font-weight: 500; }
.pairs { margin-top: 8px; display: grid; grid-template-columns: repeat(auto-fill, minmax(240px, 1fr)); gap: 8px; }
.pair { display: flex; justify-content: space-between; align-items: center; gap: 10px; padding: 7px 9px; background: #20373c; border-radius: 6px; }
.parties { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; min-width: 0; }
.parties > span:not(.between) { display: flex; flex-direction: column; }
.parties small { font-size: 11px; color: #bdd6da; overflow-wrap: anywhere; }
.between { color: #72d4b0; }
.toolbar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.toolbar label { display: flex; gap: 6px; align-items: center; font-size: 12px; color: #bdd6da; }
.toolbar input, .toolbar select, .density button { background: #193034; border: 1px solid #3b5b60; color: #eaf4f5; min-height: 34px; border-radius: 6px; font-size: 12px; padding: 4px 8px; }
.search input { width: 220px; }
.density { display: flex; gap: 3px; }
.density button[aria-pressed=true] { background: #236776; border-color: #72b9c5; }
.hint { margin: 8px 0 10px; font-size: 11px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(144px, 1fr)); gap: 6px; }
.t { border-radius: 6px; padding: 6px 8px; background: #17292d; border-left: 4px solid #3b5b60; min-width: 0; }
.tile-top { display: flex; align-items: center; gap: 4px; }
.tn { font-size: 19px; font-variant-numeric: tabular-nums; }
.pin { margin-left: auto; background: transparent; border: 0; color: #a7c7cc; min-height: 28px; min-width: 28px; padding: 0; font-size: 18px; }
.pin[aria-pressed=true] { color: #f9d86a; }
.tname { font-size: 12px; color: #c5dadd; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; line-height: 1.5; }
.status-line { display: flex; justify-content: space-between; gap: 4px; align-items: center; }
.ts { font-size: 11px; color: #bdd6da; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.duration { font-size: 11px; color: #bdd6da; font-variant-numeric: tabular-nums; white-space: nowrap; }
.peer { margin-top: 2px; font-size: 12px; color: #fff; overflow-wrap: anywhere; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.frequency { color: #a7c7cc; font-size: 10px; margin-top: 3px; }
.multi { font-size: 10px; color: #ffd087; }
.t.free { border-left-color: #38ce92; }
.t.ringing { border-left-color: #f1c40f; background: #3a3410; }
.t.talking { border-left-color: #e98578; background: #3a2422; }
.t.calling { border-left-color: #59afe8; }
.t.offline { background: #142126; }
.t.offline .tname, .t.offline .ts { color: #8caaaf; }
.comfortable .grid { grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; }
.comfortable .t { padding: 10px 12px; }
.comfortable .tn { font-size: 25px; }
.comfortable .tname, .comfortable .peer { font-size: 14px; }
.comfortable .ts, .comfortable .frequency { font-size: 12px; }
.quiet { color: #bdd6da; font-size: 13px; }
@media (max-width: 620px) { .wb { padding: 12px; } .top { flex-wrap: wrap; gap: 10px; } .top h1 { font-size: 19px; } .clock { font-size: 23px; } .toolbar label, .search input { min-width: 0; max-width: 100%; } .search { flex: 1 1 100%; } .search input { flex: 1; } }
</style>
