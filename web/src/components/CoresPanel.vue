<template>
  <section class="card pad" aria-label="Дампы падений Asterisk">
    <h2>Дампы падений Asterisk</h2>
    <p class="muted small">Если Asterisk аварийно завершится, станция сохранит дамп (снимок памяти процесса) и снимет по нему трассировку: она нужна поддержке, чтобы найти причину. Трассировка попадает в архив «Для поддержки», сам дамп — нет: в нём пароли и звук разговоров, он хранится на станции только для root (три последних, не старше 30 суток). Пока сбор включён, дампы других программ станции не сохраняются.</p>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="data && !data.helper" role="note" class="alert">Служба применения не установлена: обновите станцию (update.sh) один раз, дальше включение делается здесь.</div>
    <div v-if="running" role="status" class="alert"><b>{{ ACTION_TITLES[data!.job.action ?? ""] }}…</b></div>
    <div v-else-if="coresJob && data!.job.state === 'failed'" role="alert" class="alert"><b>Не удалось.</b> {{ data!.job.message }}</div>
    <div v-if="data && !data.gdb" role="note" class="alert">На станции нет пакета gdb: дампы будут сохраняться, но трассировка по ним не снимется. Обновление станции (update.sh) поставит gdb.</div>
    <div v-if="data" class="bar">
      <b :class="data.enabled ? 'ok' : 'muted'">{{ data.enabled ? "Сбор дампов включён" : "Сбор дампов выключен" }}</b>
      <button v-if="!data.enabled" class="primary" title="Включить сохранение дампов падений Asterisk (перезапуск Asterisk не нужен)" :disabled="busy || !data.helper || running" @click="switchTo(true)">Включить сбор</button>
      <button v-else title="Выключить сохранение дампов; уже сохранённые дампы останутся на станции" :disabled="busy || !data.helper || running" @click="switchTo(false)">Выключить сбор</button>
    </div>
    <div v-if="data" class="scroll">
      <table aria-label="Сохранённые дампы">
        <thead><tr><th>Дамп</th><th>Когда</th><th>Размер</th><th>Трассировка</th></tr></thead>
        <tbody>
          <tr v-for="i in data.items" :key="i.name">
            <td class="mono">{{ i.name }}</td><td class="nowrap">{{ when(i.at) }}</td><td class="nowrap">{{ mb(i.size) }}</td>
            <td>
              <button v-if="i.trace" class="mini" :title="`Показать трассировку падения ${i.name}`" @click="show(i.name)">Показать</button>
              <span v-else class="muted" title="Трассировка снимается в течение нескольких минут после падения">ещё не снята</span>
            </td>
          </tr>
          <tr v-if="!data.items.length"><td colspan="4" class="muted">Падений Asterisk не зафиксировано</td></tr>
        </tbody>
      </table>
    </div>
    <pre v-if="trace" class="trace" tabindex="0" aria-label="Трассировка падения">{{ trace }}</pre>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "../api";
import { when } from "../format";
import { ACTION_TITLES, type Job } from "../system";

interface Item { name: string; size: number; at: string; trace: boolean }
interface Data { enabled: boolean; gdb: boolean; keep: number; items: Item[]; helper: boolean; job: Job }
const data = ref<Data | null>(null);
const error = ref(""); const busy = ref(false); const trace = ref("");
let timer: number | undefined; let alive = true;
const coresJob = computed(() => ["cores-on", "cores-off"].includes(data.value?.job.action ?? ""));
const running = computed(() => data.value?.job.state === "running" && coresJob.value);
const mb = (n: number) => `${(n / 1048576).toFixed(n >= 10485760 ? 0 : 1)} МБ`;

async function load() {
  window.clearTimeout(timer);
  try { data.value = await api<Data>("GET", "/api/maintenance/cores"); } catch (e) { error.value = (e as Error).message; }
  if (alive) timer = window.setTimeout(load, running.value ? 2000 : 15000);
}
async function switchTo(on: boolean) {
  busy.value = true; error.value = "";
  try { await api("POST", "/api/maintenance/cores", { enabled: on }); await load(); }
  catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
async function show(name: string) {
  error.value = ""; trace.value = "";
  const res = await fetch(`/api/maintenance/cores/${encodeURIComponent(name)}/trace`, { credentials: "same-origin" });
  if (res.ok) trace.value = await res.text(); else error.value = "Трассировка недоступна";
}
onMounted(() => { void load(); });
onBeforeUnmount(() => { alive = false; window.clearTimeout(timer); });
</script>

<style scoped>
.small { font-size: 0.85rem; }
.bar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin: 12px 0; }
.ok { color: var(--ok); }
.trace { max-height: 360px; overflow: auto; padding: 12px; background: var(--bg); border: 1px solid var(--border);
  border-radius: 8px; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; }
</style>
