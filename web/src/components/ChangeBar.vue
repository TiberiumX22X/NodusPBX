<template>
  <section v-if="ch && ch.state === 'pending'" class="card bar" role="alert" :aria-label="label">
    <div class="txt">
      <slot :ch="ch" :left="left" />
      <span v-if="job?.state === 'running'" class="muted">Выполняется…</span>
    </div>
    <button :title="confirmTitle" class="primary" :disabled="busy" @click="act('confirm')">Всё работает</button>
    <button :title="revertTitle" :disabled="busy" @click="act('revert')">Откатить сейчас</button>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
  </section>
</template>

<script setup lang="ts">
// Общая полоса «изменение применено, подтвердите, иначе откат»: смена сети и правила сетевой защиты.
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "../api";
import { can } from "../session";
import type { Job } from "../system";

export interface Change { state: string; seconds_left?: number; new?: { address: string; prefix: number; gateway: string } }

const props = defineProps<{ base: string; label: string; confirmTitle: string; revertTitle: string; onChanged?: string }>();
const ch = ref<Change | null>(null);
const job = ref<Job | null>(null);
const busy = ref(false);
const error = ref("");
const now = ref(Date.now());
const loadedAt = ref(Date.now());
let poll: number | undefined; let tick: number | undefined;
const left = computed(() => Math.max(0, (ch.value?.seconds_left ?? 0) - Math.max(0, Math.floor((now.value - loadedAt.value) / 1000))));

async function load() {
  if (!can("nodes.manage")) return;
  try {
    const d = await api<{ change: Change | null; job: Job }>("GET", `${props.base}/change`);
    ch.value = d.change; job.value = d.job; loadedAt.value = Date.now(); error.value = "";
  } catch { /* портал может перезапускаться — следующий опрос подхватит */ }
}
async function act(what: "confirm" | "revert") {
  busy.value = true; error.value = "";
  try {
    await api("POST", `${props.base}/${what}`); await load();
    if (props.onChanged) window.dispatchEvent(new Event(props.onChanged));
  } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
onMounted(() => { void load(); poll = window.setInterval(load, 5000); tick = window.setInterval(() => { now.value = Date.now(); }, 1000); });
onBeforeUnmount(() => { window.clearInterval(poll); window.clearInterval(tick); });
</script>

<style scoped>
.bar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; justify-content: flex-start; padding: 12px 16px; margin-bottom: 12px; border-color: var(--amber); }
.txt { flex: 1 1 320px; font-size: 14px; line-height: 1.45; }
</style>
