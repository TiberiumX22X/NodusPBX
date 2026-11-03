<template>
  <section class="card pad global-search" aria-label="Общий поиск">
    <form class="row" @submit.prevent="search">
      <input
        title="Найти телефон, сотрудника, добавочный или раздел по номеру, ФИО, MAC, IP или названию"
        v-model="q"
        type="search"
        aria-label="Поиск по станции"
        placeholder="Поиск по станции: номер, ФИО, MAC, IP…"
        @input="schedule"
        @keydown.esc="clear"
      /><button
        title="Найти объекты и разделы, доступные вашей роли"
        :disabled="loading"
      >
        Найти</button
      ><button
        v-if="q"
        title="Очистить строку и результаты поиска"
        type="button"
        @click="clear"
      >
        Очистить
      </button>
    </form>
    <div v-if="error" class="alert" role="alert">{{ error }}</div>
    <ul
      v-if="q.trim() && (rows.length || sections.length)"
      class="search-results"
    >
      <li v-for="s in sections" :key="s.href">
        <a :href="s.href" :title="`Открыть раздел «${s.title}»`" @click="clear"
          >Раздел · {{ s.title }}</a
        >
      </li>
      <li v-for="r in rows" :key="`${r.kind}-${r.id}`">
        <a
          :href="r.href"
          :title="`Открыть ${r.title}: ${r.detail ?? ''}`"
          @click="clear"
          >{{ labels[r.kind] }} · {{ r.title }}
          <span class="muted">{{ r.detail }}</span></a
        >
      </li>
    </ul>
    <p v-else-if="searched && q.trim() && !loading" class="muted small">
      Совпадений в доступных вам разделах нет.
    </p>
  </section>
</template>
<script setup lang="ts">
import { computed, onUnmounted, ref } from "vue";
import { api } from "../api";
import { can } from "../session";
interface Result {
  kind: string;
  id: number;
  title: string;
  detail: string | null;
  href: string;
}
const q = ref(""),
  rows = ref<Result[]>([]),
  loading = ref(false),
  error = ref(""),
  searched = ref(false);
const labels: Record<string, string> = {
  device: "Телефон",
  extension: "Добавочный",
  employee: "Сотрудник",
};
const navigation = [
  ["devices", "Телефоны и устройства", "devices.edit"],
  ["phoneprofiles", "Профили телефонов", "devices.edit"],
  ["models", "Модели и шаблоны", "devices.edit"],
  ["firmware", "Прошивки", "devices.edit"],
  ["extensions", "Добавочные", "extensions.edit"],
  ["directory", "Справочник сотрудников", "extensions.edit"],
  ["calls", "Журнал звонков", "reports.view"],
  ["monitor", "Дашборд", "reports.view"],
  ["settings", "Настройки", "settings.edit"],
  ["maintenance", "Обслуживание и обновление", "nodes.manage"],
  ["nodes", "Узлы и отказоустойчивость", "nodes.manage"],
  ["routing", "Транки и маршруты", "routes.edit"],
];
const sections = computed(() =>
  q.value.trim()
    ? navigation
        .filter(
          ([id, title, perm]) =>
            can(perm!) &&
            `${id} ${title}`
              .toLocaleLowerCase()
              .includes(q.value.trim().toLocaleLowerCase()),
        )
        .map(([id, title]) => ({ href: `#/${id}`, title }))
    : [],
);
let timer: ReturnType<typeof setTimeout>,
  version = 0;
function schedule() {
  clearTimeout(timer);
  version++;
  rows.value = [];
  searched.value = false;
  timer = setTimeout(search, 300);
}
async function search() {
  clearTimeout(timer);
  const n = ++version,
    term = q.value.trim();
  if (!term) {
    clear();
    return;
  }
  loading.value = true;
  error.value = "";
  try {
    const result = await api<Result[]>(
      "GET",
      `/api/search?q=${encodeURIComponent(term)}`,
    );
    if (n === version) {
      rows.value = result;
      searched.value = true;
    }
  } catch (e) {
    if (n === version) error.value = (e as Error).message;
  } finally {
    if (n === version) loading.value = false;
  }
}
function clear() {
  version++;
  clearTimeout(timer);
  q.value = "";
  rows.value = [];
  loading.value = searched.value = false;
  error.value = "";
}
onUnmounted(() => {
  version++;
  clearTimeout(timer);
});
</script>
<style scoped>
.global-search {
  margin-bottom: 16px;
}
.global-search input {
  flex: 1;
  min-width: 180px;
}
.search-results {
  list-style: none;
  padding: 0;
  max-height: 320px;
  overflow-y: auto;
}
.search-results a {
  display: block;
  padding: 8px;
  overflow-wrap: anywhere;
}
</style>
