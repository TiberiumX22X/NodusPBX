<template>
  <header class="head">
    <div>
      <h1>Исходящие по направлениям</h1>
      <div class="muted sub">Сколько звонков уходит в город, на мобильные, за рубеж и на платные номера · только учёт, запретов нет</div>
    </div>
  </header>
  <div class="filters">
    <label class="field">С даты<input title="Начало периода; по умолчанию последние 30 дней" v-model="from" type="date" /></label>
    <label class="field">По дату<input title="Конец периода включительно" v-model="to" type="date" /></label>
    <label class="field">Добавочный<input title="Показать только исходящие одного добавочного, например 1001" v-model="ext" class="mono" placeholder="например 1001" /></label>
    <button title="Построить статистику за выбранный период" class="primary" :disabled="busy" @click="load">Показать</button>
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <template v-if="data">
    <div class="muted small">Период: {{ ru(data.date_from) }} — {{ ru(data.date_to) }} · исходящих звонков: {{ data.total }}
      · из них по переадресации: {{ data.forwarded }} · ночью (22:00–07:00): {{ data.off_hours.night }} · в выходные: {{ data.off_hours.weekend }}</div>
    <div class="cards">
      <div v-for="c in data.categories" :key="c.id" class="card stat" :title="`${c.title}: звонков ${c.calls}, отвечено ${c.answered}`">
        <div class="muted small">{{ c.title }}</div>
        <div class="big">{{ c.calls }}</div>
        <div class="muted small">отвечено {{ c.answered }} · {{ mins(c.seconds) }} мин</div>
      </div>
    </div>

    <section class="card scroll">
      <h2>За рубеж по странам</h2>
      <table>
        <thead><tr><th>Страна</th><th>Звонков</th><th>Отвечено</th><th>Минут</th></tr></thead>
        <tbody>
          <tr v-for="r in data.countries" :key="r.country">
            <td class="strong">{{ r.country }}</td><td>{{ r.calls }}</td><td>{{ r.answered }}</td><td>{{ mins(r.seconds) }}</td>
          </tr>
          <tr v-if="!data.countries.length"><td colspan="4" class="muted">Звонков за рубеж нет</td></tr>
        </tbody>
      </table>
    </section>

    <section class="card scroll">
      <h2>По добавочным</h2>
      <table>
        <thead>
          <tr><th>Номер</th><th>Имя</th><th>Всего</th><th>Отвечено</th><th>Минут</th><th v-for="c in data.categories" :key="c.id">{{ c.title }}</th><th title="Звонки, которые ушли на внешний номер по переадресации добавочного">Переадресовано</th><th>Ночью и в выходные</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in data.extensions" :key="r.number">
            <td class="mono strong">{{ r.number }}</td><td>{{ r.name || "—" }}</td>
            <td>{{ r.calls }}</td><td>{{ r.answered }}</td><td>{{ mins(r.seconds) }}</td>
            <td v-for="c in data.categories" :key="c.id">{{ r[c.id] || "—" }}</td>
            <td>{{ r.forwarded || "—" }}</td>
            <td :class="{ warn: r.off_hours > 0 }">{{ r.off_hours || "—" }}</td>
          </tr>
          <tr v-if="!data.extensions.length"><td :colspan="7 + data.categories.length" class="muted">Исходящих звонков за период нет</td></tr>
        </tbody>
      </table>
    </section>
  </template>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api } from "../api";

interface Bucket { calls: number; answered: number; seconds: number }
interface Stats {
  date_from: string; date_to: string; total: number; forwarded: number; off_hours: { night: number; weekend: number };
  categories: ({ id: string; title: string } & Bucket)[];
  countries: ({ country: string } & Bucket)[];
  extensions: ({ number: string; name: string; off_hours: number; forwarded: number; [k: string]: number | string } & Bucket)[];
}
const data = ref<Stats | null>(null);
const from = ref("");
const to = ref("");
const ext = ref("");
const error = ref("");
const busy = ref(false);
const mins = (s: number) => Math.round(s / 60);
const ru = (d: string) => d.split("-").reverse().join(".");

async function load() {
  error.value = "";
  busy.value = true;
  try {
    const p = new URLSearchParams();
    if (from.value) p.set("date_from", from.value);
    if (to.value) p.set("date_to", to.value);
    if (ext.value.trim()) p.set("extension", ext.value.trim());
    data.value = await api<Stats>("GET", `/api/reports/outbound?${p}`);
    from.value = data.value.date_from;
    to.value = data.value.date_to;
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
onMounted(load);
</script>

<style scoped>
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 12px 0; }
.stat { padding: 12px 16px; }
.big { font-size: 28px; font-weight: 600; }
.warn { color: var(--warn, #b45309); font-weight: 600; }
</style>
