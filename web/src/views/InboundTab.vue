<template>
  <div class="bar spread">
    <span class="muted small">Правила проверяются сверху вниз, срабатывает первое подходящее. X — любая цифра.</span>
    <button title="Открыть форму нового правила для входящих звонков" class="primary" @click="openDlg(null)">Добавить правило</button>
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>№</th><th>Номер или маска</th><th>Транк</th><th>Куда</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="(r, i) in rows" :key="r.id">
          <td>{{ i + 1 }}</td>
          <td class="mono">{{ r.pattern }}<span v-if="!r.enabled" class="muted"> · выкл.</span></td>
          <td>{{ r.trunk ?? "любой" }}</td>
          <td>{{ r.destination }}</td>
          <td class="actions">
            <button :title="`${r.pattern}: поднять правило выше — оно проверяется раньше`" class="mini" :disabled="i === 0" :aria-label="`Выше: ${r.pattern}`" @click="move(i, -1)">↑</button>
            <button :title="`${r.pattern}: опустить правило ниже — оно проверяется позже`" class="mini" :disabled="i === rows.length - 1" :aria-label="`Ниже: ${r.pattern}`" @click="move(i, 1)">↓</button>
            <button title="Изменить номер, транк и назначение правила" class="mini" @click="openDlg(r)">Изменить</button>
            <button title="Удалить правило; звонки пойдут по следующим правилам" class="mini danger" @click="remove(r)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="5" class="muted">Правил нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Входящее правило" : "Новое входящее правило" }}</h2>
      <label class="field">Номер или маска
        <input title="Номер или маска входящего звонка, X — любая цифра" v-model="form.pattern" required class="mono" placeholder="83476XXXXX" />
      </label>
      <label class="field">Транк
        <select title="Транк, с которого пришёл звонок; «Любой» — без ограничения" v-model.number="form.trunk_id">
          <option :value="0">Любой</option>
          <option v-for="t in trunks" :key="t.id" :value="t.id">{{ t.name }}</option>
        </select>
      </label>
      <label class="field">Назначение
        <select title="Тип назначения, куда будет направлен звонок" v-model="form.dest_type" @change="form.dest_id = 0">
          <option value="extension">Добавочный</option><option value="group">Группа</option>
          <option value="ring_group">Группа вызова</option><option value="schedule">Расписание</option>
          <option value="conference">Конференция</option>
          <option value="queue">Очередь</option><option value="ivr">Меню IVR</option>
        </select>
      </label>
      <label v-if="form.dest_type === 'extension'" class="field">Добавочный
        <select title="Добавочный, на который придёт звонок" v-model.number="form.extension_id" required>
          <option :value="0" disabled>Выберите</option>
          <option v-for="e in extensions" :key="e.id" :value="e.id">{{ e.number }} · {{ e.name }}</option>
        </select>
      </label>
      <label v-else-if="form.dest_type === 'group'" class="field">Группа
        <select title="Группа, на которую придёт звонок" v-model.number="form.group_id" required>
          <option :value="0" disabled>Выберите</option>
          <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }}</option>
        </select>
      </label>
      <label v-else class="field">{{ destTitle }}
        <select title="Конкретное назначение выбранного типа" v-model.number="form.dest_id" required>
          <option :value="0" disabled>Выберите</option>
          <option v-for="d in destOptions" :key="d.id" :value="d.id">{{ d.label }}</option>
        </select>
      </label>
      <label class="field">Комментарий
        <input title="Заметка для себя, на маршрутизацию не влияет" v-model="form.comment" />
      </label>
      <label class="chk"><input title="Выключенное правило не участвует в проверке" v-model="form.enabled" type="checkbox" /> Включено</label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить правило" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import {
  api, type ExtensionRow, type GroupRow, type InboundRow, type IvrRow, type QueueRow, type RingGroupRow, type RoomRow,
  type ScheduleRow, type TrunkRow,
} from "../api";

const rows = ref<InboundRow[]>([]);
const trunks = ref<TrunkRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const groups = ref<GroupRow[]>([]);
const ringGroups = ref<RingGroupRow[]>([]);
const schedules = ref<ScheduleRow[]>([]);
const rooms = ref<RoomRow[]>([]);
const queues = ref<QueueRow[]>([]);
const ivrs = ref<IvrRow[]>([]);
const destTitle = computed(() => ({ ring_group: "Группа вызова", schedule: "Расписание", conference: "Комната", queue: "Очередь", ivr: "Меню IVR" }[form.dest_type] ?? ""));
const destOptions = computed(() => {
  if (form.dest_type === "ring_group") return ringGroups.value.map((g) => ({ id: g.id, label: `${g.number} · ${g.name}` }));
  if (form.dest_type === "schedule") return schedules.value.map((g) => ({ id: g.id, label: g.name }));
  if (form.dest_type === "queue") return queues.value.map((g) => ({ id: g.id, label: `${g.number} · ${g.name}` }));
  if (form.dest_type === "ivr") return ivrs.value.map((g) => ({ id: g.id, label: `${g.number} · ${g.name}` }));
  return rooms.value.map((g) => ({ id: g.id, label: `${g.number} · ${g.name}` }));
});
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const form = reactive({
  pattern: "", trunk_id: 0, dest_type: "extension", extension_id: 0, group_id: 0, dest_id: 0, comment: "", enabled: true,
});

async function load() {
  try {
    [rows.value, trunks.value, extensions.value, groups.value, ringGroups.value, schedules.value, rooms.value, queues.value, ivrs.value] = await Promise.all([
      api<InboundRow[]>("GET", "/api/inbound-routes"),
      api<TrunkRow[]>("GET", "/api/trunks"),
      api<ExtensionRow[]>("GET", "/api/extensions"),
      api<GroupRow[]>("GET", "/api/groups"),
      api<RingGroupRow[]>("GET", "/api/ring-groups"),
      api<ScheduleRow[]>("GET", "/api/schedules"),
      api<RoomRow[]>("GET", "/api/conference-rooms"),
      api<QueueRow[]>("GET", "/api/queues"),
      api<IvrRow[]>("GET", "/api/ivr"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(r: InboundRow | null) {
  editId.value = r?.id ?? null;
  Object.assign(form, {
    pattern: r?.pattern ?? "", trunk_id: r?.trunk_id ?? 0, dest_type: r?.dest_type ?? "extension",
    extension_id: r?.extension_id ?? 0, group_id: r?.group_id ?? 0, dest_id: r?.dest_id ?? 0, comment: r?.comment ?? "",
    enabled: r?.enabled ?? true,
  });
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body = {
    ...form, trunk_id: form.trunk_id || null, comment: form.comment || null,
    extension_id: form.dest_type === "extension" ? form.extension_id || null : null,
    group_id: form.dest_type === "group" ? form.group_id || null : null,
    dest_id: ["ring_group", "schedule", "conference", "queue", "ivr"].includes(form.dest_type) ? form.dest_id || null : null,
  };
  try {
    if (editId.value) await api("PUT", `/api/inbound-routes/${editId.value}`, body);
    else await api("POST", "/api/inbound-routes", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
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
function move(i: number, d: number) {
  const ids = rows.value.map((r) => r.id);
  [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
  return run(() => api("PUT", "/api/inbound-routes-order", { ids }));
}
async function remove(r: InboundRow) {
  if (confirm(`Удалить правило «${r.pattern}»?`)) await run(() => api("DELETE", `/api/inbound-routes/${r.id}`));
}
</script>

<style scoped>
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.chk { display: flex; gap: 8px; align-items: center; }
.chk input { min-height: 0; width: 18px; height: 18px; }
</style>
