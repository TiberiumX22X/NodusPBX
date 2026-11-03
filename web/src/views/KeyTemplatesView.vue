<template>
  <header class="head">
    <div>
      <h1>Кнопки отделов</h1>
      <div class="muted sub">Набор кнопок BLF для отдела: назначается устройствам и правится в одном месте.</div>
    </div>
    <button title="Создать набор кнопок BLF для отдела" class="primary" @click="openDlg(null)">Добавить набор</button>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>Набор</th><th>Кнопок</th><th>Устройств</th><th>Описание</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="t in rows" :key="t.id">
          <td class="strong">{{ t.name }}</td>
          <td>{{ t.items.length }}</td>
          <td>{{ t.devices }}</td>
          <td class="muted">{{ t.description || "—" }}</td>
          <td class="actions">
            <button :title="`Изменить кнопки набора ${t.name}; изменения получат все его устройства`" class="mini" @click="openDlg(t)">Изменить</button>
            <button :title="`Удалить набор ${t.name}; устройства потеряют общие кнопки отдела`" class="mini danger" @click="remove(t)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="5" class="muted">Наборов нет. Создайте набор для отдела и назначьте его устройствам.</td></tr>
      </tbody>
    </table>
  </section>
  <div class="muted small">
    Личные кнопки устройства (на вкладке «Устройства») перекрывают кнопку набора с тем же номером позиции.
  </div>

  <dialog ref="dlg" class="dlg wide" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Набор кнопок" : "Новый набор кнопок" }}</h2>
      <label class="field">Название
        <input title="Название набора, например название отдела" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Описание
        <input title="Пояснение, для какого отдела или задачи набор" v-model="form.description" />
      </label>
      <fieldset class="keys">
        <legend>Кнопки</legend>
        <div v-for="(k, i) in form.items" :key="i" class="krow">
          <input title="Номер программируемой клавиши телефона, от 1 до 200" v-model.number="k.position" type="number" min="1" max="200" aria-label="Клавиша" class="kn mono" />
          <input title="Внутренний номер, за которым следит кнопка" v-model="k.number" aria-label="Номер" class="mono" placeholder="Номер" />
          <input title="Короткая подпись кнопки на экране телефона" v-model="k.label" aria-label="Подпись" placeholder="Подпись" />
          <select title="BLF показывает занятость номера, «Линия» — дополнительная линия" v-model="k.mode" aria-label="Тип">
            <option value="blf">BLF</option>
            <option value="line">Линия</option>
          </select>
          <button title="Удалить эту кнопку из набора" type="button" class="mini" aria-label="Убрать кнопку" @click="form.items.splice(i, 1)">×</button>
        </div>
        <button title="Добавить в набор ещё одну кнопку" type="button" class="mini" @click="addKey">Добавить кнопку</button>
      </fieldset>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить набор; телефоны получат его при следующем запросе настройки" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api, type KeyTemplateRow } from "../api";

const rows = ref<KeyTemplateRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const form = reactive({
  name: "", description: "",
  items: [] as { position: number; number: string; label: string; mode: "blf" | "line" }[],
});

async function load() {
  error.value = "";
  try {
    rows.value = await api<KeyTemplateRow[]>("GET", "/api/key-templates");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(t: KeyTemplateRow | null) {
  editId.value = t?.id ?? null;
  form.name = t?.name ?? "";
  form.description = t?.description ?? "";
  form.items = (t?.items ?? []).map((k) => ({ position: k.position, number: k.number, label: k.label ?? "", mode: k.mode }));
  dlg.value?.showModal();
}
function addKey() {
  const used = new Set(form.items.map((k) => k.position));
  let p = 1;
  while (used.has(p)) p++;
  form.items.push({ position: p, number: "", label: "", mode: "blf" });
}
async function save() {
  dlgError.value = "";
  const body = {
    name: form.name, description: form.description || null,
    items: form.items.filter((k) => k.number.trim()).map((k) => ({ ...k, label: k.label || null })),
  };
  try {
    if (editId.value) await api("PUT", `/api/key-templates/${editId.value}`, body);
    else await api("POST", "/api/key-templates", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(t: KeyTemplateRow) {
  const note = t.devices ? ` Он назначен ${t.devices} устройствам: у них останутся только личные кнопки.` : "";
  if (!confirm(`Удалить набор «${t.name}»?${note}`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/key-templates/${t.id}`);
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.wide { width: min(720px, 94vw); max-height: 92vh; overflow-y: auto; }
.keys { border: 1px solid var(--border); border-radius: 8px; display: flex; flex-direction: column; gap: 8px; }
.krow { display: grid; grid-template-columns: 64px 1fr 1fr 96px auto; gap: 6px; }
.kn { text-align: center; padding: 0 4px; }
</style>
