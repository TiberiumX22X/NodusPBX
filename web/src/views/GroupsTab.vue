<template>
  <div class="bar"><button title="Создаёт группу номеров, например отдел" class="primary" @click="openDlg(null)">Добавить группу</button></div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>Группа</th><th>Входит в</th><th>Профиль прав</th><th>Номеров</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="g in groups" :key="g.id">
          <td class="strong">{{ g.name }}</td>
          <td>{{ nameOf(g.parent_id) }}</td>
          <td><span v-if="g.profile_id" class="pill">{{ profileName(g.profile_id) }}</span><span v-else class="muted">—</span></td>
          <td>{{ g.members }}</td>
          <td class="actions">
            <button title="Меняет название, родителя и профиль прав группы" class="mini" @click="openDlg(g)">Изменить</button>
            <button title="Удаляет группу безвозвратно" class="mini danger" @click="remove(g)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!groups.length"><td colspan="5" class="muted">Групп нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Группа" : "Новая группа" }}</h2>
      <label class="field">Название
        <input title="Название группы до 128 символов, например «Отдел продаж»" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Входит в группу
        <select title="Группа верхнего уровня, в которую войдёт эта группа" v-model.number="form.parent_id">
          <option :value="0">Верхний уровень</option>
          <option v-for="g in groups.filter((x) => x.id !== editId)" :key="g.id" :value="g.id">{{ g.name }}</option>
        </select>
      </label>
      <label class="field">Профиль прав набора
        <select title="Набор прав, который получают номера этой группы" v-model.number="form.profile_id">
          <option :value="0">Не назначен</option>
          <option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохраняет группу с указанными параметрами" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api, type GroupRow, type ProfileRow } from "../api";

const groups = ref<GroupRow[]>([]);
const profiles = ref<ProfileRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const form = reactive({ name: "", parent_id: 0, profile_id: 0 });

async function load() {
  error.value = "";
  try {
    [groups.value, profiles.value] = await Promise.all([
      api<GroupRow[]>("GET", "/api/groups"),
      api<ProfileRow[]>("GET", "/api/profiles"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

const nameOf = (id: number | null) => (id ? groups.value.find((g) => g.id === id)?.name ?? "—" : "—");
const profileName = (id: number) => profiles.value.find((p) => p.id === id)?.name ?? "—";

function openDlg(g: GroupRow | null) {
  editId.value = g?.id ?? null;
  Object.assign(form, { name: g?.name ?? "", parent_id: g?.parent_id ?? 0, profile_id: g?.profile_id ?? 0 });
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body = { name: form.name, parent_id: form.parent_id || null, profile_id: form.profile_id || null };
  try {
    if (editId.value) await api("PUT", `/api/groups/${editId.value}`, body);
    else await api("POST", "/api/groups", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(g: GroupRow) {
  if (!confirm(`Удалить группу «${g.name}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/groups/${g.id}`);
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
