<template>
  <header class="head">
    <div>
      <h1>Отчёты по очередям</h1>
      <div class="muted sub">Ожидание, потери, уровень сервиса (SLA) и нагрузка по часам по данным очередей Asterisk</div>
    </div>
  </header>
  <SectionSettings section="queues" title="SLA и отчёт" />
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <div class="filters">
    <label class="field">С<input title="Начало периода" v-model="from" type="date" /></label>
    <label class="field">По<input title="Конец периода включительно" v-model="to" type="date" /></label>
    <label class="field">Очередь
      <select title="Показать одну очередь или все" v-model.number="queueId">
        <option :value="0">Все очереди</option>
        <option v-for="q in queues" :key="q.id" :value="q.id">{{ q.number }} · {{ q.name }}</option>
      </select>
    </label>
    <button title="Построить отчёт за выбранный период" class="primary" @click="load">Показать</button>
    <a title="Скачать таблицу по очередям в CSV для Excel" class="btn" :href="csvUrl">Скачать CSV</a>
  </div>

  <section v-if="rep" class="tiles" aria-label="Итоги">
    <div class="tile"><b>{{ rep.total.entered }}</b><span>Поступило</span></div>
    <div class="tile"><b>{{ rep.total.answered }}</b><span>Принято · {{ rep.total.answered_pct }}%</span></div>
    <div :class="['tile', { warn: rep.total.lost > 0 }]"><b>{{ rep.total.lost }}</b><span>Потеряно · {{ rep.total.lost_pct }}%</span></div>
    <div class="tile"><b>{{ rep.total.sla_pct }}%</b><span>SLA: ответ за {{ rep.sla_seconds }} с</span></div>
    <div class="tile"><b>{{ rep.total.avg_wait }}</b><span>Среднее ожидание, с</span></div>
    <div class="tile"><b>{{ rep.total.avg_talk }}</b><span>Средний разговор, с</span></div>
  </section>

  <section v-if="rep" class="card scroll">
    <table>
      <thead><tr><th>Номер</th><th>Очередь</th><th>Поступило</th><th>Принято</th><th>Потеряно</th><th>Положили трубку</th><th>Таймаут</th><th>Нет операторов</th><th>SLA, %</th><th>Ожидание ср., с</th><th>Ожидание макс., с</th><th>Разговор ср., с</th></tr></thead>
      <tbody>
        <tr v-for="q in rep.queues" :key="q.id">
          <td class="strong mono">{{ q.number }}</td><td>{{ q.name }}</td>
          <td>{{ q.entered }}</td><td>{{ q.answered }}</td><td>{{ q.lost }}</td>
          <td>{{ q.abandoned }}</td><td>{{ q.timeout }}</td><td>{{ q.empty }}</td>
          <td :class="{ bad: q.sla_pct < 80 && q.entered }">{{ q.sla_pct }}</td>
          <td>{{ q.avg_wait }}</td><td>{{ q.max_wait }}</td><td>{{ q.avg_talk }}</td>
        </tr>
        <tr v-if="!rep.queues.length"><td colspan="12" class="muted">За период звонков в очередях нет</td></tr>
      </tbody>
    </table>
  </section>

  <section v-if="rep" class="card pad">
    <h2>Нагрузка по часам</h2>
    <div class="hours" role="img" aria-label="Звонков в очереди по часам суток">
      <div v-for="h in rep.hours" :key="h.hour" class="col" :title="`${h.hour}:00 — поступило ${h.entered}, потеряно ${h.lost}`">
        <div class="bars"><i class="in" :style="{ height: pct(h.entered) + '%' }"></i><i class="lost" :style="{ height: pct(h.lost) + '%' }"></i></div>
        <span>{{ h.hour }}</span>
      </div>
    </div>
    <div class="muted small">Синий — поступило, красный — потеряно; по часам суток времени станции.</div>
  </section>

  <section v-if="rep" class="card scroll">
    <table>
      <thead><tr><th>Номер</th><th>Оператор</th><th>Принято</th><th>Пропущено</th><th>Разговоры, мин</th><th>Разговор ср., с</th></tr></thead>
      <tbody>
        <tr v-for="a in rep.agents" :key="a.number">
          <td class="strong mono">{{ a.number }}</td><td>{{ a.name || "—" }}</td>
          <td>{{ a.answered }}</td><td>{{ a.missed }}</td><td>{{ Math.round(a.talk_seconds / 60) }}</td><td>{{ a.avg_talk }}</td>
        </tr>
        <tr v-if="!rep.agents.length"><td colspan="6" class="muted">Операторов за период нет</td></tr>
      </tbody>
    </table>
  </section>
  <div class="muted small">SLA — доля поступивших звонков, на которые ответили за заданное число секунд (Журнал и отчёты → Отчёты по очередям → Настройки). Недельный отчёт на почту включается там же.</div>
</template>

<script setup lang="ts">
import SectionSettings from "../components/SectionSettings.vue";
import { computed, onMounted, ref } from "vue";
import { api } from "../api";

interface Row { id: number; number: string; name: string; entered: number; answered: number; lost: number; abandoned: number; timeout: number; empty: number; answered_pct: number; lost_pct: number; sla_pct: number; avg_wait: number; max_wait: number; avg_talk: number }
interface Rep {
  sla_seconds: number; total: Row;
  queues: Row[]; hours: { hour: number; entered: number; lost: number }[];
  agents: { number: string; name: string; answered: number; missed: number; talk_seconds: number; avg_talk: number }[];
}
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const today = new Date();
const from = ref(iso(new Date(today.getTime() - 6 * 86400000)));
const to = ref(iso(today));
const queueId = ref(0);
const queues = ref<{ id: number; number: string; name: string }[]>([]);
const rep = ref<Rep | null>(null);
const error = ref("");

const qs = (extra = "") => `date_from=${from.value}&date_to=${to.value}${queueId.value ? `&queue_id=${queueId.value}` : ""}${extra}`;
const csvUrl = computed(() => `/api/queue-reports?${qs("&format=csv")}`);
const peak = computed(() => Math.max(1, ...(rep.value?.hours.map((h) => h.entered) ?? [1])));
const pct = (n: number) => Math.round((100 * n) / peak.value);

async function load() {
  try {
    rep.value = await api<Rep>("GET", `/api/queue-reports?${qs()}`);
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(async () => {
  try { queues.value = await api<{ id: number; number: string; name: string }[]>("GET", "/api/queues"); } catch { /* список не обязателен */ }
  await load();
});
</script>

<style scoped>
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 16px; }
.tile { border: 1px solid var(--border, #d6e3e5); border-radius: 10px; padding: 14px 16px; display: flex; flex-direction: column; gap: 4px; background: var(--card, #fff); }
.tile b { font-size: 28px; line-height: 1.1; }
.tile span { color: var(--muted, #5b6b70); font-size: 13px; }
.tile.warn b { color: #c0392b; }
.hours { display: grid; grid-template-columns: repeat(24, 1fr); gap: 4px; align-items: end; height: 140px; }
.col { display: flex; flex-direction: column; align-items: center; height: 100%; justify-content: flex-end; font-size: 11px; }
.bars { display: flex; gap: 1px; align-items: flex-end; height: 112px; width: 100%; }
.bars i { flex: 1; display: block; min-height: 1px; border-radius: 2px 2px 0 0; }
.bars .in { background: #2e86c1; }
.bars .lost { background: #c0392b; }
.bad { color: #c0392b; font-weight: 600; }
</style>
