<template>
  <header class="head">
    <div>
      <h1>Узлы</h1>
      <div class="muted sub">Главный и резервный сервер · обновляется каждые 5 секунд</div>
    </div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <section v-if="data && !data.enabled" class="card pad">
    <h2>Работает один сервер</h2>
    <p class="muted">Второй узел не подключён или служба проверки не запущена. Подключить второй сервер можно ниже, в разделе «Управление парой узлов».</p>
  </section>

  <template v-if="data?.ha">
    <div v-if="data.ha.stale" role="alert" class="alert">Данные устарели ({{ data.ha.age_seconds }} с): служба проверки узла не отвечает.</div>
    <div v-if="data.ha.local === 'primary' && data.ha.peer === 'primary'" role="alert" class="alert">
      Оба узла считают себя главными. Службы остановлены, нужно решение администратора (docs/HA.md, раздел «Два главных»).
    </div>
    <div v-if="data.ha.fenced" role="alert" class="alert">
      Этот узел остановлен как проигравший при двух главных: его базу нужно заменить копией с соседа (docs/HA.md).
    </div>
    <div v-if="servicesDown.length" role="alert" class="alert">
      Этот узел главный, но не работают службы: {{ servicesDown.join(", ") }}. Станция не принимает звонки; посмотрите журналы в «Обслуживании».
    </div>
    <div v-if="data.ha.watch === false" role="alert" class="alert">Не отвечают контрольные адреса (шлюз или NAS). На работу АТС это не влияет.</div>
    <div class="stats">
      <section class="card stat"><div class="n">{{ ROLE[data.ha.local] ?? data.ha.local }}</div><div class="muted">этот узел: {{ data.ha.node }} ({{ data.ha.address }})</div></section>
      <section class="card stat"><div class="n">{{ data.ha.peer ? ROLE[data.ha.peer] : "нет связи" }}</div><div class="muted">соседний узел ({{ data.ha.peer_address }})</div></section>
      <section class="card stat"><div class="n">{{ data.ha.vip_held ? "здесь" : "не здесь" }}</div><div class="muted">общий адрес {{ data.ha.vip }}</div></section>
      <section class="card stat"><div class="n">{{ data.ha.watch === null ? "не заданы" : data.ha.watch ? "отвечают" : "нет ответа" }}</div><div class="muted">шлюз, NAS (только уведомление)</div></section>
      <section class="card stat">
        <div class="n">{{ repl }}</div><div class="muted">репликация базы</div>
      </section>
    </div>
  </template>

  <section v-if="data?.enabled" class="card pad" aria-label="Копирование записей">
    <h2>Записи разговоров на втором узле</h2>
    <p>
      Ждут копирования: <b>{{ data.recordings.pending }}</b>
      <span v-if="data.recordings.missing"> · потеряно (нет ни на одном узле): <b>{{ data.recordings.missing }}</b></span>
    </p>
    <p v-if="data.recordings.last" class="muted">
      Последний проход: {{ new Date(data.recordings.last.at * 1000).toLocaleString("ru-RU") }} —
      {{ data.recordings.last.ok ? `успешно (отдано ${data.recordings.last.pushed ?? 0}, получено ${data.recordings.last.pulled ?? 0})` : `ошибка: ${data.recordings.last.error}` }}
    </p>
    <p v-else class="muted">Копирование ещё не запускалось.</p>
  </section>

  <section v-if="data?.nodes.length" class="card scroll">
    <h2 class="pad">Узлы в базе</h2>
    <table>
      <thead><tr><th>Имя</th><th>Адрес</th><th>Роль</th><th>Версия</th></tr></thead>
      <tbody><tr v-for="n in data.nodes" :key="n.id"><td>{{ n.name }}</td><td class="mono">{{ n.address }}</td><td>{{ ROLE[n.role] ?? n.role }}</td><td>{{ n.version ?? "—" }}</td></tr></tbody>
    </table>
  </section>

  <section v-if="data" class="card scroll">
    <h2 class="pad">Предупреждения</h2>
    <table>
      <thead><tr><th>Когда</th><th>Что случилось</th></tr></thead>
      <tbody>
        <tr v-for="a in data.alerts" :key="a.id"><td class="nowrap">{{ new Date(a.at).toLocaleString("ru-RU") }}</td><td>{{ a.message }}</td></tr>
        <tr v-if="!data.alerts.length"><td colspan="2" class="muted">Предупреждений нет</td></tr>
      </tbody>
    </table>
  </section>

  <HaSetup v-if="can('nodes.manage')" />
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api, type NodesInfo } from "../api";
import HaSetup from "../components/HaSetup.vue";
import { can } from "../session";

const ROLE: Record<string, string> = { primary: "Главный", active: "Главный", standby: "Резервный", unknown: "Неизвестно", down: "Не работает" };
const data = ref<NodesInfo | null>(null);
const error = ref("");
let timer: number | undefined;

const servicesDown = computed(() =>
  Object.entries(data.value?.ha?.services ?? {}).filter(([, ok]) => !ok).map(([name]) => name).sort());
const repl = computed(() => {
  const h = data.value?.ha;
  if (!h) return "—";
  if (h.replication.length) {
    const r = h.replication[0];
    const lag = r.replay_lag_s === null ? "" : `, отставание ${r.replay_lag_s.toFixed(1)} с`;
    return `${r.state === "streaming" ? "идёт" : r.state}${lag}`;
  }
  if (h.receiver) return h.receiver.status === "streaming" ? "идёт" : h.receiver.status;
  return h.local === "primary" ? "резервный не подключён" : "нет";
});

async function load() {
  try { data.value = await api<NodesInfo>("GET", "/api/nodes"); error.value = ""; } catch (e) { error.value = (e as Error).message; }
}
onMounted(() => { void load(); timer = window.setInterval(load, 5000); });
onUnmounted(() => window.clearInterval(timer));
</script>
