<template>
  <header class="head">
    <div>
      <h1>Прошивки телефонов</h1>
      <div class="muted sub">Файлы прошивок по моделям, кто на какой версии и раздача телефонам с портала</div>
    </div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="note" class="ok-note" role="status">{{ note }}</div>

  <section v-if="data" class="panel">
    <label class="check"><input title="Выключите, чтобы телефоны перестали получать адрес прошивки в настройках и не обновлялись с портала" type="checkbox" :checked="data.enabled" @change="toggle(($event.target as HTMLInputElement).checked)" /> Раздавать прошивки телефонам</label>
    <div class="muted small">Папка с файлами: <span class="mono">{{ data.folder }}</span>. Телефон берёт новую прошивку при следующей загрузке настроек (после перезагрузки или по расписанию), если версия в файле отличается от установленной.</div>
  </section>

  <section v-if="data" class="panel" aria-label="Загрузка прошивки">
    <h2>Загрузить прошивку</h2>
    <div v-if="!data.models.length" class="muted" role="note">Моделей телефонов пока нет: прошивка привязывается к модели. Сначала добавьте модель в разделе <a title="Открыть «Модели и шаблоны»: там создаются модели телефонов" href="#/models">«Модели и шаблоны»</a>.</div>
    <div v-else class="row">
      <label class="field">Для какой модели
        <select title="Модель телефона, которой достанется эта прошивка; прежний файл модели будет заменён" v-model.number="modelId" :disabled="busy">
          <option :value="0">— выберите модель —</option>
          <option v-for="m in data.models" :key="m.id" :value="m.id">{{ m.name }}{{ m.vendor ? ` (${m.vendor})` : "" }}{{ m.file && !m.file.missing ? " · файл загружен" : "" }}</option>
        </select>
      </label>
      <label class="field">Файл прошивки
        <input ref="formFile" title="Файл прошивки с компьютера; не больше 128 МБ" type="file" :disabled="busy" @change="onFormFile" />
      </label>
      <button class="primary" title="Загрузить выбранный файл для выбранной модели" :disabled="busy || !modelId || !formPicked || !!formError" @click="sendForm">Загрузить прошивку</button>
    </div>
    <div v-if="formPicked" class="muted small" role="status">Выбрано: {{ formPicked.name }}, {{ sizeText(formPicked.size) }}</div>
    <div v-if="formError" role="alert" class="alert">{{ formError }}</div>
    <JobProgress v-if="progress" title="Загрузка прошивки" :progress="progress" />
  </section>

  <section v-if="data" class="card scroll">
    <table>
      <thead><tr><th>Модель</th><th>Нужная версия</th><th>Файл</th><th>Размер</th><th>Контрольная сумма</th><th>Телефонов</th><th>Не на нужной версии</th><th></th></tr></thead>
      <tbody>
        <tr v-for="m in data.models" :key="m.id">
          <td class="strong">{{ m.name }}<div class="muted small">{{ m.vendor || "" }}</div></td>
          <td class="mono">{{ m.target || "—" }}</td>
          <td class="mono">
            <template v-if="m.file && !m.file.missing">{{ m.file.name }}</template>
            <span v-else-if="m.file" class="err">{{ m.file.name }} — файл пропал</span>
            <span v-else class="muted">не загружен</span>
          </td>
          <td>{{ m.file && !m.file.missing ? size(m.file.bytes!) : "—" }}</td>
          <td class="mono small"><span v-if="m.file && !m.file.missing" :title="m.file.sha256">{{ m.file.sha256!.slice(0, 12) }}…</span><span v-else>—</span></td>
          <td>{{ m.devices }}<div v-if="m.versions.length" class="muted small">{{ m.versions.join(", ") }}</div></td>
          <td :class="{ warn: m.outdated > 0 }">{{ m.target ? m.outdated + (m.unknown ? ` (ещё ${m.unknown} не сообщили версию)` : "") : "версия не задана" }}</td>
          <td>
            <div class="actions">
              <button :title="`Загрузить файл прошивки для модели ${m.name}; прежний файл будет заменён`" class="mini" :disabled="busy" @click="pick(m)">Загрузить</button>
              <button :title="`Удалить файл прошивки модели ${m.name} с сервера; телефоны перестанут её получать`" class="mini" :disabled="busy || !m.file" @click="removeFile(m)">Удалить файл</button>
              <button :title="`Перезагрузить телефоны модели ${m.name} с другой версией, чтобы они взяли прошивку; занятые разговором пропускаются`" class="mini" :disabled="!m.outdated || busy" @click="reboot(m)">Обновить телефоны</button>
            </div>
          </td>
        </tr>
        <tr v-if="!data.models.length"><td colspan="8" class="muted">Моделей телефонов нет</td></tr>
      </tbody>
    </table>
  </section>

  <section v-if="data?.orphans.length" class="panel">
    <h2>Лишние файлы</h2>
    <div class="muted small">Лежат в папке прошивок, но не назначены ни одной модели.</div>
    <div v-for="o in data.orphans" :key="o.name" class="setting-line">
      <span class="mono">{{ o.name }} · {{ size(o.bytes) }}</span>
      <button :title="`Удалить файл ${o.name} с сервера`" class="mini" :disabled="busy" @click="drop(o.name)">Удалить</button>
    </div>
  </section>
  <input ref="fileInput" type="file" class="hidden" title="Выбрать файл прошивки на компьютере" aria-label="Файл прошивки" @change="send" />
  <p class="muted small">Номер версии для модели задаётся в «Автонастройка телефонов → Модели и шаблоны» (поле «Версия прошивки»). Имя файла берётся из загруженного файла и должно совпадать с тем, что запрашивает телефон.</p>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, uploadWithProgress } from "../api";
