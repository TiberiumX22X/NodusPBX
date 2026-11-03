<template>
  <AsteriskVersionsPanel />
  <AsteriskPairPanel />
  <section class="card pad" aria-label="Запросы к Asterisk">
    <h2>Запросы к Asterisk (только чтение)</h2>
    <p class="muted small">Готовый список безопасных запросов: ничего не меняют. Произвольные команды не принимаются.</p>
    <div class="row">
      <label>Запрос
        <select title="Что показать: состояние Asterisk, регистрации телефонов, каналы, очереди и т. п." v-model="qid">
          <option v-for="q in list" :key="q.id" :value="q.id">{{ q.title }}</option>
        </select></label>
      <label v-if="current?.needs_arg">{{ current.arg_hint }}
        <input title="Значение для запроса: латиница, цифры, точка, дефис и подчёркивание" v-model="arg" @keyup.enter="run" /></label>
      <button title="Выполнить выбранный запрос и показать ответ Asterisk" class="primary" :disabled="busy || !qid || (current?.needs_arg && !arg)" @click="run">Показать</button>
    </div>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <template v-if="result">
      <p class="muted small">Команда: <span class="mono">{{ result.command }}</span><span v-if="result.truncated"> · вывод обрезан</span></p>
      <pre class="logbox mono" aria-label="Ответ Asterisk">{{ result.output || "Пустой ответ" }}</pre>
      <button title="Скопировать ответ в буфер обмена" class="mini" @click="copy">Скопировать</button>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { api } from "../api";
import AsteriskPairPanel from "../components/AsteriskPairPanel.vue";
import AsteriskVersionsPanel from "../components/AsteriskVersionsPanel.vue";

interface Q { id: string; title: string; needs_arg: boolean; arg_hint: string }
const list = ref<Q[]>([]);
const qid = ref(""); const arg = ref("");
const result = ref<{ command: string; output: string; truncated: boolean } | null>(null);
const error = ref(""); const busy = ref(false);
const current = computed(() => list.value.find((q) => q.id === qid.value));

async function run() {
  busy.value = true; error.value = "";
  try { result.value = await api("POST", "/api/maintenance/asterisk/query", { id: qid.value, arg: arg.value }); }
  catch (e) { error.value = (e as Error).message; result.value = null; } finally { busy.value = false; }
}
const copy = () => { void navigator.clipboard?.writeText(result.value?.output ?? ""); };
onMounted(async () => {
  try { list.value = await api<Q[]>("GET", "/api/maintenance/asterisk/queries"); qid.value = list.value[0]?.id ?? ""; }
  catch (e) { error.value = (e as Error).message; }
});
</script>

<style scoped>
.row { display: flex; gap: 10px; flex-wrap: wrap; align-items: flex-end; margin: 8px 0; }
.row label { display: flex; flex-direction: column; gap: 4px; }
.small { font-size: 0.85rem; }
.logbox { max-height: 28rem; overflow: auto; white-space: pre; }
</style>
