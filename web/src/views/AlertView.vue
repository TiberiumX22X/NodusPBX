<template>
  <header class="head">
    <div>
      <h1>Тревога</h1>
      <div class="muted sub">Аварийное оповещение одной кнопкой: сообщение идёт вне очереди, телефоны отвечают сами</div>
    </div>
    <button title="Создать новый сценарий тревоги" v-if="canManage" class="primary" @click="openDlg(null)">Добавить сценарий</button>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <section v-if="active.length" class="card pad now" role="alert">
    <h2>Идёт сейчас</h2>
    <div v-for="j in active" :key="j.id" class="line">
      <span class="grow"><b>{{ j.scenario }}</b> · {{ j.kind_title }} · дозвонились {{ j.answered }} из {{ j.total }}
        <span v-if="j.busy + j.no_answer + j.failed" class="muted">(занято {{ j.busy }}, не ответили {{ j.no_answer }}, ошибок {{ j.failed }})</span></span>
      <button v-if="scenarioOf(j) && j.kind !== 'clear'" :title="`Остановить тревогу «${j.scenario}»${scenarioOf(j)?.clear_sound ? ' и сообщить об отбое' : ''}`" class="danger" @click="clearAlert(scenarioOf(j)!)">Отбой</button>
    </div>
  </section>

  <section class="tiles" aria-label="Сценарии">
    <div v-for="s in scenarios" :key="s.id" :class="['tile', s.kind, { off: !s.enabled }]">
      <div class="tt">{{ s.kind_title }}</div>
      <h2>{{ s.name }}</h2>
      <div class="muted">{{ s.audience.join(", ") }} · {{ s.mode === "multicast" ? "multicast" : "SIP" }} · повторов {{ s.repeat_count }}</div>
      <div class="muted">{{ s.sound || "Сообщение не выбрано" }}<span v-if="!s.enabled"> · выключен</span></div>
      <div class="line end">
        <button v-if="canSend" :title="`Запустить тревогу «${s.name}»: сообщение услышат ${s.audience.join(', ')}`" class="big" :disabled="busy || !s.enabled || s.active" @click="launch(s)">{{ s.active ? "Идёт" : "Запустить" }}</button>
        <button v-if="canSend && s.active" :title="`Дать отбой по сценарию «${s.name}»`" class="danger" @click="clearAlert(s)">Отбой</button>
        <button v-if="canManage" :title="`Изменить сценарий «${s.name}»`" class="mini" @click="openDlg(s)">Изменить</button>
        <button v-if="canManage" :title="`Удалить сценарий «${s.name}»`" class="mini danger" @click="remove(s)">Удалить</button>
      </div>
    </div>
    <div v-if="!scenarios.length" class="muted">Сценариев нет. {{ canManage ? "Добавьте первый: «Пожар», «Учебная тревога»." : "Попросите администратора добавить." }}</div>
  </section>

  <h2>Журнал</h2>
  <section class="card scroll">
    <table>
      <thead><tr><th>Когда</th><th>Сценарий</th><th>Вид</th><th>Запустил</th><th>Состояние</th><th>Итог</th></tr></thead>
      <tbody>
        <tr v-for="j in log" :key="j.id">
          <td>{{ when(j.created_at) }}</td>
          <td class="strong">{{ j.scenario }}</td>
          <td>{{ j.kind_title }}</td>
          <td>{{ j.by }}</td>
          <td>{{ STATUS[j.status] ?? j.status }}<span v-if="j.error" class="muted"> · {{ j.error }}</span></td>
          <td>{{ j.mode === "sip" ? `Дозвонились: ${j.answered} из ${j.total}` : `Адресатов на связи: ${j.total}` }}</td>
        </tr>
        <tr v-if="!log.length"><td colspan="6" class="muted">Тревог пока не было</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg wide" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Сценарий тревоги" : "Новый сценарий" }}</h2>
      <label class="field">Название
        <input title="Название кнопки, например «Пожар — корпус 1»" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Вид
        <select title="Вид определяет цвет кнопки и важность: пожар и ЧС идут впереди всего" v-model="form.kind">
          <option v-for="(t, k) in KINDS" :key="k" :value="k">{{ t }}</option>
        </select>
      </label>
      <label class="field">Сообщение
        <select title="Запись из библиотеки звуков, которая прозвучит на телефонах" v-model="form.sound_id">
          <option :value="null">Не выбрано</option>
          <option v-for="x in sounds" :key="x.id" :value="x.id">{{ x.name }}</option>
        </select>
      </label>
      <label class="field">Сообщение отбоя
        <select title="Если выбрано, после отбоя оно прозвучит тем же адресатам" v-model="form.clear_sound_id">
          <option :value="null">Без сообщения</option>
          <option v-for="x in sounds" :key="x.id" :value="x.id">{{ x.name }}</option>
        </select>
      </label>
      <label class="field">Способ доставки
        <select title="SIP — вызов каждого телефона, multicast — один поток на всех (адрес в настройках оповещения)" v-model="form.mode">
          <option value="sip">Вызовы (SIP)</option>
          <option value="multicast">Групповая рассылка (multicast)</option>
        </select>
      </label>
      <fieldset class="chips">
        <legend>Кому (пусто — всем)</legend>
        <label v-for="g in groups" :key="g.id" class="check">
          <input :title="`Оповещать группу «${g.name}»`" type="checkbox" :value="g.id" v-model="form.group_ids" /> {{ g.name }}
        </label>
      </fieldset>
      <div class="line">
        <label class="field">Повторов недозвонившимся
          <input title="Сколько раз всего вызывать телефоны, которые не ответили, от 1 до 10" v-model.number="form.repeat_count" type="number" min="1" max="10" />
        </label>
        <label class="field">Пауза между повторами, с
          <input title="Через сколько секунд повторять вызов, от 5 до 600" v-model.number="form.repeat_pause" type="number" min="5" max="600" />
        </label>
      </div>
      <label class="check"><input title="Выключенный сценарий нельзя запустить" type="checkbox" v-model="form.enabled" /> Сценарий включён</label>
      <label class="field">Примечание
        <input title="Пояснение для диспетчеров, когда применять сценарий" v-model="form.note" />
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить сценарий" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { whenFull as when } from "../format";
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import { api, type SoundRow } from "../api";
import { session } from "../session";

