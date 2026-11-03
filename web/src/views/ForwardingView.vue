<template>
  <header class="head">
    <div>
      <h1>Переадресация</h1>
      <div class="muted sub">У кого из добавочных что стоит: куда, при каком условии и в какие даты</div>
    </div>
  </header>
  <div class="bar left">
    <input title="Поиск по части номера или имени добавочного или того, куда ведёт переадресация" v-model="q" type="search" placeholder="Номер или имя" aria-label="Поиск" @input="load" />
    <select title="Показать переадресации только с выбранным условием" v-model="condition" aria-label="Условие" @change="load">
      <option value="">Все условия</option>
      <option v-for="c in CONDITIONS" :key="c.value" :value="c.value">{{ c.label }}</option>
    </select>
    <select title="Показать только действующие, ждущие начала, закончившиеся или выключенные" v-model="status" aria-label="Состояние" @change="load">
      <option value="">Любое состояние</option>
      <option value="active">Действует</option>
      <option value="scheduled">По расписанию</option>
      <option value="ended">Закончилась</option>
      <option value="off">Выключена</option>
    </select>
    <button title="Поставить переадресацию одному или нескольким добавочным сразу, например на время отпуска" class="primary end" @click="openAdd">Добавить</button>
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="note" class="ok-note" role="status">{{ note }}</div>

  <section class="card scroll">
    <table>
      <thead>
        <tr><th>Номер</th><th>Имя</th><th>Условие</th><th>Куда</th><th>Номер назначения</th><th>Имя назначения</th><th>Период</th><th>Состояние</th><th>Действия</th></tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id">
          <td class="mono strong">{{ r.number }}</td>
          <td>{{ r.name }}</td>
          <td>{{ r.condition_label }}</td>
          <td>{{ KIND[r.dest_type] }}<span v-if="r.external" class="warn" title="Звонки на внешний номер идут через городскую линию и оплачиваются"> ⚠</span></td>
          <td class="mono">{{ r.target.number ?? "—" }}</td>
          <td>{{ r.target.name || "—" }}</td>
          <td class="small nowrap">{{ period(r) }}</td>
          <td><span :class="['badge', r.status]">{{ r.status_label }}</span></td>
          <td class="actions">
            <button :title="`Изменить переадресацию добавочного ${r.number}`" class="mini" @click="openEdit(r)">Изменить</button>
            <button :title="`Снять переадресацию добавочного ${r.number}`" class="mini danger" @click="remove(r)">Снять</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="9" class="muted">Переадресаций нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Переадресация" : "Новая переадресация" }}</h2>
      <fieldset v-if="!editId" class="grp">
        <legend>Кому ставим</legend>
        <input title="Найти добавочный по части номера или имени" v-model="pick" type="search" placeholder="Номер или имя" aria-label="Найти добавочный" />
        <div class="pick">
          <label v-for="e in pickList" :key="e.id" class="chk">
            <input :title="`Поставить переадресацию добавочному ${e.number}`" v-model="form.extension_ids" type="checkbox" :value="e.id" /> <span class="mono">{{ e.number }}</span> {{ e.name }}
          </label>
        </div>
        <div class="muted small">Выбрано: {{ form.extension_ids.length }}</div>
      </fieldset>
      <div v-else class="muted">Добавочный {{ editRow?.number }} · {{ editRow?.name }}</div>
      <label class="field">Условие
        <select title="Когда переадресация срабатывает: всегда или только если номер занят, не отвечает или недоступен. «Недоступен» — телефон не зарегистрирован или станция уже отметила его как не отвечающий на проверки связи (до 1 минуты после обрыва); пока отметки нет, вызов звонит до конца времени и считается «Не отвечает»" v-model="form.condition" :disabled="!!editId">
          <option v-for="c in CONDITIONS" :key="c.value" :value="c.value">{{ c.label }}</option>
        </select>
      </label>
      <label class="field">Куда
        <select title="Добавочный, группа вызова или внешний номер" v-model="form.dest_type">
          <option value="extension">Добавочный</option>
          <option value="ring_group">Группа вызова</option>
          <option value="external">Внешний номер</option>
        </select>
      </label>
      <label v-if="form.dest_type === 'extension'" class="field">Добавочный назначения
        <select title="Добавочный, на который уйдёт вызов" v-model.number="form.dest_id" required>
          <option :value="0" disabled>Выберите</option>
          <option v-for="e in extensions" :key="e.id" :value="e.id">{{ e.number }} · {{ e.name }}</option>
        </select>
      </label>
      <label v-else-if="form.dest_type === 'ring_group'" class="field">Группа вызова
        <select title="Группа, в которую уйдёт вызов" v-model.number="form.dest_id" required>
          <option :value="0" disabled>Выберите</option>
          <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.number }} · {{ g.name }}</option>
        </select>
      </label>
      <template v-else>
        <label class="field">Внешний номер
          <input title="Номер, на который уйдёт вызов, в том виде, как его набирают с телефона, например 89271234567" v-model="form.dest_number" class="mono" inputmode="tel" required />
        </label>
        <div class="alert" role="note">Вызов пойдёт через городскую линию и будет оплачен станцией. Права набора берутся от переадресуемого добавочного.</div>
      </template>
      <label class="field">С даты
        <input title="С какого дня переадресация действует; пусто — сразу" v-model="form.starts_on" type="date" />
      </label>
      <label class="field">По дату
        <input title="Последний день переадресации включительно; после него она отключится сама; пусто — без срока" v-model="form.ends_on" type="date" />
      </label>
      <label class="field">Заметка
        <input title="Причина или комментарий, например отпуск" v-model="form.note" maxlength="255" />
      </label>
      <label class="chk"><input title="Выключенная переадресация сохраняется, но не действует" v-model="form.enabled" type="checkbox" /> Включена</label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить переадресацию" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api, type ExtensionRow, type ForwardRow, type RingGroupRow } from "../api";

