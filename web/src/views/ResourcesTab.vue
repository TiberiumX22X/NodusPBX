<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>Служба</th><th>Память, МБ</th><th>Рост, МБ в сутки</th><th>Файлов открыто</th><th>Потоков</th><th>За сутки</th></tr></thead>
      <tbody>
        <tr v-for="s in rows" :key="s.service">
          <td>{{ s.title }}</td>
          <td class="mono">{{ s.rss_mb ?? "—" }}</td>
          <td class="mono" :class="{ bad: (s.growth_mb_day ?? 0) > 100 }">{{ s.growth_mb_day === null ? "мало данных" : s.growth_mb_day }}</td>
          <td class="mono">{{ s.fds ?? "—" }}</td>
          <td class="mono">{{ s.threads ?? "—" }}</td>
          <td>
            <svg v-if="s.series.length > 1" class="spark" viewBox="0 0 120 28" role="img" :aria-label="`Память службы ${s.title} за сутки`">
              <title>{{ `Память службы ${s.title} за сутки: от ${lo(s)} до ${hi(s)} МБ` }}</title>
              <polyline :points="points(s)" fill="none" stroke="currentColor" stroke-width="1.6" />
            </svg>
            <span v-else class="muted">нет замеров</span>
          </td>
        </tr>
      </tbody>
    </table>
  </section>
  <p class="muted small">Прочерк у файлов означает, что у станции нет прав смотреть чужой процесс (например, Asterisk): память при этом видна. Рост показывается, когда накоплено не менее 6 часов замеров.</p>
  <div><button title="Обновить показатели служб" @click="load">Обновить</button></div>
  <SettingsForm v-if="can('settings.edit')" :fields="RESOURCES_FIELDS" :lead="RESOURCES_LEAD" save-title="Сохранить настройки слежения за ресурсами" />
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api } from "../api";
import { can } from "../session";
import SettingsForm from "../components/SettingsForm.vue";
import { RESOURCES_FIELDS, RESOURCES_LEAD } from "../settingsFields";

interface Svc { service: string; title: string; rss_mb: number | null; fds: number | null; threads: number | null; growth_mb_day: number | null; series: { t: string; mb: number }[] }
const rows = ref<Svc[]>([]);
const error = ref("");
const lo = (s: Svc) => Math.min(...s.series.map((p) => p.mb));
const hi = (s: Svc) => Math.max(...s.series.map((p) => p.mb));
function points(s: Svc) {
  const a = lo(s), b = hi(s), span = Math.max(b - a, 1);
  return s.series.map((p, i) => `${(i / (s.series.length - 1)) * 120},${26 - ((p.mb - a) / span) * 24}`).join(" ");
}
async function load() {
  try {
    rows.value = (await api<{ services: Svc[] }>("GET", "/api/resources")).services;
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);
</script>

<style scoped>
.spark { width: 120px; height: 28px; color: var(--primary); }
</style>
