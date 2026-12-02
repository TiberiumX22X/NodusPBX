<template>
  <header class="head">
    <div>
      <h1>Расшифровки</h1>
      <div class="muted sub">Разговоры в виде текста · поиск по словам · расшифровка идёт на станции в фоне, без интернета</div>
    </div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="notice" role="status" class="ok-note">{{ notice }}</div>

  <section v-if="st" class="kpis">
    <div class="card kpi"><div class="muted small">Готово</div><div class="val">{{ st.done }}</div></div>
    <div class="card kpi"><div class="muted small">В очереди</div><div class="val">{{ st.pending + st.queued }}</div></div>
    <div class="card kpi"><div class="muted small">С ошибкой</div><div class="val">{{ st.failed }}</div></div>
  </section>
  <div v-if="st && (!st.vosk || !st.ffmpeg)" role="note" class="alert">
    {{ !st.vosk ? "Модуль распознавания речи (vosk) не установлен: обновите станцию через раздел «Система → Обновление станции», пакет поставится сам." : "На станции нет ffmpeg: он нужен для чтения записей. Обновите станцию через раздел «Система → Обновление станции», пакет поставится сам." }}
  </div>

  <section v-if="st" class="card panel wide" aria-label="Состояние расшифровки">
    <div class="setting-line">
      <span class="lbl">Служба расшифровки<span class="muted hint">{{ workerText }}</span></span>
      <span :class="['pill', { off: !st.worker }]">{{ st.worker ? "Работает" : "Не отвечает" }}</span>
    </div>
    <div class="setting-line">
      <span class="lbl">Автоматическая расшифровка<span class="muted hint">Включено — новые записи переводятся в текст сами. Вручную можно расшифровать любую запись кнопкой «Расшифровать» и при выключенном режиме.</span></span>
      <span :class="['pill', { off: !st.enabled }]">{{ st.enabled ? "Включена" : "Выключена" }}</span>
    </div>
    <div class="setting-line">
      <span class="lbl">Модель<span class="muted hint">{{ modelText }}</span></span>
      <span :class="['pill', { off: st.model_loaded !== true }]">{{ st.model_loaded === true ? "Работает" : st.model_loaded === false ? "Ошибка" : st.model ? "Не проверена" : "Не загружена" }}</span>
    </div>
    <div v-if="st.last.message" :class="st.last.ok ? 'ok-note' : 'alert'" role="status">{{ whenFull(st.last.at) }}: {{ st.last.message }}</div>
    <div v-if="can('settings.edit')" class="actions-row">
      <button title="Включить автоматическую расшифровку новых записей" :disabled="busy || st.enabled" @click="control('enable')">Включить</button>
      <button title="Выключить автоматическую расшифровку; ручная («Расшифровать» у записи) продолжит работать" :disabled="busy || !st.enabled" @click="control('disable')">Выключить</button>
      <button title="Сбросить модель из памяти и загрузить заново: так проверяется, что она рабочая; результат появится выше" class="primary" :disabled="busy || !st.model" @click="control('reload')">Перезагрузить модель</button>
    </div>
  </section>

  <section v-if="can('settings.edit')" class="settings">
    <SettingsForm :fields="TRANSCRIBE_FIELDS" :lead="TRANSCRIBE_LEAD" save-title="Сохранить настройки расшифровки" @saved="load" />
    <div class="card panel">
      <div class="setting-line">
        <span class="lbl">Языковая модель<span class="muted hint">{{ st?.model ? "Загружена. Новый архив заменит её." : "Не загружена: без неё расшифровка не работает. Подойдёт vosk-model-small-ru (.zip, около 45 МБ, не больше 300 МБ)." }}</span></span>
        <input ref="fileInput" title="Архив .zip с языковой моделью Vosk для русского языка" type="file" accept=".zip" aria-label="Архив модели" :disabled="busy" @change="onFile" />
        <button title="Загрузить выбранный архив модели на станцию" class="primary" :disabled="!file || busy || !!fileError" @click="sendModel">Загрузить модель</button>
      </div>
      <div v-if="file" class="muted small" role="status">Выбрано: <span class="mono">{{ file.name }}</span>, {{ sizeText(file.size) }}</div>
      <div v-if="fileError" role="alert" class="alert">{{ fileError }}</div>
      <JobProgress v-if="progress" title="Загрузка модели" :progress="progress" />
    </div>
  </section>

  <section v-if="can('settings.edit')" class="card panel wide" aria-label="Журнал расшифровки">
    <div class="setting-line">
      <span class="lbl">Журнал расшифровки<span class="muted hint">Последние сообщения фоновой службы об этой функции: загрузка модели, ошибки записей. Полный журнал — «Система → Диагностика и службы → Журналы».</span></span>
      <button title="Загрузить свежие строки журнала расшифровки" :disabled="busy" @click="loadLog">{{ logLines === null ? "Показать журнал" : "Обновить" }}</button>
    </div>
    <pre v-if="logLines !== null" class="logbox mono" aria-label="Строки журнала расшифровки">{{ logLines.length ? logLines.join("\n") : "Сообщений пока нет" }}</pre>
  </section>

  <section class="card filters">
    <div class="row">
      <label class="field">Слово или фраза
        <input title="Часть слова или фраза из разговора; регистр не важен; Enter — искать" v-model="q" placeholder="например: счёт" @keydown.enter="search" />
      </label>
      <button title="Найти разговоры, в которых есть эти слова" class="primary" @click="search">Найти</button>
      <button title="Очистить поиск и показать все расшифровки" @click="reset">Сбросить</button>
    </div>
  </section>

  <section class="card scroll">
    <table>
      <thead><tr><th>Время</th><th>Откуда</th><th>Куда</th><th>Длит.</th><th>Текст</th><th></th></tr></thead>
      <tbody>
        <template v-for="r in rows" :key="r.recording_id">
          <tr>
            <td class="nowrap">{{ when(r.started_at) }}</td>
            <td class="mono">{{ r.caller }}</td>
            <td class="mono">{{ r.callee }}</td>
            <td class="nowrap">{{ r.billsec }} с</td>
            <td>
              <span v-if="r.status === 'queued'" class="muted">В очереди на расшифровку…</span>
              <span v-else-if="r.status === 'failed'" class="bad">Не удалось: {{ r.error }}</span>
              <span v-else-if="!r.text" class="muted">Речи не найдено</span>
              <span v-else>{{ r.text }}</span>
            </td>
            <td class="actions">
              <button title="Открыть или закрыть проигрыватель этой записи" class="mini" @click="playing = playing === r.recording_id ? null : r.recording_id">{{ playing === r.recording_id ? "Закрыть" : "Слушать" }}</button>
              <TranscribeButton v-if="can('recordings.listen')" :id="r.recording_id" :status="r.status" @queued="requeued" @failed="(m) => (error = m)" />
            </td>
          </tr>
          <tr v-if="playing === r.recording_id" class="player">
            <td colspan="6"><audio controls autoplay preload="none" :src="`/api/recordings/${r.recording_id}/audio`"></audio></td>
          </tr>
        </template>
        <tr v-if="!rows.length"><td colspan="6" class="muted">Расшифровок нет</td></tr>
      </tbody>
    </table>
  </section>
  <div class="pager" v-if="total > limit">
    <button title="Предыдущая страница" :disabled="offset === 0" @click="page(-1)">Назад</button>
    <span class="muted">{{ offset + 1 }}–{{ Math.min(offset + limit, total) }} из {{ total }}</span>
    <button title="Следующая страница" :disabled="offset + limit >= total" @click="page(1)">Вперёд</button>
  </div>
