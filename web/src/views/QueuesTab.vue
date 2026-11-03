<template>
  <div class="bar"><button title="Открыть форму новой очереди ожидания звонков" class="primary" @click="openDlg(null)">Добавить очередь</button></div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>Номер</th><th>Название</th><th>Порядок</th><th>Операторы</th><th>Ожидание</th><th>Если никто не ответил</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="q in rows" :key="q.id">
          <td class="mono">{{ q.number }}</td>
          <td class="strong">{{ q.name }}</td>
          <td>{{ STRATEGY[q.strategy] ?? q.strategy }}</td>
          <td>{{ q.members.map((m) => m.number).join(", ") || "—" }}</td>
          <td>до {{ q.max_wait }} с</td>
          <td>{{ q.fallback }}</td>
          <td class="actions">
            <button title="Изменить параметры и операторов очереди" class="mini" @click="openDlg(q)">Изменить</button>
            <button title="Удалить очередь; звонки на её номер перестанут приниматься" class="mini danger" @click="remove(q)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="7" class="muted">Очередей нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Очередь" : "Новая очередь" }}</h2>
      <label class="field">Номер
        <input title="Внутренний номер очереди, цифры; на него звонят клиенты" v-model="form.number" required class="mono" inputmode="numeric" />
      </label>
      <label class="field">Название
        <input title="Название очереди для списков, до 128 знаков" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Порядок вызова операторов
        <select title="Как выбирается оператор, когда звонок ждёт в очереди" v-model="form.strategy">
          <option v-for="(t, k) in STRATEGY" :key="k" :value="k">{{ t }}</option>
        </select>
      </label>
      <label class="field">Звонок оператору, с
        <input title="Сколько секунд звонит одному оператору, от 5 до 120" v-model.number="form.agent_timeout" type="number" min="5" max="120" />
      </label>
      <label class="field">Пауза после разговора, с
        <input title="Пауза оператора после разговора перед новым звонком, 0–600 с" v-model.number="form.wrapup_seconds" type="number" min="0" max="600" />
      </label>
      <label class="field">Сколько ждёт звонящий, с
        <input title="Максимум секунд ожидания звонящего, от 10 до 7200" v-model.number="form.max_wait" type="number" min="10" max="7200" />
      </label>
      <label class="field">Длина очереди (0 — без ограничения)
        <input title="Сколько звонков ждут одновременно, 0 — без ограничения" v-model.number="form.max_length" type="number" min="0" max="500" />
      </label>
      <label class="check"><input title="Звонящему озвучивается его место в очереди" v-model="form.announce_position" type="checkbox" /> Объявлять место в очереди</label>
      <label v-if="form.announce_position" class="field">Как часто объявлять, с
        <input title="Интервал между объявлениями места, от 15 до 600 секунд" v-model.number="form.announce_seconds" type="number" min="15" max="600" />
      </label>
      <label class="check"><input title="Если выключить, при отсутствии операторов звонок отклоняется" v-model="form.join_empty" type="checkbox" /> Принимать звонки, даже если нет доступных операторов</label>
      <fieldset class="grp">
        <legend>Операторы</legend>
        <ul class="members">
          <li v-for="(m, i) in form.members" :key="m.extension_id">
            <span>{{ label(m.extension_id) }}</span>
            <label class="inl">приоритет
              <input title="Чем больше число, тем позже оператор получает звонок; от 0 до 20" v-model.number="m.penalty" type="number" min="0" max="20" class="num" :aria-label="`Приоритет: ${label(m.extension_id)}`" />
            </label>
            <button :title="`${label(m.extension_id)}: убрать оператора из очереди`" type="button" class="mini danger" :aria-label="`Убрать: ${label(m.extension_id)}`" @click="form.members.splice(i, 1)">Убрать</button>
          </li>
        </ul>
        <select title="Выберите добавочного, которого нужно сделать оператором" v-model.number="toAdd" aria-label="Добавить оператора" @change="addMember">
          <option :value="0">Добавить оператора…</option>
          <option v-for="e in free" :key="e.id" :value="e.id">{{ e.number }} · {{ e.name }}</option>
        </select>
        <div class="muted hint">Приоритет 0 вызывается первым, больший — позже.</div>
      </fieldset>
      <label class="field">Если никто не ответил
        <select title="Куда перевести звонок, если оператор не ответил за время ожидания" v-model="fallbackKey">
          <option value="none:0">Отбой</option>
          <option v-for="e in extensions" :key="'e' + e.id" :value="`extension:${e.id}`">Добавочный {{ e.number }} · {{ e.name }}</option>
          <option v-for="g in groups" :key="'g' + g.id" :value="`ring_group:${g.id}`">Группа {{ g.number }} · {{ g.name }}</option>
        </select>
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить очередь" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api, type ExtensionRow, type QueueRow, type RingGroupRow } from "../api";

const STRATEGY: Record<string, string> = {
  ringall: "Все операторы сразу", leastrecent: "Давно не отвечавший", fewestcalls: "Меньше всего звонков",
  rrmemory: "По кругу", linear: "По списку", random: "Случайно",
};
const rows = ref<QueueRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const groups = ref<RingGroupRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const toAdd = ref(0);
const fallbackKey = ref("none:0");
const blank = () => ({
  number: "", name: "", strategy: "ringall", agent_timeout: 20, wrapup_seconds: 5, max_wait: 300,
  max_length: 0, announce_position: true, announce_seconds: 60, join_empty: false,
  members: [] as { extension_id: number; penalty: number }[],
});
const form = reactive(blank());

const free = computed(() => extensions.value.filter((e) => !form.members.some((m) => m.extension_id === e.id)));
const label = (id: number) => {
  const e = extensions.value.find((x) => x.id === id);
  return e ? `${e.number} · ${e.name}` : String(id);
};

async function load() {
  try {
    [rows.value, extensions.value, groups.value] = await Promise.all([
      api<QueueRow[]>("GET", "/api/queues"),
      api<ExtensionRow[]>("GET", "/api/extensions"),
      api<RingGroupRow[]>("GET", "/api/ring-groups"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(q: QueueRow | null) {
  editId.value = q?.id ?? null;
  Object.assign(form, blank(), q ? {
    number: q.number, name: q.name, strategy: q.strategy, agent_timeout: q.agent_timeout,
    wrapup_seconds: q.wrapup_seconds, max_wait: q.max_wait, max_length: q.max_length,
    announce_position: q.announce_position, announce_seconds: q.announce_seconds,
    join_empty: q.join_empty, members: q.members.map((m) => ({ extension_id: m.id, penalty: m.penalty })),
  } : {});
  fallbackKey.value = q && q.fallback_type !== "none" ? `${q.fallback_type}:${q.fallback_id}` : "none:0";
  dlg.value?.showModal();
}
function addMember() {
  if (toAdd.value) form.members.push({ extension_id: toAdd.value, penalty: 0 });
  toAdd.value = 0;
}
async function save() {
  dlgError.value = "";
  const [ft, fid] = fallbackKey.value.split(":");
  const body = { ...form, fallback_type: ft, fallback_id: ft === "none" ? null : Number(fid) };
  try {
    if (editId.value) await api("PUT", `/api/queues/${editId.value}`, body);
    else await api("POST", "/api/queues", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(q: QueueRow) {
  if (!confirm(`Удалить очередь «${q.name}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/queues/${q.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.members { margin: 0 0 8px; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 6px; }
.members li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.num { width: 64px; }
.inl { display: inline-flex; gap: 6px; align-items: center; }
.hint { margin-top: 6px; }
.check { display: flex; gap: 8px; align-items: center; }
</style>
