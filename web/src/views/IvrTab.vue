<template>
  <div class="bar"><button title="Открыть форму нового голосового меню (IVR)" class="primary" @click="openDlg(null)">Добавить меню</button></div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>Номер</th><th>Название</th><th>Приветствие</th><th>Клавиши</th><th>Если нет выбора</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="m in rows" :key="m.id">
          <td class="mono">{{ m.number }}</td>
          <td class="strong">{{ m.name }}</td>
          <td>{{ m.sound ?? "без приветствия" }}</td>
          <td>{{ m.options.map((o) => `${o.digit} → ${o.destination}`).join("; ") || "—" }}</td>
          <td>{{ m.fail }}</td>
          <td class="actions">
            <button title="Изменить приветствие и клавиши меню" class="mini" @click="openDlg(m)">Изменить</button>
            <button title="Удалить меню; звонки на его номер перестанут обрабатываться" class="mini danger" @click="remove(m)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="6" class="muted">Меню нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Голосовое меню" : "Новое голосовое меню" }}</h2>
      <label class="field">Номер
        <input title="Внутренний номер меню, цифры; по нему звонок попадает в IVR" v-model="form.number" required class="mono" inputmode="numeric" />
      </label>
      <label class="field">Название
        <input title="Название меню для списков, до 128 знаков" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Приветствие
        <select title="Голосовой файл, который звонящий слышит при входе в меню" v-model.number="form.sound_id">
          <option :value="0">Без приветствия</option>
          <option v-for="s in sounds" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select>
      </label>
      <label class="field">Сколько ждать нажатия, с
        <input title="Сколько секунд ждать нажатия клавиши, от 2 до 60" v-model.number="form.wait_seconds" type="number" min="2" max="60" />
      </label>
      <label class="field">Сколько раз повторять при ошибке
        <input title="Сколько раз повторить меню после неверного ввода, 0–10" v-model.number="form.retries" type="number" min="0" max="10" />
      </label>
      <label class="check"><input title="Звонящий может набрать номер добавочного прямо в меню" v-model="form.allow_extension_dial" type="checkbox" /> Разрешить набор добавочного номера</label>
      <fieldset class="grp">
        <legend>Клавиши</legend>
        <ul class="opts">
          <li v-for="(o, i) in form.options" :key="i">
            <input title="Одна цифра или символ, которые нажимает звонящий" v-model="o.digit" maxlength="1" class="digit mono" :aria-label="`Клавиша ${i + 1}`" />
            <select title="Куда перевести звонящего при нажатии этой клавиши" v-model="o.key" :aria-label="`Назначение клавиши ${o.digit}`">
              <option v-for="d in destOptions" :key="d.key" :value="d.key">{{ d.label }}</option>
            </select>
            <button title="Убрать клавишу из меню" type="button" class="mini danger" :aria-label="`Убрать клавишу ${o.digit}`" @click="form.options.splice(i, 1)">Убрать</button>
          </li>
        </ul>
        <button title="Добавить новую строку клавиши в меню" type="button" class="mini" @click="form.options.push({ digit: '', key: 'none:0' })">Добавить клавишу</button>
      </fieldset>
      <label class="field">Если нет выбора
        <select title="Куда перевести звонок, если клавишу не нажали или она неверна" v-model="form.fail">
          <option value="none:0">Отбой</option>
          <option v-for="d in failOptions" :key="d.key" :value="d.key">{{ d.label }}</option>
        </select>
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить меню" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api, type ExtensionRow, type IvrRow, type QueueRow, type RingGroupRow, type RoomRow, type SoundRow } from "../api";

const rows = ref<IvrRow[]>([]);
const sounds = ref<SoundRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const groups = ref<RingGroupRow[]>([]);
const queues = ref<QueueRow[]>([]);
const rooms = ref<RoomRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const blank = () => ({
  number: "", name: "", sound_id: 0, wait_seconds: 5, retries: 2, allow_extension_dial: false,
  fail: "none:0", options: [] as { digit: string; key: string }[],
});
const form = reactive(blank());

const failOptions = computed(() => [
  ...extensions.value.map((e) => ({ key: `extension:${e.id}`, label: `Добавочный ${e.number} · ${e.name}` })),
  ...groups.value.map((g) => ({ key: `ring_group:${g.id}`, label: `Группа ${g.number} · ${g.name}` })),
  ...queues.value.map((q) => ({ key: `queue:${q.id}`, label: `Очередь ${q.number} · ${q.name}` })),
]);
const destOptions = computed(() => [
  { key: "none:0", label: "Отбой" },
  ...failOptions.value,
  ...rows.value.filter((m) => m.id !== editId.value).map((m) => ({ key: `ivr:${m.id}`, label: `Меню ${m.number} · ${m.name}` })),
  ...rooms.value.map((r) => ({ key: `conference:${r.id}`, label: `Конференция ${r.number} · ${r.name}` })),
]);

async function load() {
  try {
    [rows.value, sounds.value, extensions.value, groups.value, queues.value, rooms.value] = await Promise.all([
      api<IvrRow[]>("GET", "/api/ivr"),
      api<SoundRow[]>("GET", "/api/sounds"),
      api<ExtensionRow[]>("GET", "/api/extensions"),
      api<RingGroupRow[]>("GET", "/api/ring-groups"),
      api<QueueRow[]>("GET", "/api/queues"),
      api<RoomRow[]>("GET", "/api/conference-rooms"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

const keyOf = (t: string, id: number | null) => (t === "none" || !id ? "none:0" : `${t}:${id}`);
function openDlg(m: IvrRow | null) {
  editId.value = m?.id ?? null;
  Object.assign(form, blank(), m ? {
    number: m.number, name: m.name, sound_id: m.sound_id ?? 0, wait_seconds: m.wait_seconds,
    retries: m.retries, allow_extension_dial: m.allow_extension_dial, fail: keyOf(m.fail_type, m.fail_id),
    options: m.options.map((o) => ({ digit: o.digit, key: keyOf(o.dest_type, o.dest_id) })),
  } : {});
  dlg.value?.showModal();
}
const split = (k: string) => {
  const [t, id] = k.split(":");
  return { type: t, id: t === "none" ? null : Number(id) };
};
async function save() {
  dlgError.value = "";
  const f = split(form.fail);
  const body = {
    number: form.number, name: form.name, sound_id: form.sound_id || null, wait_seconds: form.wait_seconds,
    retries: form.retries, allow_extension_dial: form.allow_extension_dial,
    fail_type: f.type, fail_id: f.id,
    options: form.options.map((o) => ({ digit: o.digit, dest_type: split(o.key).type, dest_id: split(o.key).id })),
  };
  try {
    if (editId.value) await api("PUT", `/api/ivr/${editId.value}`, body);
    else await api("POST", "/api/ivr", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(m: IvrRow) {
  if (!confirm(`Удалить меню «${m.name}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/ivr/${m.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.opts { margin: 0 0 8px; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 6px; }
.opts li { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.digit { width: 44px; text-align: center; }
.check { display: flex; gap: 8px; align-items: center; }
</style>
