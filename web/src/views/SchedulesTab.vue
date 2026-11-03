<template>
  <div class="bar"><button title="Открыть форму нового расписания рабочих часов" class="primary" @click="openDlg(null)">Добавить расписание</button></div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section v-for="s in rows" :key="s.id" class="card pad sch">
    <div class="line">
      <h2>{{ s.name }}</h2>
      <span class="muted small">{{ s.timezone ? zoneLabel(s.timezone) : "часовой пояс станции" }}</span>
      <span class="grow"></span>
      <button title="Изменить часы, праздники и назначения расписания" class="mini" @click="openDlg(s)">Изменить</button>
      <button title="Удалить расписание; маршруты с ним перестанут работать" class="mini danger" @click="remove(s)">Удалить</button>
    </div>
    <div class="cols">
      <div>
        <div v-for="d in DAYS" :key="d.n" class="rowline">
          <span>{{ d.name }}</span><span class="mono">{{ hoursText(s.hours[d.n]) || "выходной" }}</span>
        </div>
      </div>
      <div>
        <div v-for="h in s.holidays" :key="h.day" class="rowline"><span>{{ h.name }}</span><span class="mono">{{ dmy(h.day) }}</span></div>
        <div v-if="!s.holidays.length" class="muted">Праздников нет</div>
      </div>
    </div>
    <div>В рабочее время: <b>{{ s.main }}</b>. Вне часов и в праздники: <b>{{ s.alt }}</b>.</div>
    <div class="line">
      <input title="Дата и время, на которые нужно проверить работу расписания" v-model="checkAt[s.id]" type="datetime-local" :aria-label="`Время проверки: ${s.name}`" />
      <button title="Показать, открыто ли расписание в выбранное время и куда пойдёт звонок" class="mini" @click="check(s)">Проверить</button>
      <span v-if="state[s.id]" role="status">
        {{ state[s.id].open ? "Открыто" : "Закрыто" }} ({{ state[s.id].reason }}) → {{ state[s.id].destination }}
      </span>
    </div>
  </section>
  <p v-if="!rows.length" class="muted">Расписаний нет</p>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Расписание" : "Новое расписание" }}</h2>
      <label class="field">Название
        <input title="Название расписания для списков, до 128 знаков" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Часовой пояс
        <TimezonePicker v-model="form.timezone" label="Часовой пояс расписания" empty-label="Как у станции" title="Часовой пояс, по которому считаются рабочие часы расписания; «Как у станции» — пояс станции" />
      </label>
      <fieldset class="grp">
        <legend>Рабочие часы: интервалы через запятую, например 09:00-13:00, 14:00-18:00</legend>
        <label v-for="d in DAYS" :key="d.n" class="field">{{ d.name }}
          <input :title="`${d.name}: интервалы вида 09:00-18:00 через запятую; пусто — выходной`" v-model="form.hours[d.n]" class="mono" placeholder="выходной" />
        </label>
      </fieldset>
      <label class="field">Праздники: по одному в строке, «ДД.ММ.ГГГГ название»
        <textarea title="По одному празднику в строке: ДД.ММ.ГГГГ название" v-model="form.holidays" rows="4" class="mono"></textarea>
      </label>
      <label class="field">В рабочее время
        <select title="Куда направлять звонок в рабочее время" v-model="form.main">
          <option v-for="o in options" :key="o.key" :value="o.key">{{ o.label }}</option>
        </select>
      </label>
      <label class="field">Вне часов и в праздники
        <select title="Куда направлять звонок вне рабочих часов и в праздники" v-model="form.alt">
          <option v-for="o in options" :key="o.key" :value="o.key">{{ o.label }}</option>
        </select>
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить расписание" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import TimezonePicker from "../components/TimezonePicker.vue";
import { zoneLabel } from "../timezones";
import { api, type ExtensionRow, type IvrRow, type QueueRow, type RingGroupRow, type RoomRow, type ScheduleRow, type ScheduleState } from "../api";

const DAYS = [
  { n: "1", name: "Понедельник" }, { n: "2", name: "Вторник" }, { n: "3", name: "Среда" },
  { n: "4", name: "Четверг" }, { n: "5", name: "Пятница" }, { n: "6", name: "Суббота" }, { n: "7", name: "Воскресенье" },
];
const rows = ref<ScheduleRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const groups = ref<RingGroupRow[]>([]);
const rooms = ref<RoomRow[]>([]);
const queues = ref<QueueRow[]>([]);
const ivrs = ref<IvrRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const checkAt = reactive<Record<number, string>>({});
const state = reactive<Record<number, ScheduleState>>({});
const form = reactive({
  name: "", timezone: "", hours: {} as Record<string, string>, holidays: "", main: "none:0", alt: "none:0",
});

