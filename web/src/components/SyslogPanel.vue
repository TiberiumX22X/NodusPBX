<template>
  <section class="panel" aria-label="Внешний syslog">
    <h2>Пересылка на внешний syslog</h2>
    <SettingsForm :fields="SYSLOG_FIELDS" :lead="SYSLOG_LEAD" save-title="Сохранить настройки пересылки на syslog-сервер" @saved="load" />
    <div class="card pad bar">
      <button class="primary" title="Отправить на сохранённый адрес одно проверочное сообщение; сначала сохраните настройки" :disabled="busy" @click="test">Проверить отправку</button>
      <span v-if="info" role="status" class="ok-note">{{ info }}</span>
      <span v-if="error" role="alert" class="alert">{{ error }}</span>
      <span v-if="data" class="muted">{{ last }}</span>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { api } from "../api";
import { when } from "../format";
import { SYSLOG_FIELDS, SYSLOG_LEAD } from "../settingsFields";
import SettingsForm from "./SettingsForm.vue";

interface Data { enabled: boolean; last_at: string | null; last_count: number | null }
const data = ref<Data | null>(null);
const busy = ref(false); const error = ref(""); const info = ref("");
const last = computed(() => {
  const d = data.value;
  if (!d) return "";
  if (!d.enabled) return "Пересылка выключена";
  return d.last_at ? `Последняя отправка: ${when(d.last_at)} (записей: ${d.last_count ?? 0})` : "Новых записей пока не было";
});

async function load() {
  try { data.value = await api<Data>("GET", "/api/maintenance/syslog"); } catch (e) { error.value = (e as Error).message; }
}
async function test() {
  busy.value = true; error.value = ""; info.value = "";
  try { info.value = (await api<{ message: string }>("POST", "/api/maintenance/syslog/test")).message; }
  catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
onMounted(() => { void load(); });
</script>

<style scoped>
.bar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin-top: 12px; }
</style>