import JobProgress from "../components/JobProgress.vue";
import { MB, checkFile, safeName, sizeText, stageOf } from "../uploadCheck";
import type { Stage } from "../uploadCheck";

interface FileInfo { name: string; missing: boolean; bytes?: number; uploaded_at?: string; sha256?: string }
interface ModelRow { id: number; name: string; vendor: string | null; target: string | null; file: FileInfo | null; devices: number; unknown: number; outdated: number; outdated_ids: number[]; versions: string[] }
interface Data { enabled: boolean; folder: string; models: ModelRow[]; orphans: { name: string; bytes: number }[] }
const data = ref<Data | null>(null);
const error = ref("");
const note = ref("");
const busy = ref(false);

const size = sizeText;

async function load() {
  try { data.value = await api<Data>("GET", "/api/firmware"); } catch (e) { error.value = (e as Error).message; }
}
async function run(fn: () => Promise<string | void>) {
  error.value = ""; note.value = ""; busy.value = true;
  try { note.value = (await fn()) ?? ""; await load(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const toggle = (on: boolean) => run(async () => { await api("PUT", "/api/firmware/enabled", { enabled: on }); return on ? "Раздача прошивок включена" : "Раздача прошивок выключена"; });
const fileInput = ref<HTMLInputElement | null>(null);
let target: ModelRow | null = null;
function pick(m: ModelRow) {
  target = m;
  fileInput.value?.click();
}
const FW_RULE = { maxBytes: 128 * MB, what: "Прошивка" };
const progress = ref<Stage | null>(null);
async function uploadFor(m: { id: number; name: string }, f: File) {
  const bad = checkFile(f, FW_RULE);
  if (bad) { error.value = bad; return; }
  const name = safeName(f.name);
  error.value = ""; note.value = ""; busy.value = true;
  progress.value = { percent: 0, stage: "Передача файла" };
  try {
    await uploadWithProgress(`/api/phone-models/${m.id}/firmware?name=${encodeURIComponent(name)}`, f, "PUT",
      (l, t) => { progress.value = stageOf(l, t, "Файл передан, станция сохраняет его"); });
    note.value = `Загружена прошивка ${name} для ${m.name}`;
  } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; progress.value = null; }
  await load();
}
function send(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  const m = target;
  input.value = "";
  if (!f || !m) return;
  return uploadFor(m, f);
}
// форма «Загрузить прошивку»: выбор модели и файла
const modelId = ref(0);
const formFile = ref<HTMLInputElement | null>(null);
const formPicked = ref<File | null>(null);
const formError = ref("");
const onFormFile = (ev: Event) => {
  formPicked.value = (ev.target as HTMLInputElement).files?.[0] ?? null;
  formError.value = formPicked.value ? checkFile(formPicked.value, FW_RULE) : "";
};
async function sendForm() {
  const m = data.value?.models.find((x) => x.id === modelId.value);
  const f = formPicked.value;
  if (!m || !f) return;
  await uploadFor(m, f);
  if (!error.value) { formPicked.value = null; if (formFile.value) formFile.value.value = ""; }
}
const removeFile = (m: ModelRow) => confirm(`Удалить файл прошивки модели ${m.name}? Телефоны перестанут получать её с портала.`) && run(async () => {
  await api("DELETE", `/api/phone-models/${m.id}/firmware`);
  return `Файл прошивки модели ${m.name} удалён`;
});
const drop = (name: string) => confirm(`Удалить файл ${name}?`) && run(async () => { await api("DELETE", `/api/firmware/files/${encodeURIComponent(name)}`); return "Файл удалён"; });
const reboot = (m: ModelRow) => confirm(`Перезагрузить ${m.outdated} телефонов модели ${m.name}? Они обновятся при загрузке настроек.`) && run(async () => {
  const r = await api<{ queued?: number; skipped?: unknown[] }>("POST", "/api/devices/reboot", { ids: m.outdated_ids });
  return `Перезагрузка запущена: ${r.queued ?? m.outdated}${r.skipped?.length ? `, пропущено ${r.skipped.length}` : ""}`;
});
onMounted(load);
</script>

<style scoped>
.check { display: flex; align-items: center; gap: 8px; font-size: 14px; }
.check input { width: 18px; height: 18px; min-height: 0; }
.warn { color: var(--warn-fg); font-weight: 600; }
.hidden { display: none; }
.row { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; margin: 8px 0; }
.field { display: flex; flex-direction: column; gap: 4px; font-size: 14px; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
