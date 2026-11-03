<template>
  <dialog ref="dlg" class="dlg rsw" @close="msg = ''">
    <form class="form" @submit.prevent="save">
      <h2>Перезагрузка телефонов по расписанию</h2>
      <p class="muted small">
        Станция сама отправит всем телефонам команду перезагрузки в выбранные дни и время (по времени станции).
        Телефоны, у которых в этот момент идёт разговор, пропускаются. Команды уходят пачками с паузой, чтобы телефоны
        не регистрировались и не скачивали настройку одновременно.
      </p>
      <label class="field row-inline">
        <input title="Включить или выключить перезагрузку телефонов по расписанию" v-model="f.enabled" type="checkbox" />
        Перезагружать по расписанию
      </label>
      <fieldset class="days" :disabled="!f.enabled">
        <legend>Дни недели</legend>
        <label v-for="d in DAYS" :key="d" class="day">
          <input :title="`Перезагружать телефоны в день: ${d}`" v-model="f.days" type="checkbox" :value="d" />{{ d }}
        </label>
      </fieldset>
      <label class="field">Время запуска
        <input title="Время начала перезагрузки по времени станции, например 03:00; лучше ночью, когда никто не звонит" v-model="f.time" type="time" required :disabled="!f.enabled" />
      </label>
      <div class="sub-title muted small">Пачки (действуют и для кнопок «Перезагрузить все» и «Перезагрузить» у выбранных)</div>
      <label class="field">Телефонов в пачке
        <input title="Сколько телефонов получают команду подряд, без паузы; от 1 до 50" v-model.number="f.batch_size" type="number" min="1" max="50" required />
      </label>
      <label class="field">Пауза между пачками, секунд
        <input title="Сколько секунд ждать после каждой пачки, прежде чем отправить следующую; от 1 до 300" v-model.number="f.pause_seconds" type="number" min="1" max="300" required />
      </label>
      <div class="muted small" v-if="lastRun">Последний запуск по расписанию: {{ lastRun }}</div>
      <div v-if="error" role="alert" class="alert">{{ error }}</div>
      <div v-if="msg" role="status" class="alert ok">{{ msg }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Закрыть</button>
        <button title="Сохранить расписание и размер пачек" class="primary" :disabled="saving">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { reactive, ref } from "vue";
import { api, type RebootSchedule } from "../api";

const DAYS = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"];
const dlg = ref<HTMLDialogElement | null>(null);
const f = reactive({ enabled: false, days: [] as string[], time: "03:00", batch_size: 5, pause_seconds: 10 });
const lastRun = ref("");
const error = ref("");
const msg = ref("");
const saving = ref(false);

function fill(s: RebootSchedule) {
  Object.assign(f, { enabled: s.enabled, days: [...s.days], time: s.time, batch_size: s.batch_size, pause_seconds: s.pause_seconds });
  lastRun.value = s.last_run ?? "";
}

async function open() {
  error.value = "";
  msg.value = "";
  dlg.value?.showModal();
  try {
    fill(await api<RebootSchedule>("GET", "/api/phone-reboot-schedule"));
  } catch (e) {
    error.value = (e as Error).message;
  }
}

async function save() {
  error.value = "";
  msg.value = "";
  if (f.enabled && !f.days.length) {
    error.value = "Выберите хотя бы один день недели";
    return;
  }
  saving.value = true;
  try {
    // при выключенном расписании дни не нужны, но сервер требует хотя бы один
    const body = { ...f, days: f.days.length ? f.days : ["вс"] };
    fill(await api<RebootSchedule>("PUT", "/api/phone-reboot-schedule", body));
    msg.value = f.enabled ? "Расписание сохранено" : "Расписание выключено, размер пачек сохранён";
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    saving.value = false;
  }
}

defineExpose({ open });
</script>

<style scoped>
.rsw { width: min(520px, 94vw); }
.days { display: flex; flex-wrap: wrap; gap: 6px 14px; border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; }
.day { display: inline-flex; align-items: center; gap: 4px; }
.row-inline { flex-direction: row; align-items: center; gap: 8px; }
.sub-title { margin-top: 4px; }
</style>
