<template>
  <header class="head">
    <div>
      <h1>Справочник</h1>
      <div class="muted sub">Сотрудники и номера, которые видят телефоны</div>
    </div>
    <div class="bar">
      <button title="Подтянуть справочник из Active Directory или другого каталога LDAP" :class="{ primary: showLdap }" @click="showLdap = !showLdap; showOnec = false">Из AD/LDAP</button>
      <button title="Подтянуть справочник из 1С: по сети или из файла" :class="{ primary: showOnec }" @click="showOnec = !showOnec; showLdap = false">Из 1С</button>
      <button title="Загрузить записи справочника из файла CSV" @click="pickFile">Импорт</button>
      <a title="Скачать весь справочник в файле CSV" class="btn" href="/api/directory-export.csv" download>Экспорт</a>
      <button title="Добавить нового сотрудника в справочник" class="primary" @click="openDlg(null)">Добавить</button>
      <input title="Выбор файла CSV для импорта справочника" ref="file" type="file" accept=".csv,text/csv" hidden @change="importFile" />
    </div>
  </header>
  <LdapPanel v-if="showLdap" @changed="load" />
  <OnecPanel v-if="showOnec" @changed="load" />
  <div class="tabs" aria-label="Подразделения">
    <button title="Показать сотрудников всех подразделений" :class="['tab', { on: dept === '' }]" @click="setDept('')">Все</button>
    <button :title="`Показать только подразделение ${d}`" v-for="d in departments" :key="d" :class="['tab', { on: dept === d }]" @click="setDept(d)">{{ d }}</button>
  </div>
  <div class="bar left">
    <label class="chk"><input title="Показать также уволенных сотрудников; на телефонах они не отображаются" v-model="showDismissed" type="checkbox" /> Показывать уволенных</label>
    <input title="Поиск по части ФИО, должности или номера" v-model="q" type="search" placeholder="ФИО, должность или номер" aria-label="Поиск" @input="load" />
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="note" class="ok-note" role="status">{{ note }}</div>

  <div class="layout">
    <section class="card scroll">
      <table>
        <thead>
          <tr><th>ФИО</th><th>Должность</th><th>Подразделение</th><th>Внутр.</th><th>Мобильный</th><th>Почта</th><th>Статус</th><th>Замещающий</th><th>На телефонах</th><th>Действия</th></tr>
        </thead>
        <tbody>
          <tr v-for="r in visibleRows" :key="r.id" :class="{ muted: r.status === 'dismissed' }">
            <td class="strong">{{ r.full_name }}</td>
            <td>{{ r.position || "—" }}</td>
            <td>{{ r.department || "—" }}</td>
            <td class="mono">{{ r.number ?? "—" }}</td>
            <td class="mono small nowrap">{{ r.mobile || "—" }}</td>
            <td class="small">{{ r.email || "—" }}</td>
            <td>{{ r.status === "dismissed" ? `Уволен${r.dismissed_at ? " " + new Date(r.dismissed_at).toLocaleDateString("ru-RU") : ""}` : "Работает" }}</td>
            <td>{{ r.substitute || "—" }}</td>
            <td>
              <button role="switch" :title="`Показывать или скрывать ${r.full_name} в телефонной книге аппаратов`" :aria-checked="r.show_on_phones" :aria-label="`На телефонах: ${r.full_name}`"
                class="mini" @click="toggle(r)">{{ r.show_on_phones ? "Виден" : "Скрыт" }}</button>
            </td>
            <td class="actions">
              <button :title="`Изменить запись справочника ${r.full_name}`" class="mini" @click="openDlg(r)">Изменить</button>
              <button :title="`Удалить ${r.full_name} из справочника; с телефонов запись пропадёт`" class="mini danger" @click="remove(r)">Удалить</button>
            </td>
          </tr>
          <tr v-if="!rows.length"><td colspan="10" class="muted">Записей нет</td></tr>
        </tbody>
      </table>
    </section>
    <aside class="card phone" aria-label="Так увидит телефон">
      <h2>Так увидит телефон</h2>
      <div class="muted small">Показано на телефонах: {{ visibleCount }}</div>
      <ul>
        <li v-for="p in phone" :key="p.id"><span>{{ p.full_name }}</span><span class="mono">{{ p.number }}</span></li>
      </ul>
    </aside>
  </div>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Запись справочника" : "Новая запись" }}</h2>
      <label class="field">ФИО
        <input title="Фамилия, имя и отчество сотрудника полностью" v-model="form.full_name" required maxlength="128" />
      </label>
      <label class="field">Должность
        <input title="Должность, например инженер связи" v-model="form.position" />
      </label>
      <label class="field">Подразделение
        <input title="Подразделение: выберите из списка или впишите новое" v-model="form.department" list="depts" />
        <datalist id="depts"><option v-for="d in departments" :key="d" :value="d" /></datalist>
      </label>
      <label class="field">Внутренний номер
        <select title="Внутренний номер сотрудника на АТС" v-model="form.number">
          <option value="">Без номера</option>
          <option v-for="e in extensions" :key="e.id" :value="e.number">{{ e.number }} · {{ e.name }}</option>
        </select>
      </label>
      <label class="field">Мобильный
        <input title="Мобильный телефон в любом удобном виде, например 89271234567" v-model="form.mobile" class="mono" inputmode="tel" />
      </label>
      <label class="field">Почта
        <input title="Электронная почта сотрудника" v-model="form.email" type="email" maxlength="254" />
      </label>
      <label class="field">Статус
        <select title="Уволенный сотрудник не показывается на телефонах" v-model="form.status">
          <option value="active">Работает</option>
          <option value="dismissed">Уволен</option>
        </select>
      </label>
      <label class="field">Замещающий
        <select title="Сотрудник, который замещает этого при отсутствии" v-model.number="form.substitute_id">
          <option :value="0">Нет</option>
          <option v-for="r in all.filter((x) => x.id !== editId)" :key="r.id" :value="r.id">{{ r.full_name }}</option>
        </select>
      </label>
      <label class="chk"><input title="Если отмечено, запись попадает в телефонную книгу аппаратов" v-model="form.show_on_phones" type="checkbox" /> Показывать на телефонах</label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить запись справочника" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api, type DirectoryRow, type ExtensionRow } from "../api";