const options = computed(() => [
  { key: "none:0", label: "Отбой" },
  ...extensions.value.map((e) => ({ key: `extension:${e.id}`, label: `Добавочный ${e.number} · ${e.name}` })),
  ...groups.value.map((g) => ({ key: `ring_group:${g.id}`, label: `Группа ${g.number} · ${g.name}` })),
  ...rooms.value.map((r) => ({ key: `conference:${r.id}`, label: `Конференция ${r.number} · ${r.name}` })),
  ...queues.value.map((r) => ({ key: `queue:${r.id}`, label: `Очередь ${r.number} · ${r.name}` })),
  ...ivrs.value.map((r) => ({ key: `ivr:${r.id}`, label: `Меню IVR ${r.number} · ${r.name}` })),
]);

const hoursText = (spans?: string[][]) => (spans ?? []).map((s) => `${s[0]}–${s[1]}`).join(", ");
const dmy = (iso: string) => iso.split("-").reverse().join(".");

async function load() {
  try {
    [rows.value, extensions.value, groups.value, rooms.value, queues.value, ivrs.value] = await Promise.all([
      api<ScheduleRow[]>("GET", "/api/schedules"),
      api<ExtensionRow[]>("GET", "/api/extensions"),
      api<RingGroupRow[]>("GET", "/api/ring-groups"),
      api<RoomRow[]>("GET", "/api/conference-rooms"),
      api<QueueRow[]>("GET", "/api/queues"),
      api<IvrRow[]>("GET", "/api/ivr"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(s: ScheduleRow | null) {
  editId.value = s?.id ?? null;
  form.name = s?.name ?? "";
  form.timezone = s?.timezone ?? "";
  form.hours = Object.fromEntries(DAYS.map((d) => [d.n, (s?.hours[d.n] ?? []).map((x) => `${x[0]}-${x[1]}`).join(", ")]));
  form.holidays = (s?.holidays ?? []).map((h) => `${dmy(h.day)} ${h.name}`).join("\n");
  form.main = s ? `${s.main_type}:${s.main_id ?? 0}` : "none:0";
  form.alt = s ? `${s.alt_type}:${s.alt_id ?? 0}` : "none:0";
  dlg.value?.showModal();
}

function parse() {
  const hours: Record<string, string[][]> = {};
  for (const d of DAYS) {
    const text = (form.hours[d.n] ?? "").trim();
    hours[d.n] = text ? text.split(",").map((p) => p.trim().split("-").map((x) => x.trim())) : [];
  }
  const holidays = form.holidays.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => {
    const m = l.match(/^(\d{2})\.(\d{2})\.(\d{4})\s+(.+)$/);
    if (!m) throw new Error(`Праздник «${l}»: нужен формат ДД.ММ.ГГГГ название`);
    return { day: `${m[3]}-${m[2]}-${m[1]}`, name: m[4] };
  });
  const [mt, mid] = form.main.split(":");
  const [at, aid] = form.alt.split(":");
  return {
    name: form.name, timezone: form.timezone.trim() || null, hours, holidays,
    main_type: mt, main_id: mt === "none" ? null : Number(mid),
    alt_type: at, alt_id: at === "none" ? null : Number(aid),
  };
}
async function save() {
  dlgError.value = "";
  try {
    const body = parse();
    if (editId.value) await api("PUT", `/api/schedules/${editId.value}`, body);
    else await api("POST", "/api/schedules", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(s: ScheduleRow) {
  if (!confirm(`Удалить расписание «${s.name}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/schedules/${s.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
async function check(s: ScheduleRow) {
  error.value = "";
  try {
    const when = checkAt[s.id] ? new Date(checkAt[s.id]).toISOString() : new Date().toISOString();
    state[s.id] = await api<ScheduleState>("GET", `/api/schedules/${s.id}/check?at=${encodeURIComponent(when)}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
</script>

<style scoped>
.sch { gap: 12px; }
.sch h2 { margin: 0; font-size: 16px; }
.cols { display: flex; flex-wrap: wrap; gap: 24px; }
.cols > div { flex: 1 1 260px; display: flex; flex-direction: column; gap: 4px; }
.rowline { display: flex; justify-content: space-between; gap: 12px; padding: 4px 0; border-bottom: 1px solid var(--border); }
</style>
