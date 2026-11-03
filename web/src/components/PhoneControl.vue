<template>
  <dialog ref="dlg" class="dlg pcw" @close="reset">
    <div v-if="device">
      <h2>Управление: {{ device.mac }}<span v-if="device.number"> · {{ device.number }}</span></h2>
      <p class="muted small">
        Команды идут на аппарат по сети. Кроме «Обновить настройку» они требуют, чтобы на телефоне были включены
        «Network → Remote Control → Action URI» с адресом станции в списке разрешённых и задан пароль администратора модели.
      </p>
      <div class="actions">
        <button v-for="c in single" :key="c.id" :title="c.title" :class="['mini', { danger: c.danger }]" :disabled="busy" @click="run(c)">{{ c.label }}</button>
        <button title="Перезагрузить этот аппарат; если на нём идёт разговор, перезагрузка прервёт его" class="mini" :disabled="busy" @click="reboot">Перезагрузить</button>
      </div>
      <div class="dial">
        <input title="Номер, на который телефон наберёт сам: цифры, * и #" v-model="number" class="mono" aria-label="Номер для вызова" placeholder="Номер" />
        <button title="Телефон снимет линию и наберёт этот номер; на аппарате должна быть включена функция Click-To-Dial" class="mini" :disabled="busy || !number.trim()" @click="dial">Позвонить с аппарата</button>
      </div>
      <div v-if="error" role="alert" class="alert">{{ error }}</div>
      <div v-if="result" class="out" :class="{ ok: result.ok }" role="status">
        <b>{{ result.title }}: {{ result.ok ? "выполнено" : "не выполнено" }}</b>
        <div v-if="result.error">{{ result.error }}</div>
        <pre v-if="result.text">{{ result.text }}</pre>
      </div>
      <div class="row"><button title="Закрыть окно управления" type="button" class="primary" @click="dlg?.close()">Закрыть</button></div>
    </div>
  </dialog>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { api, type CommandResult, type DeviceRow, type RebootResult } from "../api";
import { COMMAND_LABEL, PHONE_COMMANDS, type PhoneCommand } from "../phoneCommands";

const dlg = ref<HTMLDialogElement | null>(null);
const device = ref<DeviceRow | null>(null);
const number = ref("");
const busy = ref(false);
const error = ref("");
const result = ref<{ title: string; ok: boolean; error: string | null; text: string } | null>(null);
const single = computed(() => PHONE_COMMANDS);

function open(d: DeviceRow) {
  device.value = d;
  number.value = "";
  reset();
  dlg.value?.showModal();
}
function reset() {
  error.value = "";
  result.value = null;
}
async function send(command: string, extra: Record<string, unknown> = {}) {
  if (!device.value) return;
  busy.value = true;
  reset();
  try {
    const r = await api<CommandResult>("POST", "/api/devices/command", { ids: [device.value.id], command, ...extra });
    const x = r.results[0];
    result.value = { title: COMMAND_LABEL[command] ?? command, ok: !!x?.ok, error: x?.error ?? null, text: x?.text ?? "" };
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function run(c: PhoneCommand) {
  if (c.confirm && !window.confirm(c.confirm)) return;
  await send(c.id, c.id === "reset" ? { confirm: true } : {});
}
async function dial() {
  await send("dial", { number: number.value.trim() });
}
async function reboot() {
  if (!device.value || !window.confirm("Перезагрузить аппарат? Идущий на нём разговор будет прерван.")) return;
  busy.value = true;
  reset();
  try {
    const r = await api<RebootResult>("POST", "/api/devices/reboot", { ids: [device.value.id], force: true });
    result.value = r.queued
      ? { title: "Перезагрузить", ok: true, error: null, text: "" }
      : { title: "Перезагрузить", ok: false, error: "Телефон не получил команду: нет адреса или пароля администратора модели", text: "" };
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
defineExpose({ open });
</script>

<style scoped>
.pcw { width: min(560px, 94vw); }
.actions { display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0; }
.dial { display: flex; gap: 8px; align-items: center; margin-bottom: 10px; }
.dial input { flex: 1; min-width: 0; }
.out { margin-top: 10px; padding: 10px 12px; border: 1px solid var(--border); border-radius: 8px; }
.out pre { margin: 6px 0 0; white-space: pre-wrap; max-height: 240px; overflow: auto; }
</style>
