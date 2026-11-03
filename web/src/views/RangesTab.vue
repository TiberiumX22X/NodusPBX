<template>
  <div class="bar"><button title="Задаёт диапазон номеров, внутри которого можно создавать добавочные" class="primary" @click="openDlg(null)">Добавить диапазон</button></div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead>
        <tr><th>Диапазон</th><th>Занято</th><th>Свободно</th><th>Следующий свободный</th><th>Действия</th></tr>
      </thead>
      <tbody>
        <tr v-for="r in ranges" :key="r.id">
          <td class="mono nowrap">{{ r.range_start }} – {{ r.range_end }}</td>
          <td class="nowrap">
            {{ r.used }} из {{ r.size }}
            <span v-if="r.used / r.size >= 0.9" class="pill warn">заканчивается</span>
          </td>
          <td>{{ r.free }}</td>
          <td class="mono">{{ r.next_free ?? "—" }}</td>
          <td class="actions">
            <button title="Меняет границы и описание диапазона" class="mini" @click="openDlg(r)">Изменить</button>
            <button title="Удаляет диапазон безвозвратно; создавать добавочные в нём будет нельзя" class="mini danger" @click="remove(r)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!ranges.length">
          <td colspan="5" class="muted">Диапазонов нет. Добавочные можно создавать только внутри диапазонов.</td>
        </tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Диапазон" : "Новый диапазон" }}</h2>
      <label class="field">Начало
        <input title="Первый номер диапазона, только цифры, например 1000" v-model="form.range_start" class="mono" required inputmode="numeric" pattern="[0-9]{1,32}" />
      </label>
      <label class="field">Конец
        <input title="Последний номер диапазона, только цифры, например 1099" v-model="form.range_end" class="mono" required inputmode="numeric" pattern="[0-9]{1,32}" />
      </label>
      <label class="field">Комментарий
        <input title="Любая пометка для администраторов" v-model="form.comment" />
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохраняет диапазон с указанными границами" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api, type RangeRow } from "../api";

const ranges = ref<RangeRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const form = reactive({ range_start: "", range_end: "", comment: "" });

async function load() {
  error.value = "";
  try {
    ranges.value = await api<RangeRow[]>("GET", "/api/ranges");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(r: RangeRow | null) {
  editId.value = r?.id ?? null;
  Object.assign(form, {
    range_start: r?.range_start ?? "", range_end: r?.range_end ?? "",
    comment: r?.comment ?? "",
  });
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body = { ...form, purpose: null, comment: form.comment || null };
  try {
    if (editId.value) await api("PUT", `/api/ranges/${editId.value}`, body);
    else await api("POST", "/api/ranges", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(r: RangeRow) {
  if (!confirm(`Удалить диапазон ${r.range_start}–${r.range_end}?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/ranges/${r.id}`);
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
</script>

<style scoped>
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.pill.warn { background: var(--amber-soft, var(--soft)); color: var(--amber, var(--primary)); margin-left: 6px; }
</style>