</template>

<script setup lang="ts">
import { when, whenFull } from "../format";
import TranscribeButton from "../components/TranscribeButton.vue";
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api, uploadWithProgress } from "../api";
import JobProgress from "../components/JobProgress.vue";
import { MB, checkFile, sizeText, stageOf } from "../uploadCheck";
import type { Stage } from "../uploadCheck";
import { can } from "../session";
import SettingsForm from "../components/SettingsForm.vue";
import { TRANSCRIBE_FIELDS, TRANSCRIBE_LEAD } from "../settingsFields";

interface St {
  enabled: boolean; vosk: boolean; ffmpeg: boolean; model: boolean; done: number; failed: number; pending: number; queued: number;
  worker: boolean; worker_seconds: number | null; model_loaded: boolean | null; last: { at: string | null; ok: boolean | null; message: string | null };
}
interface Row { recording_id: number; started_at: string; caller: string; callee: string; billsec: number; status: string; text: string; error: string | null }
const st = ref<St | null>(null);
const rows = ref<Row[]>([]);
const total = ref(0);
const limit = 20;
const offset = ref(0);
const q = ref("");
const error = ref("");
const notice = ref("");
const busy = ref(false);
const file = ref<File | null>(null);
const playing = ref<number | null>(null);

async function load() {
  error.value = "";
  try {
    st.value = await api<St>("GET", "/api/transcripts/status");
    const r = await api<{ total: number; items: Row[] }>("GET", `/api/transcripts?q=${encodeURIComponent(q.value)}&limit=${limit}&offset=${offset.value}`);
    rows.value = r.items;
    total.value = r.total;
  } catch (e) {
    error.value = (e as Error).message;
  }
}
const logLines = ref<string[] | null>(null);
let timer: number | undefined;
onMounted(() => {
  void load();
  // пока есть записи в очереди или идёт перезагрузка, состояние обновляется само
  timer = window.setInterval(() => { if (document.visibilityState === "visible" && st.value && (st.value.queued > 0 || waiting.value)) void load(); }, 4000);
});
onBeforeUnmount(() => window.clearInterval(timer));
const waiting = ref(false);
const workerText = computed(() => {
  const s = st.value;
  if (!s) return "";
  if (!s.vosk) return "Модуль распознавания речи (vosk) не установлен";
  return s.worker ? "Фоновая служба станции отвечает и забирает записи по одной" : "Фоновая служба давно не отмечалась: проверьте её в «Система → Диагностика и службы» и в журнале";
});
const modelText = computed(() => {
  const s = st.value;
  if (!s) return "";
  if (!s.model) return "Не загружена: без неё расшифровка не работает";
  if (s.model_loaded === false) return "Файлы есть, но модель не загрузилась: причина показана выше";
  return s.model_loaded === true ? "Загружена и проверена" : "Файлы на месте; нажмите «Перезагрузить модель», чтобы проверить, что она рабочая";
});
async function control(what: "enable" | "disable" | "reload") {
  busy.value = true; error.value = ""; notice.value = "";
  try {
    st.value = await api<St>("POST", `/api/transcripts/${what}`);
    if (what === "reload") { notice.value = "Запрос отправлен: служба загрузит модель в течение нескольких секунд"; waiting.value = true; window.setTimeout(() => { waiting.value = false; }, 30000); }
  } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
async function loadLog() {
  busy.value = true; error.value = "";
  try { logLines.value = (await api<{ lines: string[] }>("GET", "/api/transcripts/log")).lines; }
  catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const requeued = () => { notice.value = "Запись поставлена в очередь"; return load(); };
const search = () => { offset.value = 0; return load(); };
const reset = () => { q.value = ""; return search(); };
const page = (d: number) => { offset.value += d * limit; return load(); };
const fileInput = ref<HTMLInputElement | null>(null);
const fileError = ref("");
const progress = ref<Stage | null>(null);
const MODEL_RULE = { maxBytes: 300 * MB, ext: ".zip", what: "Модель", hint: "Нужна небольшая русская модель vosk-model-small-ru (около 45 МБ), а не полная." };
const onFile = (ev: Event) => {
  file.value = (ev.target as HTMLInputElement).files?.[0] ?? null;
  fileError.value = file.value ? checkFile(file.value, MODEL_RULE) : "";
  notice.value = ""; error.value = "";
};
async function sendModel() {
  const f = file.value;
  if (!f || checkFile(f, MODEL_RULE)) return;
  busy.value = true; error.value = ""; notice.value = "";
  progress.value = { percent: 0, stage: "Передача файла" };
  const after = "Файл передан, станция распаковывает и проверяет модель (до минуты)";
  try {
    await uploadWithProgress("/api/transcripts/model", f, "POST", (l, t) => { progress.value = stageOf(l, t, after); }, { "Content-Type": "application/octet-stream" });
    notice.value = "Модель загружена. Нажмите «Перезагрузить модель», чтобы проверить, что она рабочая";
    file.value = null;
    if (fileInput.value) fileInput.value.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
    progress.value = null;
  }
  await load();
}
</script>

<style scoped>
.kpis { display: flex; flex-wrap: wrap; gap: 12px; }
.kpi { flex: 1 1 180px; padding: 16px; }
.val { font-size: 28px; font-weight: 600; color: var(--head); }
.settings { display: flex; flex-direction: column; gap: 12px; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.actions-row { display: flex; flex-wrap: wrap; gap: 8px; }
.wide { max-width: none; }
.wide .setting-line > .lbl { flex: 1 1 260px; }  /* значок состояния и кнопка у правого края */
.pill.off { background: var(--soft); color: var(--muted); }
.logbox { max-height: 280px; overflow: auto; white-space: pre-wrap; font-size: 12px; margin: 0; }
.pager { display: flex; gap: 12px; align-items: center; justify-content: center; }
</style>
