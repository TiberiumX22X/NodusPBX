<template>
  <section class="card pad" aria-label="Службы станции">
    <h2>Службы этого узла</h2>
    <p class="muted small">Состояние обновляется само. Перезапуск службы прерывает работу, которую она ведёт: портал — на несколько секунд, Asterisk — активные разговоры.</p>
    <div v-if="data && !data.helper" role="note" class="alert">Служба применения не установлена: обновите станцию (update.sh) один раз, дальше перезапуск делается здесь.</div>
    <div v-if="offline" role="status" class="alert">Портал или база перезапускается, страница подключится сама…</div>
    <div v-if="running" role="status" class="alert"><b>{{ ACTION_TITLES[data!.job.action ?? ""] }}…</b></div>
    <div v-else-if="svcJob && data!.job.state === 'ok'" role="status" class="note">{{ data!.job.message }}.</div>
    <div v-else-if="svcJob && data!.job.state === 'failed'" role="alert" class="alert"><b>Не удалось.</b> {{ data!.job.message }}</div>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="data?.ha_role === 'standby'" role="note" class="alert">Это резервный узел: рабочие службы на нём остановлены намеренно, их запускает переключение.</div>
    <table v-if="data">
      <thead><tr><th>Служба</th><th>Состояние</th><th>С какого времени</th><th>Перезапусков</th><th></th></tr></thead>
      <tbody>
        <tr v-for="s in data.services" :key="s.id">
          <td>{{ s.title }}</td>
          <td><b :class="s.active === 'active' ? 'ok' : 'err'">{{ !s.available ? (s.state ?? "недоступна") : s.active === "active" ? (s.sub === "exited" ? "работает" : `работает (${s.sub})`) : `${s.active} (${s.sub})` }}</b></td>
          <td class="nowrap muted">{{ s.since || "—" }}</td>
          <td>{{ s.available ? s.restarts : "—" }}</td>
          <td><button :title="`Перезапустить службу «${s.title}»`" class="mini" :disabled="busy || !data.helper || running || !s.available || (s.work && data.ha_role === 'standby')" @click="restart(s)">Перезапустить</button></td>
        </tr>
      </tbody>
    </table>
    <div class="reboot">
      <button title="Перезагрузить весь сервер станции целиком: звонки прервутся, портал вернётся через 1–3 минуты" class="danger" :disabled="busy || !data?.helper || running" @click="reboot">Перезагрузить сервер</button>
      <span class="muted small">Перезагружается вся виртуальная машина или компьютер станции. Все звонки прервутся, службы поднимутся сами.</span>
    </div>
  </section>
  <CoresPanel />
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "../api";
import CoresPanel from "../components/CoresPanel.vue";
import { ACTION_TITLES, type Job } from "../system";

interface Svc { id: string; title: string; work: boolean; available: boolean; state?: string; active?: string; sub?: string; since?: string; restarts?: number }
interface Data { services: Svc[]; helper: boolean; job: Job; ha_role: string | null }
const data = ref<Data | null>(null);
const offline = ref(false); const error = ref(""); const busy = ref(false);
let timer: number | undefined; let alive = true;
const svcJob = computed(() => ["service-restart", "reboot"].includes(data.value?.job.action ?? ""));
const running = computed(() => data.value?.job.state === "running" && svcJob.value);

async function load() {
  window.clearTimeout(timer);
  try { data.value = await api<Data>("GET", "/api/maintenance/services"); offline.value = false; }
  catch (e) {
    const st = (e as { status?: number }).status;
    if (st === undefined || st >= 500) offline.value = true; else error.value = (e as Error).message;
  }
  if (alive) timer = window.setTimeout(load, offline.value || running.value ? 2000 : 10000);
}
async function restart(s: Svc) {
  const extra = s.id === "postgresql" ? " Все службы на время потеряют базу." : s.id === "asterisk" ? " Активные разговоры на этом узле прервутся." : "";
  if (!confirm(`Перезапустить «${s.title}»?${extra}`)) return;
  busy.value = true; error.value = "";
  try { await api("POST", `/api/maintenance/services/${s.id}/restart`); await load(); }
  catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
async function reboot() {
  if (!confirm("Перезагрузить сервер станции? Все текущие звонки прервутся, портал станет доступен через 1–3 минуты.")) return;
  busy.value = true; error.value = "";
  try { await api("POST", "/api/maintenance/reboot", { confirm: true }); offline.value = true; await load(); }
  catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
onMounted(() => { void load(); });
onBeforeUnmount(() => { alive = false; window.clearTimeout(timer); });
</script>

<style scoped>
.small { font-size: 0.85rem; }
.reboot { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin-top: 12px; }
.ok { color: #1b6e2f; }
.err { color: #a01818; }
</style>
