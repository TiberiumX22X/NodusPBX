<template>
  <div class="filters">
    <input title="Показать действия только этого пользователя; точный логин, применяется после ввода" v-model="loginFilter" class="mono" placeholder="Логин" aria-label="Фильтр по логину"
      @change="reload" />
    <select title="Показать только записи выбранного вида действия" v-model="actionFilter" aria-label="Фильтр по действию" @change="reload">
      <option value="">Все действия</option>
      <option v-for="(label, code) in ACTION_LABELS" :key="code" :value="code">{{ label }}</option>
    </select>
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>Время</th><th>Кто</th><th>Действие</th><th>Объект</th><th>Подробности</th></tr></thead>
      <tbody>
        <tr v-for="a in items" :key="a.id">
          <td class="mono small">{{ formatTime(a.at) }}</td>
          <td class="mono">{{ a.login ?? "—" }}</td>
          <td>{{ actionLabel(a.action) }}</td>
          <td class="mono small">{{ a.object_type ? `${a.object_type} ${a.object_id ?? ""}` : "—" }}</td>
          <td class="mono small wrap">{{ a.details ? JSON.stringify(a.details) : "" }}</td>
        </tr>
        <tr v-if="!items.length"><td colspan="5" class="muted">Записей нет</td></tr>
      </tbody>
    </table>
  </section>
  <div class="pager">
    <button title="Перейти к более новым записям журнала" :disabled="offset === 0" @click="page(-1)">Новее</button>
    <span class="muted">{{ total ? `${offset + 1}–${Math.min(offset + LIMIT, total)} из ${total}` : "" }}</span>
    <button title="Перейти к более старым записям журнала" :disabled="offset + LIMIT >= total" @click="page(1)">Старее</button>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, type AuditItem } from "../api";
import { ACTION_LABELS, actionLabel } from "../labels";
import { formatTime } from "../session";

const LIMIT = 50;
const items = ref<AuditItem[]>([]);
const total = ref(0);
const offset = ref(0);
const loginFilter = ref("");
const actionFilter = ref("");
const error = ref("");

async function load() {
  error.value = "";
  const q = new URLSearchParams({ limit: String(LIMIT), offset: String(offset.value) });
  if (loginFilter.value.trim()) q.set("login", loginFilter.value.trim());
  if (actionFilter.value) q.set("action", actionFilter.value);
  try {
    const r = await api<{ total: number; items: AuditItem[] }>("GET", `/api/audit?${q}`);
    items.value = r.items;
    total.value = r.total;
  } catch (e) {
    error.value = (e as Error).message;
  }
}
function reload() { offset.value = 0; load(); }
function page(dir: number) { offset.value = Math.max(0, offset.value + dir * LIMIT); load(); }
onMounted(load);
</script>

<style scoped>
.filters { display: flex; flex-wrap: wrap; gap: 8px; }
.small { font-size: 13px; }
.pager { display: flex; align-items: center; gap: 12px; }
</style>
