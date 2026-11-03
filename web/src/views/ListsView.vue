<template>
  <header class="head">
    <div>
      <component :is="embedded ? 'h2' : 'h1'">Чёрный и белый список</component>
      <div class="muted sub">Номера и маски для входящих вызовов · белый список выше чёрного</div>
    </div>
    <div class="bar"><a title="Скачать записи выбранного списка в файле CSV" class="btn" :href="`/api/number-lists-export.csv?kind=${kind}`" download>Экспорт CSV</a></div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div class="layout">
    <div class="main">
      <div class="tabs" role="tablist">
        <button v-for="t in kinds" :key="t.id" :title="`Показать записи списка ${t.title}`" role="tab" :aria-selected="kind === t.id"
          :class="['tab', { on: kind === t.id }]" @click="kind = t.id">{{ t.title }} ({{ count(t.id) }})</button>
      </div>
      <div class="chips" aria-label="Источник">
        <span class="muted small">Источник:</span>
        <button v-for="s in sources" :key="s.id" :title="`Оставить только записи с источником ${s.title}`" :aria-pressed="source === s.id"
          :class="['mini', { on: source === s.id }]" @click="source = s.id">{{ s.title }}</button>
      </div>
      <section class="card scroll">
        <table>
          <thead><tr><th>Номер или маска</th><th>Тип</th><th>Источник</th><th>Область</th><th>Действует до</th><th>Комментарий</th><th></th></tr></thead>
          <tbody>
            <tr v-for="e in shown" :key="e.id">
              <td class="mono">{{ e.pattern }}</td>
              <td>{{ TYPES[e.type] }}</td>
              <td>{{ SRC[e.source] }}</td>
              <td>{{ e.scope }}</td>
              <td class="nowrap">{{ e.valid_until ? date(e.valid_until) : "бессрочно" }}</td>
              <td>{{ e.comment || "—" }}</td>
              <td><button :title="`Удалить ${e.pattern} из списка; звонки с него снова будут обрабатываться как обычно`" v-if="can('antifraud.manage')" class="mini danger" :aria-label="`Удалить ${e.pattern}`" @click="remove(e)">Удалить</button></td>
            </tr>
            <tr v-if="!shown.length"><td colspan="7" class="muted">Записей нет</td></tr>
          </tbody>
        </table>
      </section>
      <div class="muted small">Записей: {{ shown.length }} · список «{{ kind === "black" ? "Чёрный" : "Белый" }}»</div>
    </div>

    <aside class="side">
      <form v-if="can('antifraud.manage')" class="card form" @submit.prevent="add">
        <h2>Добавить запись</h2>
        <label class="field">Номер или маска
          <input title="Номер или маска: X — любая цифра, * в конце — любое продолжение" v-model="form.pattern" required class="mono" placeholder="8495* или 8927555XXXX" />
        </label>
        <label class="field">Область
          <select title="На какие вызовы действует запись: на всю станцию или на одну группу" v-model.number="form.group">
            <option :value="0">Вся станция</option>
            <option v-for="g in groups" :key="g.id" :value="g.id">Группа «{{ g.name }}»</option>
          </select>
        </label>
        <label class="field">Действует до (пусто — бессрочно)
          <input title="Дата, после которой запись перестанет действовать; пусто — без срока" v-model="form.until" type="date" />
        </label>
        <label class="field">Комментарий
          <input title="Пояснение, почему номер в списке" v-model="form.comment" />
        </label>
        <div class="hint muted small">X — любая цифра, * в конце — любое продолжение.</div>
        <button title="Добавить запись в выбранный список; она начнёт действовать сразу" class="primary">Добавить в список «{{ kind === "black" ? "Чёрный" : "Белый" }}»</button>
      </form>

      <section v-if="can('antifraud.manage')" class="card form">
        <h2>Импорт файлом</h2>
        <label class="field">Файл CSV
          <input title="Выберите CSV-файл со списком номеров; сначала будет проверка" type="file" accept=".csv,text/csv" @change="pickFile" />
        </label>
        <div v-if="preview" role="status">
          Строк в файле: <b>{{ preview.total }}</b> · к применению: <b>{{ preview.ok }}</b> · с ошибками: <b>{{ preview.errors.length }}</b>
          <ul class="errs"><li v-for="e in preview.errors.slice(0, 8)" :key="e.line">строка {{ e.line }}: {{ e.error }}</li></ul>
        </div>
        <div class="muted small">Столбцы: номер; тип; область; действует до; комментарий.</div>
        <button title="Записать проверенные строки в список; строки с ошибками будут пропущены" :disabled="!preview || !preview.ok" @click="applyImport">Применить</button>
        <div v-if="applied !== null" role="status" class="ok-note">Применено: {{ applied }}</div>
      </section>

      <section class="card form">
        <h2>Проверить номер</h2>
        <input title="Введите номер, чтобы узнать, как станция обработает его вызов" v-model="q" aria-label="Номер для проверки" class="mono" placeholder="Номер звонившего" @input="check" />
        <div v-if="result" role="status" class="result">
          <b v-if="result.verdict === 'white'">Будет пропущен</b>
          <b v-else-if="result.verdict === 'black'">Будет отклонён или помечен</b>
          <b v-else>Совпадений нет</b>
          <div v-if="result.white" class="small">Белый список: <span class="mono">{{ result.white.pattern }}</span></div>
          <div v-if="result.black" class="small">Чёрный список: <span class="mono">{{ result.black.pattern }}</span><span v-if="result.white"> (не применяется)</span></div>
        </div>
      </section>
    </aside>
  </div>
