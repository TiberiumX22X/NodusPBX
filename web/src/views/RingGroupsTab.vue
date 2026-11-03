<template>
  <div class="bar"><button title="Открыть форму новой группы вызова" class="primary" @click="openDlg(null)">Добавить группу</button></div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>Номер</th><th>Название</th><th>Порядок вызова</th><th>Участники</th><th>Если не ответили</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="g in rows" :key="g.id">
          <td class="mono">{{ g.number }}</td>
          <td class="strong">{{ g.name }}</td>
          <td>{{ STRATEGY[g.strategy] }}, {{ g.timeout_seconds }} с</td>
          <td>{{ g.members.map((m) => m.number).join(", ") || "—" }}</td>
          <td>{{ g.fallback }}</td>
          <td class="actions">
            <button title="Изменить параметры и состав группы" class="mini" @click="openDlg(g)">Изменить</button>
            <button title="Удалить группу; звонки на её номер перестанут приниматься" class="mini danger" @click="remove(g)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="6" class="muted">Групп нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Группа вызова" : "Новая группа вызова" }}</h2>
      <label class="field">Номер
        <input title="Внутренний номер группы, цифры; по нему вызывается вся группа" v-model="form.number" required class="mono" inputmode="numeric" />
      </label>
      <label class="field">Название
        <input title="Название группы для списков, до 128 знаков" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Порядок вызова
        <select title="Все сразу, по очереди или с запоминанием последнего ответившего" v-model="form.strategy">
          <option v-for="(t, k) in STRATEGY" :key="k" :value="k">{{ t }}</option>
        </select>
      </label>
      <label class="field">Таймаут звонка, с
        <input title="Сколько секунд звонить, прежде чем сработает переадресация, 5–600" v-model.number="form.timeout_seconds" type="number" min="5" max="600" />
      </label>
      <fieldset class="grp">
        <legend>Участники (порядок как в списке)</legend>
        <ol class="members">
          <li v-for="(id, i) in form.member_ids" :key="id">
            <span>{{ label(id) }}</span>
            <button :title="`${label(id)}: поднять участника выше — его вызовут раньше`" type="button" class="mini" :disabled="i === 0" :aria-label="`Выше: ${label(id)}`" @click="move(i, -1)">↑</button>
            <button :title="`${label(id)}: опустить участника ниже — его вызовут позже`" type="button" class="mini" :disabled="i === form.member_ids.length - 1" :aria-label="`Ниже: ${label(id)}`" @click="move(i, 1)">↓</button>
            <button :title="`${label(id)}: убрать участника из группы`" type="button" class="mini danger" :aria-label="`Убрать: ${label(id)}`" @click="form.member_ids.splice(i, 1)">Убрать</button>
          </li>
        </ol>
        <select title="Выберите добавочного, которого нужно добавить в группу" v-model.number="toAdd" aria-label="Добавить участника" @change="addMember">
          <option :value="0">Добавить участника…</option>
          <option v-for="e in free" :key="e.id" :value="e.id">{{ e.number }} · {{ e.name }}</option>
        </select>
      </fieldset>
      <label class="field">Если никто не ответил
        <select title="Куда перевести звонок, если никто из группы не ответил" v-model="fallbackKey">
          <option value="none:0">Отбой</option>
          <option v-for="e in extensions" :key="'e' + e.id" :value="`extension:${e.id}`">Добавочный {{ e.number }} · {{ e.name }}</option>
          <option v-for="g in rows.filter((x) => x.id !== editId)" :key="'g' + g.id" :value="`ring_group:${g.id}`">Группа {{ g.number }} · {{ g.name }}</option>
        </select>
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить группу" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api, type ExtensionRow, type RingGroupRow } from "../api";

const STRATEGY = { ringall: "Все сразу", linear: "По очереди", memory: "С запоминанием" };
const rows = ref<RingGroupRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const toAdd = ref(0);
const fallbackKey = ref("none:0");
const form = reactive({
  number: "", name: "", strategy: "ringall", timeout_seconds: 20, member_ids: [] as number[],
});

const free = computed(() => extensions.value.filter((e) => !form.member_ids.includes(e.id)));
const label = (id: number) => {
  const e = extensions.value.find((x) => x.id === id);
  return e ? `${e.number} · ${e.name}` : String(id);
};

async function load() {
  try {
    [rows.value, extensions.value] = await Promise.all([
      api<RingGroupRow[]>("GET", "/api/ring-groups"),
      api<ExtensionRow[]>("GET", "/api/extensions"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(g: RingGroupRow | null) {
  editId.value = g?.id ?? null;
  Object.assign(form, {
    number: g?.number ?? "", name: g?.name ?? "", strategy: g?.strategy ?? "ringall",
    timeout_seconds: g?.timeout_seconds ?? 20, member_ids: g?.members.map((m) => m.id) ?? [],
  });
  fallbackKey.value = g && g.fallback_type !== "none" ? `${g.fallback_type}:${g.fallback_id}` : "none:0";
  dlg.value?.showModal();
}
function addMember() {
  if (toAdd.value) form.member_ids.push(toAdd.value);
  toAdd.value = 0;
}
function move(i: number, d: number) {
  const a = form.member_ids;
  [a[i], a[i + d]] = [a[i + d], a[i]];
}
async function save() {
  dlgError.value = "";
  const [ft, fid] = fallbackKey.value.split(":");
  const body = { ...form, fallback_type: ft, fallback_id: ft === "none" ? null : Number(fid) };
  try {
    if (editId.value) await api("PUT", `/api/ring-groups/${editId.value}`, body);
    else await api("POST", "/api/ring-groups", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(g: RingGroupRow) {
  if (!confirm(`Удалить группу «${g.name}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/ring-groups/${g.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.members { margin: 0 0 8px; padding-left: 20px; display: flex; flex-direction: column; gap: 6px; }
.members li span { margin-right: 8px; }
</style>