const CONDITIONS = [
  { value: "always", label: "Всегда" },
  { value: "busy", label: "Занято" },
  { value: "no_answer", label: "Не отвечает" },
  { value: "unavailable", label: "Недоступен" },
];
const KIND: Record<string, string> = { extension: "Добавочный", ring_group: "Группа вызова", external: "Внешний номер" };

const rows = ref<ForwardRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const groups = ref<RingGroupRow[]>([]);
const q = ref("");
const condition = ref("");
const status = ref("");
const error = ref("");
const note = ref("");
const pick = ref("");

const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const editRow = ref<ForwardRow | null>(null);
const form = reactive({
  extension_ids: [] as number[], condition: "always", dest_type: "extension", dest_id: 0,
  dest_number: "", starts_on: "", ends_on: "", enabled: true, note: "",
});

const pickList = computed(() => {
  const s = pick.value.trim().toLowerCase();
  return extensions.value.filter((e) => !s || `${e.number} ${e.name}`.toLowerCase().includes(s));
});

function period(r: ForwardRow) {
  const f = (d: string | null) => (d ? d.split("-").reverse().join(".") : "");
  if (!r.starts_on && !r.ends_on) return "без срока";
  return `${r.starts_on ? "с " + f(r.starts_on) : ""} ${r.ends_on ? "по " + f(r.ends_on) : ""}`.trim();
}

async function load() {
  error.value = "";
  try {
    const params = new URLSearchParams();
    if (q.value.trim()) params.set("q", q.value.trim());
    if (condition.value) params.set("condition", condition.value);
    if (status.value) params.set("status", status.value);
    rows.value = await api<ForwardRow[]>("GET", `/api/forwards?${params}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(async () => {
  await load();
  try {
    [extensions.value, groups.value] = await Promise.all([
      api<ExtensionRow[]>("GET", "/api/extensions"),
      api<RingGroupRow[]>("GET", "/api/ring-groups"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
});

function openAdd() {
  editId.value = null;
  editRow.value = null;
  pick.value = "";
  Object.assign(form, { extension_ids: [], condition: "always", dest_type: "extension", dest_id: 0,
    dest_number: "", starts_on: "", ends_on: "", enabled: true, note: "" });
  dlg.value?.showModal();
}
function openEdit(r: ForwardRow) {
  editId.value = r.id;
  editRow.value = r;
  Object.assign(form, { extension_ids: [r.extension_id], condition: r.condition, dest_type: r.dest_type,
    dest_id: r.dest_id ?? 0, dest_number: r.dest_number ?? "", starts_on: r.starts_on ?? "",
    ends_on: r.ends_on ?? "", enabled: r.enabled, note: r.note ?? "" });
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body = {
    condition: form.condition, dest_type: form.dest_type,
    dest_id: form.dest_type === "external" ? null : form.dest_id || null,
    dest_number: form.dest_type === "external" ? form.dest_number : null,
    starts_on: form.starts_on || null, ends_on: form.ends_on || null,
    enabled: form.enabled, note: form.note || null,
  };
  try {
    if (editId.value) {
      await api("PUT", `/api/forwards/${editId.value}`, body);
      note.value = "Переадресация сохранена";
    } else {
      const r = await api<{ count: number }>("POST", "/api/forwards", { ...body, extension_ids: form.extension_ids });
      note.value = `Переадресация поставлена добавочным: ${r.count}`;
    }
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(r: ForwardRow) {
  if (!confirm(`Снять переадресацию (${r.condition_label.toLowerCase()}) с добавочного ${r.number}?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/forwards/${r.id}`);
    note.value = "Переадресация снята";
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
</script>

<style scoped>
.pick { max-height: 180px; overflow: auto; display: flex; flex-direction: column; gap: 4px; border: 1px solid var(--border); border-radius: 8px; padding: 8px; }
.warn { color: var(--warn, #b45309); cursor: help; }
.badge.active { color: var(--ok, #15803d); }
.badge.ended, .badge.off { color: var(--muted); }
</style>