</template>

<script setup lang="ts">
defineProps<{ embedded?: boolean }>();
import { computed, onMounted, reactive, ref } from "vue";
import { api, type GroupRow, type ListEntry } from "../api";
import { can } from "../session";

interface Check { verdict: "white" | "black" | null; white: ListEntry | null; black: ListEntry | null }
const TYPES = { exact: "Точный", prefix: "Префикс", mask: "Маска" };
const SRC = { manual: "вручную", file: "файл", complaint: "жалоба сотрудников", event: "лента антифрода" };
const kinds = [{ id: "black", title: "Чёрный" }, { id: "white", title: "Белый" }] as const;
const sources = [
  { id: "", title: "Все" }, { id: "manual", title: "Вручную" }, { id: "complaint", title: "Жалобы" },
  { id: "event", title: "Лента" }, { id: "file", title: "Файл" },
];

const entries = ref<ListEntry[]>([]);
const groups = ref<GroupRow[]>([]);
const kind = ref<"black" | "white">("black");
const source = ref("");
const error = ref("");
const q = ref("");
const result = ref<Check | null>(null);
const form = reactive({ pattern: "", group: 0, until: "", comment: "" });
const csvText = ref("");
const preview = ref<{ total: number; ok: number; errors: { line: number; error: string }[] } | null>(null);
const applied = ref<number | null>(null);

const shown = computed(() => entries.value.filter((e) => e.list_kind === kind.value && (!source.value || e.source === source.value)));
const count = (k: string) => entries.value.filter((e) => e.list_kind === k).length;
const date = (iso: string) => new Date(iso).toLocaleDateString("ru-RU");

async function load() {
  try {
    [entries.value, groups.value] = await Promise.all([
      api<ListEntry[]>("GET", "/api/number-lists"),
      api<GroupRow[]>("GET", "/api/groups"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

async function run(fn: () => Promise<unknown>) {
  error.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
const add = () => run(async () => {
  await api("POST", "/api/number-lists", {
    list_kind: kind.value, pattern: form.pattern, scope_group_id: form.group || null,
    valid_until: form.until ? `${form.until}T23:59:59Z` : null, comment: form.comment || null,
  });
  Object.assign(form, { pattern: "", until: "", comment: "" });
});
const remove = (e: ListEntry) => confirm(`Удалить «${e.pattern}»?`) ? run(() => api("DELETE", `/api/number-lists/${e.id}`)) : undefined;

async function pickFile(ev: Event) {
  const f = (ev.target as HTMLInputElement).files?.[0];
  preview.value = null;
  applied.value = null;
  if (!f) return;
  csvText.value = await f.text();
  try {
    preview.value = await api("POST", "/api/number-lists-import", { list_kind: kind.value, csv: csvText.value });
  } catch (e) {
    error.value = (e as Error).message;
  }
}
const applyImport = () => run(async () => {
  const r = await api<{ applied: number }>("POST", "/api/number-lists-import", {
    list_kind: kind.value, csv: csvText.value, apply: true,
  });
  applied.value = r.applied;
  preview.value = null;
});
async function check() {
  result.value = null;
  if (!q.value.trim()) return;
  try {
    result.value = await api<Check>("GET", `/api/number-lists-check?number=${encodeURIComponent(q.value.trim())}`);
  } catch {
    /* пока вводят — ошибки не показываем */
  }
}
</script>

<style scoped>
.btn { display: inline-flex; align-items: center; min-height: 44px; padding: 0 18px; border-radius: 8px;
  border: 1px solid var(--border); background: var(--surface); color: var(--text); text-decoration: none; }
.layout { display: flex; flex-wrap: wrap; gap: 16px; align-items: flex-start; }
.main { flex: 999 1 640px; min-width: 0; display: flex; flex-direction: column; gap: 12px; }
.side { flex: 1 1 300px; display: flex; flex-direction: column; gap: 16px; }
.side .card { padding: 16px; }
.side h2 { margin: 0; font-size: 16px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.mini.on { background: var(--primary); color: var(--on-primary); border-color: var(--primary); }
.errs { margin: 6px 0 0; padding-left: 18px; font-size: 13px; }
.result { padding: 10px; border-radius: 8px; background: var(--soft); display: flex; flex-direction: column; gap: 4px; }
</style>
