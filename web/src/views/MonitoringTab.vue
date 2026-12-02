<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="panel">
    <h2>Выгрузка для систем мониторинга</h2>
    <p class="muted">Станция отдаёт своё состояние по HTTP: количество добавочных по состояниям, звонки, линии, открытые события, занятость дисков, тревоги, непрослушанные сообщения, плохие звонки за час. Доступ — по токену API с правом «reports.view» (Безопасность → Пользователи и доступ → Токены API), заголовок <code>Authorization: Bearer &lt;токен&gt;</code>.</p>
    <div class="setting-line kv"><span>Prometheus</span><code class="mono">{{ origin }}/api/metrics</code></div>
    <div class="setting-line kv"><span>Zabbix (JSON)</span><code class="mono">{{ origin }}/api/metrics.json</code></div>
    <p class="muted">Prometheus: добавьте задание <code>scrape_configs</code> с <code>metrics_path: /api/metrics</code> и <code>authorization: {credentials: &lt;токен&gt;}</code>. Zabbix: элемент данных «HTTP-агент» на адрес JSON с заголовком Authorization, затем зависимые элементы с предобработкой JSONPath, например <code>$.nodus_calls_active</code>. Подробнее — в docs/MONITORING.md.</p>
  </section>
  <section class="card scroll">
    <table>
      <thead><tr><th>Показатель (ключ для Zabbix)</th><th>Значение сейчас</th></tr></thead>
      <tbody>
        <tr v-for="(v, k) in values" :key="k"><td class="mono">{{ k }}</td><td>{{ v }}</td></tr>
        <tr v-if="!Object.keys(values).length"><td colspan="2" class="muted">Нет данных</td></tr>
      </tbody>
    </table>
  </section>
  <div><button title="Обновить показатели" @click="load">Обновить</button></div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api } from "../api";

const values = ref<Record<string, number>>({});
const error = ref("");
const origin = location.origin;
async function load() {
  try { values.value = await api<Record<string, number>>("GET", "/api/metrics.json"); error.value = ""; } catch (e) { error.value = (e as Error).message; }
}
onMounted(load);
</script>