import LdapPanel from "./LdapPanel.vue";
import OnecPanel from "./OnecPanel.vue";

const rows = ref<DirectoryRow[]>([]);
const all = ref<DirectoryRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const showLdap = ref(false);
const showOnec = ref(false);
const showDismissed = ref(false);
const q = ref(new URLSearchParams(location.hash.split("?")[1] ?? "").get("q") ?? "");
const dept = ref("");
const error = ref("");
const note = ref("");
const file = ref<HTMLInputElement | null>(null);

const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const form = reactive({
  full_name: "", position: "", department: "", number: "", mobile: "", substitute_id: 0, show_on_phones: true, email: "", status: "active",
});

const departments = computed(() =>
  [...new Set(all.value.map((r) => r.department).filter((x): x is string => !!x))].sort((a, b) => a.localeCompare(b, "ru")));
const visibleRows = computed(() => rows.value.filter((r) => showDismissed.value || r.status !== "dismissed"));
const shown = computed(() => all.value.filter((r) => r.show_on_phones && r.number && r.status !== "dismissed"));
const visibleCount = computed(() => shown.value.length);
const phone = computed(() => shown.value.slice(0, 5));

async function load() {
  error.value = "";
  try {
    const params = new URLSearchParams();
    if (q.value.trim()) params.set("q", q.value.trim());
    if (dept.value) params.set("department", dept.value);
    [rows.value, all.value] = await Promise.all([
      api<DirectoryRow[]>("GET", `/api/directory?${params}`),
      api<DirectoryRow[]>("GET", "/api/directory"),
    ]);
    extensions.value = await api<ExtensionRow[]>("GET", "/api/extensions");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function setDept(d: string) {
  dept.value = d;
  load();
}
function openDlg(r: DirectoryRow | null) {
  editId.value = r?.id ?? null;
  Object.assign(form, {
    full_name: r?.full_name ?? "", position: r?.position ?? "", department: r?.department ?? "",
    number: r?.number ?? "", mobile: r?.mobile ?? "", substitute_id: r?.substitute_id ?? 0,
    show_on_phones: r?.show_on_phones ?? true, email: r?.email ?? "", status: r?.status ?? "active",
  });
  dlg.value?.showModal();
}
const body = (r?: DirectoryRow) =>
  r ? {
    full_name: r.full_name, position: r.position, department: r.department, number: r.number,
    mobile: r.mobile, email: r.email, status: r.status, substitute_id: r.substitute_id,
    show_on_phones: !r.show_on_phones,
  } : {
    ...form, position: form.position || null, department: form.department || null,
    number: form.number || null, mobile: form.mobile || null, email: form.email || null, substitute_id: form.substitute_id || null,
  };
async function save() {
  dlgError.value = "";
  try {
    if (editId.value) await api("PUT", `/api/directory/${editId.value}`, body());
    else await api("POST", "/api/directory", body());
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function toggle(r: DirectoryRow) {
  await run(() => api("PUT", `/api/directory/${r.id}`, body(r)));
}
async function remove(r: DirectoryRow) {
  if (confirm(`Удалить «${r.full_name}» из справочника?`)) await run(() => api("DELETE", `/api/directory/${r.id}`));
}
async function run(fn: () => Promise<unknown>) {
  error.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
function pickFile() {
  file.value?.click();
}
async function importFile(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  if (!f) return;
  note.value = "";
  await run(async () => {
    const r = await api<{ created: string[]; errors: { line: number; error: string }[] }>(
      "POST", "/api/directory-import", { csv: await f.text() });
    note.value = `Загружено: ${r.created.length}. Ошибок: ${r.errors.length}` +
      (r.errors.length ? ` — ${r.errors.slice(0, 5).map((x) => (x.line ? `строка ${x.line}: ` : "") + x.error).join("; ")}` : "");
  });
  input.value = "";
}
</script>

<style scoped>
.strong { font-weight: 500; }
.bar.left { justify-content: flex-start; }
.bar.left input[type="search"] { min-width: min(320px, 100%); }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.layout { display: flex; flex-direction: column; gap: 16px; }
.layout > section { min-width: 0; }
.phone { width: 100%; box-sizing: border-box; padding: 16px; display: flex; flex-direction: column; gap: 8px; }
.phone ul { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 6px; }
.phone li { display: flex; justify-content: space-between; gap: 8px; padding: 8px 10px; border-radius: 6px; background: var(--soft); }
.btn { display: inline-flex; align-items: center; min-height: 44px; padding: 0 18px; border-radius: 8px;
  border: 1px solid var(--border); background: var(--surface); color: var(--text); text-decoration: none; }
.chk { display: flex; gap: 8px; align-items: center; }
.chk input { min-height: 0; width: 18px; height: 18px; }
</style>
