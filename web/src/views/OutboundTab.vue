<template>
  <div class="bar spread">
    <span class="muted small">Выбирается самый длинный подходящий префикс набранного номера.</span>
    <button title="Создать правило выбора транка по началу набранного номера" class="primary" :disabled="!trunks.length" @click="openDlg(null)">Добавить маршрут</button>
  </div>
  <div v-if="!trunks.length" class="muted">Сначала добавьте транк.</div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead>
        <tr><th>Префикс</th><th>Направление</th><th>Убрать / добавить</th><th>Транк</th><th>Резервный</th><th>Действия</th></tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id">
          <td class="mono">{{ r.prefix }}<span v-if="!r.enabled" class="muted"> · выкл.</span></td>
          <td>{{ r.direction ?? "—" }}</td>
          <td class="mono">−{{ r.strip_digits }} / +{{ r.add_prefix || "—" }}</td>
          <td>{{ r.trunk }}</td>
          <td>{{ r.backup_trunk ?? "—" }}</td>
          <td class="actions">
            <button :title="`Изменить маршрут с префиксом ${r.prefix}`" class="mini" @click="openDlg(r)">Изменить</button>
            <button :title="`Удалить маршрут ${r.prefix}: такие вызовы перестанут уходить через него`" class="mini danger" @click="remove(r)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="6" class="muted">Маршрутов нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Исходящий маршрут" : "Новый исходящий маршрут" }}</h2>
      <label class="field">Префикс набранного номера
        <input title="С каких цифр начинается набранный номер, например 8 или 810" v-model="form.prefix" required class="mono" inputmode="numeric" />
      </label>
      <label class="field">Убрать цифр в начале
        <input title="Сколько первых цифр отрезать перед отправкой провайдеру, от 0 до 32" v-model.number="form.strip_digits" type="number" min="0" max="32" />
      </label>
      <label class="field">Добавить в начало
        <input title="Цифры, которые добавляются в начало номера после отрезания, например +7" v-model="form.add_prefix" class="mono" inputmode="numeric" />
      </label>
      <label class="field">Транк
        <select title="Транк, через который уйдёт вызов" v-model.number="form.trunk_id" required>
          <option :value="0" disabled>Выберите</option>
          <option v-for="t in trunks" :key="t.id" :value="t.id">{{ t.name }}</option>
        </select>
      </label>
      <label class="field">Резервный транк
        <select title="Транк на случай, когда основной не отвечает или заняты все каналы" v-model.number="form.backup_trunk_id">
          <option :value="0">Нет</option>
          <option v-for="t in trunks.filter((x) => x.id !== form.trunk_id)" :key="t.id" :value="t.id">{{ t.name }}</option>
        </select>
      </label>
      <label class="field">Комментарий
        <input title="Заметка для администратора, на вызовы не влияет" v-model="form.comment" />
      </label>
      <label class="chk"><input title="Выключенный маршрут сохраняется, но не используется" v-model="form.enabled" type="checkbox" /> Включён</label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить исходящий маршрут" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api, type OutboundRow, type TrunkRow } from "../api";

const rows = ref<OutboundRow[]>([]);
const trunks = ref<TrunkRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const form = reactive({
  prefix: "", strip_digits: 0, add_prefix: "", trunk_id: 0, backup_trunk_id: 0, comment: "", enabled: true,
});

async function load() {
  try {
    [rows.value, trunks.value] = await Promise.all([
      api<OutboundRow[]>("GET", "/api/outbound-routes"),
      api<TrunkRow[]>("GET", "/api/trunks"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(r: OutboundRow | null) {
  editId.value = r?.id ?? null;
  Object.assign(form, {
    prefix: r?.prefix ?? "", strip_digits: r?.strip_digits ?? 0, add_prefix: r?.add_prefix ?? "",
    trunk_id: r?.trunk_id ?? 0, backup_trunk_id: r?.backup_trunk_id ?? 0, comment: r?.comment ?? "",
    enabled: r?.enabled ?? true,
  });
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body = { ...form, backup_trunk_id: form.backup_trunk_id || null, comment: form.comment || null };
  try {
    if (editId.value) await api("PUT", `/api/outbound-routes/${editId.value}`, body);
    else await api("POST", "/api/outbound-routes", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(r: OutboundRow) {
  if (!confirm(`Удалить маршрут «${r.prefix}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/outbound-routes/${r.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
</script>

<style scoped>
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.chk { display: flex; gap: 8px; align-items: center; }
.chk input { min-height: 0; width: 18px; height: 18px; }
</style>
