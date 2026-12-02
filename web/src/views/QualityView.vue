<template>
  <header class="head">
    <div>
      <h1>Качество связи</h1>
      <div class="muted sub">Потери пакетов, джиттер и задержка по звонкам: какие телефоны и линии работают плохо</div>
    </div>
  </header>
  <SectionSettings section="quality" title="Пороги качества" />
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <div class="filters">
    <label class="field">С<input title="Начало периода" v-model="from" type="date" /></label>
    <label class="field">По<input title="Конец периода включительно" v-model="to" type="date" /></label>
    <button title="Построить отчёт за выбранный период" class="primary" @click="load">Показать</button>
  </div>

  <template v-if="rep">
    <section class="tiles" aria-label="Итоги">
      <div class="tile"><b>{{ rep.total.calls }}</b><span>Звонков с замером</span></div>
      <div :class="['tile', { warn: rep.total.bad > 0 }]"><b>{{ rep.total.bad }}</b><span>Плохих звонков</span></div>
      <div class="tile"><b>{{ rep.thresholds.loss }}%</b><span>Порог потерь</span></div>
      <div class="tile"><b>{{ rep.thresholds.jitter }} мс</b><span>Порог джиттера</span></div>
      <div class="tile"><b>{{ rep.thresholds.rtt }} мс</b><span>Порог задержки</span></div>
    </section>

    <section class="card scroll">
      <table>
        <thead><tr><th>Номер</th><th>Имя</th><th>Тип</th><th>Звонков</th><th>Плохих</th><th>Плохих, %</th><th>Потери ср., %</th><th>Потери макс., %</th><th>Джиттер ср., мс</th><th>Джиттер макс., мс</th><th>Задержка ср., мс</th></tr></thead>
        <tbody>
          <tr v-for="p in rep.parties" :key="p.who">
            <td class="strong mono">{{ p.who }}</td><td>{{ p.name || "—" }}</td>
            <td>{{ p.kind === "trunk" ? "Линия" : "Телефон" }}</td>
            <td>{{ p.calls }}</td><td :class="{ bad: p.bad }">{{ p.bad }}</td><td>{{ p.bad_pct }}</td>
            <td>{{ p.avg_loss }}</td><td>{{ p.max_loss }}</td><td>{{ p.avg_jitter }}</td><td>{{ p.max_jitter }}</td><td>{{ p.avg_rtt }}</td>
          </tr>
          <tr v-if="!rep.parties.length"><td colspan="11" class="muted">За период замеров нет</td></tr>
        </tbody>
      </table>
    </section>

    <h2>Самые плохие звонки</h2>
    <section class="card scroll">
      <table>
        <thead><tr><th>Когда</th><th>Чья нога</th><th>Имя</th><th>Откуда</th><th>Куда</th><th>Потери, %</th><th>Потери передачи, %</th><th>Джиттер, мс</th><th>Задержка, мс</th><th>Длит., с</th></tr></thead>
        <tbody>
          <tr v-for="c in rep.worst" :key="c.id">
            <td>{{ new Date(c.at).toLocaleString("ru-RU") }}</td>
            <td class="strong mono">{{ c.who }}</td><td>{{ c.name || "—" }}</td>
            <td class="mono">{{ c.caller }}</td><td class="mono">{{ c.callee }}</td>
            <td>{{ c.loss }}</td><td>{{ c.rloss }}</td><td>{{ c.jitter }}</td><td>{{ c.rtt }}</td><td>{{ c.seconds }}</td>
          </tr>
          <tr v-if="!rep.worst.length"><td colspan="10" class="muted">Плохих звонков нет</td></tr>
        </tbody>
      </table>
    </section>
    <div class="muted small">Замеряется нога звонящего: его телефон или линия оператора для входящих. Короткие звонки (меньше секунды разговора) не учитываются. Пороги — в Журнал и отчёты → Качество связи → Настройки; три плохих звонка одного номера за час открывают событие.</div>
  </template>
</template>

<script setup lang="ts">
import SectionSettings from "../components/SectionSettings.vue";
import { onMounted, ref } from "vue";
import { api } from "../api";

interface Party { who: string; name: string; kind: string; calls: number; bad: number; bad_pct: number; avg_loss: number; max_loss: number; avg_jitter: number; max_jitter: number; avg_rtt: number }
interface Worst { id: number; at: string; who: string; name: string; caller: string; callee: string; loss: number; rloss: number; jitter: number; rtt: number; seconds: number }
interface Rep { thresholds: { loss: number; jitter: number; rtt: number }; total: { calls: number; bad: number }; parties: Party[]; worst: Worst[] }
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const today = new Date();
const from = ref(iso(new Date(today.getTime() - 6 * 86400000)));
const to = ref(iso(today));
const rep = ref<Rep | null>(null);
const error = ref("");
async function load() {
  try {
    rep.value = await api<Rep>("GET", `/api/quality?date_from=${from.value}&date_to=${to.value}`);
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);
</script>

<style scoped>
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 16px; }
.tile { border: 1px solid var(--border, #d6e3e5); border-radius: 10px; padding: 14px 16px; display: flex; flex-direction: column; gap: 4px; background: var(--card, #fff); }
.tile b { font-size: 28px; line-height: 1.1; }
.tile span { color: var(--muted, #5b6b70); font-size: 13px; }
.tile.warn b { color: #c0392b; }
.bad { color: #c0392b; font-weight: 600; }
</style>
