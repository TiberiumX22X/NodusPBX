<template>
  <section v-if="st && can('nodes.manage') && (st.pending || netState !== 'ok')" class="card bar" aria-label="Применение сети">
    <div class="txt">
      <template v-if="netState === 'running'"><strong>Применяется…</strong>
        Конфигурация пересобирается, Asterisk перезапускается.</template>
      <template v-else-if="netState === 'failed'"><strong>Не удалось применить.</strong>
        {{ st.message }}</template>
      <template v-else-if="st.pending"><strong>Сетевые настройки изменены, но ещё не применены.</strong>
        Адрес, порты, диапазон RTP и DSCP сигнализации вступят в силу после перезапуска Asterisk;
        активные разговоры на этом узле прервутся.</template>
    </div>
    <button title="Перезапустить Asterisk и применить сетевые настройки; активные разговоры на узле прервутся" v-if="st.state !== 'running'" class="primary" :disabled="busy || !st.helper" @click="confirmApply">
      Применить сейчас</button>
    <div v-if="!st.helper" role="note" class="alert">Служба применения не установлена: обновите станцию (update.sh).</div>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { api } from "../api";
import { can } from "../session";

const props = defineProps<{ tick?: number }>();
// состояние показываем только для операции «применить сеть»; обновление и откат — в «Обслуживании»
const netState = computed(() => {
  const s = st.value;
  if (!s) return "none";
  return !s.action || s.action === "apply-network" ? s.state : "ok";
});
interface St { helper: boolean; state: string; action?: string | null; pending: boolean; at: string | null; message: string | null }
const st = ref<St | null>(null);
const busy = ref(false);
const error = ref("");
let timer: number | undefined;

async function load() {
  if (!can("nodes.manage")) return;
  try {
    st.value = await api<St>("GET", "/api/network/apply");
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
  window.clearTimeout(timer);
  if (st.value?.state === "running") timer = window.setTimeout(load, 3000);
}

async function confirmApply() {
  if (!window.confirm("Перезапустить Asterisk? Активные разговоры на этом узле прервутся.")) return;
  busy.value = true;
  try {
    st.value = await api<St>("POST", "/api/network/apply");
    window.clearTimeout(timer);
    timer = window.setTimeout(load, 2000);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

onMounted(load);
watch(() => props.tick, load);
onBeforeUnmount(() => window.clearTimeout(timer));
</script>

<style scoped>
.bar { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; padding: 12px 16px; margin-bottom: 12px;
  border-color: var(--amber); }
.txt { flex: 1 1 320px; font-size: 14px; line-height: 1.45; }
</style>
