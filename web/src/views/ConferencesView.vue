<template>
  <header v-if="section === 'rooms'" class="head">
    <div>
      <h2>Комнаты</h2>
      <div class="muted sub">Комнаты: вход по номеру с любого добавочного, при необходимости — по PIN</div>
    </div>
    <div class="bar"><button v-if="canRooms" title="Открыть форму новой комнаты: номер, PIN, лимит и модераторы" class="primary" @click="openDlg(null)">Создать комнату</button></div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section v-if="section === 'rooms'" class="card scroll">
    <table>
      <thead><tr><th>Номер</th><th>Название</th><th>PIN</th><th>Модераторы</th><th>Лимит</th><th>Запись</th><th>Состояние</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id">
          <td class="mono">{{ r.number }}</td>
          <td class="strong">{{ r.name }}</td>
          <td class="mono">{{ r.pin ? "Установлен" : "Без PIN" }}</td>
          <td>{{ r.moderators.map((m) => m.number).join(", ") || "—" }}</td>
          <td>{{ r.max_participants }}</td>
          <td>{{ r.record ? "Запись включена" : "—" }}</td>
          <td>{{ r.enabled ? "Включена" : "Выключена" }}</td>
          <td class="actions">
            <button title="Показать, кто сейчас в комнате, и управлять участниками" class="mini" @click="emit('operate', r.id)">Управлять</button>
            <button v-if="canRooms" title="Изменить параметры комнаты: номер, PIN, лимит, модераторов" class="mini" @click="openDlg(r)">Изменить</button>
            <button v-if="canRooms" title="Удалить комнату; набрать её номер станет нельзя" class="mini danger" @click="remove(r)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="8" class="muted">Комнат пока нет. {{ canRooms ? "Нажмите «Создать комнату»; номер комнаты должен входить в один из диапазонов номерного плана (его добавляет администратор в «Нумерации»)." : "Комнату создаёт администратор или оператор конференций." }}</td></tr>
      </tbody>
    </table>
  </section>

  <header v-if="section === 'groups'" class="head">
    <div>
      <h2>Группы участников</h2>
      <div class="muted sub">Сохранённые составы для приглашения на вкладке «Управление»</div>
    </div>
    <div class="bar"><button title="Открыть форму новой группы для быстрого вызова в комнату" @click="openGroup(null)">Создать группу</button></div>
  </header>
  <section v-if="section === 'groups'" class="card scroll">
    <table>
      <thead><tr><th>Название</th><th>Участники</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="g in groups" :key="g.id">
          <td class="strong">{{ g.name }}</td>
          <td>{{ g.members.map((m) => `${m.number} · ${m.name}${m.start_muted ? " (слушает)" : ""}`).join(", ") || "—" }}</td>
          <td class="actions">
            <button title="Изменить название и состав группы" class="mini" @click="openGroup(g)">Изменить</button>
            <button title="Удалить группу; сами добавочные останутся" class="mini danger" @click="removeGroup(g)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!groups.length"><td colspan="3" class="muted">Групп нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Комната" : "Новая комната" }}</h2>
      <label class="field">Номер
        <input title="Внутренний номер комнаты, цифры; по нему входят в конференцию" v-model="form.number" required class="mono" inputmode="numeric" />
      </label>
      <label class="field">Название
        <input title="Название комнаты для списков, до 128 знаков" v-model="form.name" required maxlength="128" />
      </label>
      <details><summary>Доступ, ведущие и дополнительные параметры</summary>
      <label class="field">PIN (4–16 цифр, пусто — без PIN)
        <input title="Цифровой PIN для входа, 4–16 цифр; пусто — вход без PIN" v-model="form.pin" class="mono" inputmode="numeric" autocomplete="off" />
      </label>
      <label class="field">Код модератора (4–16 цифр, пусто — нет)
        <input title="Цифровой код модератора, 4–16 цифр; пусто — кода нет" v-model="form.moderator_pin" class="mono" inputmode="numeric" autocomplete="off" />
      </label>
      <label class="field">Лимит участников
        <input title="Максимум одновременных участников, от 2 до 500" v-model.number="form.max_participants" type="number" min="2" max="500" />
      </label>
      <fieldset class="grp">
        <legend>Модераторы (входят без PIN и управляют комнатой)</legend>

        <ConferenceMemberPicker v-model="form.moderator_ids" :members="extensions" />
      </fieldset>
      <label class="chk"><input title="Вся конференция пишется в один файл с начала до конца" v-model="form.record" type="checkbox" /> Записывать конференцию целиком</label>
      <label class="chk"><input title="Выключенная комната не принимает звонки" v-model="form.enabled" type="checkbox" /> Включена</label>
      </details>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить комнату" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>

  <dialog ref="grpDlg" class="dlg wide" @close="grpError = ''">
    <form class="form" @submit.prevent="saveGroup">
      <h2>{{ grpId ? "Группа участников" : "Новая группа" }}</h2>
      <label class="field">Название группы
        <input title="Название группы для списков, до 128 знаков" v-model="grp.name" required maxlength="128" />
      </label>
      <fieldset class="grp">
        <legend>Участники</legend>
        <ConferenceMemberPicker v-model="grp.member_ids" :members="extensions" />
        <ConferenceStartModes v-model="grp.muted_member_ids" :ids="grp.member_ids" :members="extensions" />
      </fieldset>
      <div v-if="grpError" role="alert" class="alert">{{ grpError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="grpDlg?.close()">Отмена</button>
        <button title="Сохранить группу" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref, watch } from "vue";
import { can } from "../session";
import ConferenceStartModes from "../components/ConferenceStartModes.vue";
import ConferenceMemberPicker from "../components/ConferenceMemberPicker.vue";

import { api, type ConfGroupRow, type ExtensionRow, type RoomRow } from "../api";

defineProps<{ section: 'rooms' | 'groups' }>();
const emit = defineEmits<{ operate: [id: number] }>();
const canRooms = can("routes.edit") || can("conferences.operate");

const rows = ref<RoomRow[]>([]);
const groups = ref<ConfGroupRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const form = reactive({
  number: "", name: "", pin: "", moderator_pin: "", max_participants: 20, enabled: true,
  record: false, moderator_ids: [] as number[],
});

async function load() {
  try {
    [rows.value, groups.value, extensions.value] = await Promise.all([
      api<RoomRow[]>("GET", "/api/conference-rooms"),
      api<ConfGroupRow[]>("GET", "/api/conference-groups"),
      api<ExtensionRow[]>("GET", "/api/conference-directory"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(r: RoomRow | null) {
  editId.value = r?.id ?? null;
  Object.assign(form, {
    number: r?.number ?? "", name: r?.name ?? "", pin: r?.pin ?? "",
    moderator_pin: r?.moderator_pin ?? "", max_participants: r?.max_participants ?? 20,
    enabled: r?.enabled ?? true, record: r?.record ?? false,
    moderator_ids: r?.moderators.map((m) => m.id) ?? [],
  });
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body = { ...form, pin: form.pin || null, moderator_pin: form.moderator_pin || null };
  try {
    if (editId.value) await api("PUT", `/api/conference-rooms/${editId.value}`, body);
    else await api("POST", "/api/conference-rooms", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(r: RoomRow) {
  if (!confirm(`Удалить комнату «${r.name}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/conference-rooms/${r.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}

// ---- группы участников ----
const grpDlg = ref<HTMLDialogElement | null>(null);
const grpId = ref<number | null>(null);
const grpError = ref("");
const grp = reactive({ name: "", member_ids: [] as number[], muted_member_ids: [] as number[] });
watch(() => grp.member_ids, ids => {grp.muted_member_ids=grp.muted_member_ids.filter(id=>ids.includes(id));}, {deep:true});
function openGroup(g: ConfGroupRow | null) {
  grpId.value = g?.id ?? null;
  Object.assign(grp, { name: g?.name ?? "", member_ids: g?.members.map((m) => m.id) ?? [], muted_member_ids: g?.members.filter(m=>m.start_muted).map(m=>m.id) ?? [] });
  grpDlg.value?.showModal();
}
async function saveGroup() {
  grpError.value = "";
  try {
    if (grpId.value) await api("PUT", `/api/conference-groups/${grpId.value}`, grp);
    else await api("POST", "/api/conference-groups", grp);
    grpDlg.value?.close();
    await load();
  } catch (e) {
    grpError.value = (e as Error).message;
  }
}
async function removeGroup(g: ConfGroupRow) {
  if (!confirm(`Удалить группу «${g.name}»?`)) return;
  try {
    await api("DELETE", `/api/conference-groups/${g.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.chk { display: flex; gap: 8px; align-items: center; }
.chk input { min-height: 0; width: 18px; height: 18px; }
.sec { margin-top: 24px; }
.found { list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.members { margin: 0 0 8px; padding-left: 20px; display: flex; flex-direction: column; gap: 6px; }
.members li span { margin-right: 8px; }
.inv { align-items: center; }
.wide { min-width: min(720px, 94vw); }
</style>