interface Scenario {
  id: number; name: string; kind: string; kind_title: string; sound_id: number | null; sound: string | null;
  clear_sound_id: number | null; clear_sound: string | null; mode: "sip" | "multicast"; group_ids: number[];
  audience: string[]; repeat_count: number; repeat_pause: number; enabled: boolean; note: string | null; active: boolean;
}
interface AlertJob {
  id: number; created_at: string; scenario: string; kind: string; kind_title: string; by: string; status: string;
  mode: string; total: number; answered: number; busy: number; no_answer: number; failed: number; error: string | null;
}
const KINDS: Record<string, string> = { fire: "Пожар", emergency: "ЧС", drill: "Учебная тревога", info: "Информирование" };
const STATUS: Record<string, string> = { queued: "В очереди", running: "Идёт", done: "Завершено", cancelled: "Остановлено", failed: "Ошибка" };
const can = (p: string) => session.permissions.includes(p);
const canSend = computed(() => can("alert.send"));
const canManage = computed(() => can("alert.manage"));

const scenarios = ref<Scenario[]>([]);
const active = ref<AlertJob[]>([]);
const log = ref<AlertJob[]>([]);
const sounds = ref<SoundRow[]>([]);
const groups = ref<{ id: number; name: string }[]>([]);
const error = ref("");
const busy = ref(false);
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const blank = () => ({
  name: "", kind: "fire", sound_id: null as number | null, clear_sound_id: null as number | null,
  mode: "sip", group_ids: [] as number[], repeat_count: 3, repeat_pause: 30, enabled: true, note: "",
});
const form = reactive(blank());
let timer: number | undefined;

const scenarioOf = (j: AlertJob) => scenarios.value.find((s) => s.name === j.scenario);

async function refresh() {
  try {
    [scenarios.value, active.value, log.value] = await Promise.all([
      api<Scenario[]>("GET", "/api/alerts/scenarios"),
      api<AlertJob[]>("GET", "/api/alerts/active"),
      api<AlertJob[]>("GET", "/api/alerts/log"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(async () => {
  await refresh();
  timer = window.setInterval(refresh, 3000);
  if (canManage.value) {
    try {
      sounds.value = await api<SoundRow[]>("GET", "/api/sounds");
      groups.value = (await api<{ id: number; name: string; kind: string }[]>("GET", "/api/groups")).filter((g) => g.kind === "division");
    } catch (e) {
      error.value = (e as Error).message;
    }
  }
});
onUnmounted(() => window.clearInterval(timer));

async function launch(s: Scenario) {
  error.value = "";
  if (!confirm(`Запустить тревогу «${s.name}»? Сообщение услышат: ${s.audience.join(", ")}.`)) return;
  busy.value = true;
  try {
    await api("POST", `/api/alerts/scenarios/${s.id}/launch`);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
  await refresh();
}
async function clearAlert(s: Scenario) {
  error.value = "";
  if (!confirm(`Дать отбой по сценарию «${s.name}»?`)) return;
  try {
    await api("POST", `/api/alerts/scenarios/${s.id}/clear`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await refresh();
}
function openDlg(s: Scenario | null) {
  editId.value = s?.id ?? null;
  Object.assign(form, s ? { ...s, note: s.note ?? "", group_ids: [...s.group_ids] } : blank());
  dlgError.value = "";
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body = { ...form, note: form.note || null };
  try {
    if (editId.value) await api("PUT", `/api/alerts/scenarios/${editId.value}`, body);
    else await api("POST", "/api/alerts/scenarios", body);
    dlg.value?.close();
    await refresh();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(s: Scenario) {
  if (!confirm(`Удалить сценарий «${s.name}»?`)) return;
  try {
    await api("DELETE", `/api/alerts/scenarios/${s.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await refresh();
}
</script>

<style scoped>
.now { border-color: #c0392b; }
.now h2 { margin: 0 0 8px; font-size: 15px; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 16px; }
.tile { border: 1px solid var(--border, #d6e3e5); border-left-width: 8px; border-radius: 10px; padding: 16px; display: flex; flex-direction: column; gap: 6px; background: var(--card, #fff); }
.tile h2 { margin: 0; font-size: 18px; }
.tile.fire { border-left-color: #c0392b; }
.tile.emergency { border-left-color: #d68910; }
.tile.drill { border-left-color: #2e86c1; }
.tile.info { border-left-color: #7f8c8d; }
.tile.off { opacity: 0.6; }
.tt { font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; color: var(--muted, #5b6b70); }
button.big { padding: 10px 22px; font-size: 16px; background: #c0392b; color: #fff; border: 0; border-radius: 8px; cursor: pointer; }
button.big:disabled { opacity: 0.5; cursor: default; }
.chips { border: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px 16px; }
.check { display: inline-flex; gap: 6px; align-items: center; }
</style>
