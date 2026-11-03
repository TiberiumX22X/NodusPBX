<template>
  <header class="head">
    <div>
      <h1>Отчёты</h1>
      <div class="muted sub">Выберите поля и условия, посмотрите результат, сохраните отчёт или выгрузите в Excel · автоматической рассылки нет</div>
    </div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="notice" role="status" class="ok">{{ notice }}</div>

  <div :class="['cols', { solo: !saved.length }]">
    <aside v-if="saved.length" class="card saved">
      <h2>Сохранённые отчёты</h2>
      <ul>
        <li v-for="s in saved" :key="s.id">
          <button :title="`Открыть сохранённый отчёт «${s.name}»: подставит его поля и условия`" class="link" @click="open(s)">{{ s.name }}</button>
          <button :title="`Удалить сохранённый отчёт «${s.name}» без возможности восстановления`" class="mini" :aria-label="`Удалить отчёт ${s.name}`" @click="remove(s)">Удалить</button>
        </li>
      </ul>
    </aside>

    <div class="main">
      <section class="card step">
        <h2>1. Что показать</h2>
        <div class="chips" role="group" aria-label="Поля отчёта">
          <button :title="`Включить или убрать поле «${f.title}» в отчёте`" v-for="f in allFields" :key="f.id" :aria-pressed="spec.fields.includes(f.id)"
            :class="['chip', { on: spec.fields.includes(f.id) }]" @click="toggle(f.id)">{{ f.title }}</button>
        </div>
      </section>

      <section class="card step">
        <h2>2. За какое время и для кого</h2>
        <div class="row">
          <label class="field">С даты<input title="Начало периода; если пусто, дата не ограничивается" v-model="from" type="date" /></label>
          <label class="field">По дату<input title="Конец периода включительно; если пусто, дата не ограничивается" v-model="to" type="date" /></label>
          <label class="field">Добавочный<input title="Номер добавочного, например 1001; при его указании группа не учитывается" v-model="ext" class="mono" placeholder="например 1001" /></label>
          <label class="field">Группа
            <select title="Ограничивает отчёт звонками выбранной группы номеров" v-model="group"><option value="">Все</option><option v-for="g in groups" :key="g.id" :value="String(g.id)">{{ g.name }}</option></select>
          </label>
          <label class="field">Тип звонка
            <select title="Входящие, исходящие или внутренние звонки" v-model="direction"><option value="">Все</option><option v-for="(t, k) in DIR" :key="k" :value="k">{{ t }}</option></select>
          </label>
          <label class="field">Итог
            <select title="Отбор по результату звонка: отвеченные, пропущенные и т. д." v-model="disposition"><option value="">Любой</option><option v-for="(t, k) in RESULT" :key="k" :value="k">{{ t }}</option></select>
          </label>
        </div>
        <div class="muted small">Если указан добавочный, группа не учитывается.</div>
      </section>

      <section class="card step">
        <h2>3. Результат</h2>
        <div class="row">
          <button title="Строит таблицу и показатели по выбранным полям и условиям" class="primary" :disabled="busy || !spec.fields.length" @click="preview">Показать</button>
          <button title="Скачивает все строки отчёта файлом Excel" :disabled="busy || !spec.fields.length" @click="download('xlsx')">Выгрузить в Excel</button>
          <button title="Скачивает все строки отчёта файлом CSV" :disabled="busy || !spec.fields.length" @click="download('csv')">Выгрузить в CSV</button>
          <input title="Имя, под которым отчёт появится в сохранённых" v-model="name" aria-label="Название отчёта" placeholder="Название отчёта" />
          <button title="Запоминает выбранные поля и условия под этим названием" :disabled="busy || !name.trim()" @click="save">Сохранить отчёт</button>
        </div>
      </section>

      <section v-if="kpi" class="card step" aria-label="Показатели">
        <h2>Показатели</h2>
        <div class="stats">
          <div class="stat"><div class="n">{{ kpi.summary.total }}</div><div class="muted">звонков</div></div>
          <div class="stat"><div class="n">{{ kpi.summary.answered }}</div><div class="muted">отвечено ({{ kpi.summary.answer_rate }}%)</div></div>
          <div class="stat"><div class="n">{{ kpi.summary.missed }}</div><div class="muted">пропущено</div></div>
          <div class="stat"><div class="n">{{ dur(kpi.summary.avg_talk_seconds) }}</div><div class="muted">средний разговор</div></div>
          <div class="stat"><div class="n">{{ kpi.summary.avg_wait_seconds }} с</div><div class="muted">среднее ожидание ответа</div></div>
          <div class="stat"><div class="n">{{ kpi.summary.service_level_20 === null ? "—" : kpi.summary.service_level_20 + "%" }}</div><div class="muted">входящих принято за 20 с</div></div>
        </div>
        <h3>По дням</h3>
        <div class="bars" role="img" :aria-label="`Звонков по дням: ${kpi.by_day.length} дн.`">
          <div v-for="d in kpi.by_day" :key="d.day" class="bar1" :title="`${d.day}: всего ${d.total}, пропущено ${d.missed}`">
            <div class="col" :style="{ height: pct(d.total, maxDay) + '%' }"></div><span class="lbl">{{ d.day.slice(5) }}</span>
          </div>
        </div>
        <h3>По часам</h3>
        <div class="bars" role="img" aria-label="Звонков по часам суток">
          <div v-for="(n, h) in kpi.by_hour" :key="h" class="bar1" :title="`${h}:00 — ${n}`">
            <div class="col" :style="{ height: pct(n, maxHour) + '%' }"></div><span class="lbl">{{ h }}</span>
          </div>
        </div>
        <h3>Кто отвечал чаще всего</h3>
        <table>
          <thead><tr><th>Добавочный</th><th>Имя</th><th>Звонков</th><th>Разговор</th></tr></thead>
          <tbody>
            <tr v-for="t in kpi.top_answerers" :key="t.number"><td class="mono">{{ t.number }}</td><td>{{ t.name }}</td><td>{{ t.calls }}</td><td>{{ dur(t.talk_seconds) }}</td></tr>
            <tr v-if="!kpi.top_answerers.length"><td colspan="4" class="muted">Нет отвеченных звонков</td></tr>
          </tbody>
        </table>
      </section>

      <section v-if="run" class="card scroll" aria-label="Предпросмотр">
        <h2 class="pad">Предпросмотр</h2>
        <table>
          <thead><tr><th v-for="c in run.columns" :key="c.id">{{ c.title }}</th></tr></thead>
          <tbody>
            <tr v-for="(r, i) in run.rows" :key="i"><td v-for="(v, j) in r" :key="j">{{ v }}</td></tr>
            <tr v-if="!run.rows.length"><td :colspan="run.columns.length" class="muted">Звонков по этим условиям нет</td></tr>
          </tbody>
        </table>
        <div class="pad muted small">Найдено: {{ run.total }} · показаны первые {{ run.rows.length }}; в выгрузку попадают все</div>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api, type GroupRow, type ReportKpi, type ReportRun, type ReportSpec, type SavedReportRow } from "../api";

const DIR: Record<string, string> = { internal: "Внутренний", inbound: "Входящий", outbound: "Исходящий" };
const RESULT: Record<string, string> = { answered: "Отвечен", no_answer: "Не отвечен", busy: "Занято", failed: "Ошибка", rejected: "Отклонён" };

const allFields = ref<{ id: string; title: string }[]>([]);
const spec = reactive<{ fields: string[] }>({ fields: [] });
const from = ref(""); const to = ref(""); const ext = ref(""); const group = ref("");
const direction = ref(""); const disposition = ref(""); const name = ref("");
const groups = ref<GroupRow[]>([]);
const saved = ref<SavedReportRow[]>([]);
const run = ref<ReportRun | null>(null);
const kpi = ref<ReportKpi | null>(null);
const error = ref(""); const notice = ref(""); const busy = ref(false);

const dur = (s: number) => `${Math.floor(s / 3600) ? Math.floor(s / 3600) + " ч " : ""}${Math.floor((s % 3600) / 60)} мин ${s % 60} с`;
const pct = (n: number, max: number) => (max ? Math.max(2, Math.round((100 * n) / max)) : 0);
const maxDay = computed(() => Math.max(0, ...(kpi.value?.by_day.map((d) => d.total) ?? [])));
const maxHour = computed(() => Math.max(0, ...(kpi.value?.by_hour ?? [])));

function toggle(id: string) {
  const i = spec.fields.indexOf(id);
  if (i >= 0) spec.fields.splice(i, 1);
  else spec.fields.push(id);
}
function body(): ReportSpec {
  const b: ReportSpec = { fields: [...spec.fields] };
  if (from.value) b.date_from = from.value;
  if (to.value) b.date_to = to.value;
  if (ext.value.trim()) b.extension = ext.value.trim();
  else if (group.value) b.group_id = Number(group.value);
  if (direction.value) b.direction = direction.value;
  if (disposition.value) b.disposition = disposition.value;
  return b;
}
function fill(s: ReportSpec) {
  spec.fields = [...(s.fields ?? [])];
  from.value = s.date_from ?? ""; to.value = s.date_to ?? ""; ext.value = s.extension ?? "";
  group.value = s.group_id ? String(s.group_id) : ""; direction.value = s.direction ?? "";
  disposition.value = s.disposition ?? "";
}
async function guard(fn: () => Promise<void>) {
  busy.value = true; error.value = ""; notice.value = "";
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const preview = () => guard(async () => {
  const b = body();
  [run.value, kpi.value] = await Promise.all([
    api<ReportRun>("POST", "/api/reports/run", b), api<ReportKpi>("POST", "/api/reports/kpi", b),
  ]);
});
const download = (format: "xlsx" | "csv") => guard(async () => {
  const res = await fetch("/api/reports/export", {
    method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...body(), format, title: name.value.trim() || "Отчёт" }),
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? `Ошибка ${res.status}`);
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await res.blob());
  a.download = `${name.value.trim() || "report"}.${format}`;
  a.click();
  URL.revokeObjectURL(a.href);
});
async function loadSaved() { saved.value = await api<SavedReportRow[]>("GET", "/api/reports/saved"); }
const save = () => guard(async () => {
  const existing = saved.value.find((s) => s.name === name.value.trim());
  if (existing) await api("PUT", `/api/reports/saved/${existing.id}`, { name: name.value.trim(), spec: body() });
  else await api("POST", "/api/reports/saved", { name: name.value.trim(), spec: body() });
  await loadSaved();
  notice.value = "Отчёт сохранён";
});
function open(s: SavedReportRow) { fill(s.spec); name.value = s.name; void preview(); }
const remove = (s: SavedReportRow) => guard(async () => {
  if (!confirm(`Удалить отчёт «${s.name}»?`)) return;
  await api("DELETE", `/api/reports/saved/${s.id}`);
  await loadSaved();
});

onMounted(() => guard(async () => {
  const f = await api<{ fields: { id: string; title: string }[]; default: string[] }>("GET", "/api/reports/fields");
  allFields.value = f.fields; spec.fields = [...f.default];
  groups.value = await api<GroupRow[]>("GET", "/api/groups").catch(() => []);
  await loadSaved();
}));
</script>

<style scoped>
.cols { display: grid; grid-template-columns: 240px 1fr; gap: 16px; align-items: start; }
.cols.solo { grid-template-columns: 1fr; }  /* сохранённых отчётов нет: список не нужен, фильтр на всю ширину */
@media (max-width: 800px) { .cols { grid-template-columns: 1fr; } }
.saved { padding: 16px; }
.saved h2 { margin: 0 0 8px; font-size: 15px; }
.saved ul { list-style: none; padding: 0; margin: 0; display: flex; flex-direction: column; gap: 6px; }
.saved li { display: flex; justify-content: space-between; gap: 6px; align-items: center; }
.link { background: none; border: 0; padding: 0; color: var(--primary, #1f7380); cursor: pointer; text-align: left; font: inherit; text-decoration: underline; }
.step { padding: 16px; margin-bottom: 12px; display: flex; flex-direction: column; gap: 10px; }
.step h2 { margin: 0; font-size: 15px; }
.step h3 { margin: 6px 0 0; font-size: 13px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { padding: 8px 12px; border: 1px solid var(--border, #d6e3e5); border-radius: 18px; background: transparent; cursor: pointer; color: inherit; }
.chip.on { background: var(--primary, #1f7380); color: var(--on-primary, #fff); border-color: var(--primary, #1f7380); }
.stats { display: flex; flex-wrap: wrap; gap: 20px; }
.stat .n { font-size: 22px; font-weight: 600; }
.bars { display: flex; align-items: flex-end; gap: 3px; height: 110px; overflow-x: auto; padding-bottom: 18px; }
.bar1 { flex: 1 0 16px; max-width: 40px; height: 100%; display: flex; flex-direction: column; justify-content: flex-end; align-items: center; position: relative; }
.bar1 .col { width: 100%; background: var(--primary, #1f7380); border-radius: 3px 3px 0 0; min-height: 0; }
.bar1 .lbl { position: absolute; bottom: -16px; font-size: 10px; color: var(--muted, #667); }
</style>
