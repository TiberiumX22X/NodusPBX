<template>
  <header class="head">
    <div>
      <h1>Журнал звонков</h1>
      <div class="muted sub">Все звонки станции · записи слушаются здесь же · хранение настраивается в «Настройках»</div>
    </div>
    <div class="bar"><a title="Скачивает файл CSV со звонками по текущим условиям фильтра" class="btn" :href="`/api/calls.csv?${params()}`" download>Выгрузить в CSV</a></div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <section class="card filters">
    <div class="chips" aria-label="Тип звонка">
      <button :title="`Показать звонки типа «${d.title}»`" v-for="d in dirs" :key="d.id" :aria-pressed="f.direction === d.id"
        :class="['mini', { on: f.direction === d.id }]" @click="f.direction = d.id">{{ d.title }}</button>
    </div>
    <div class="row">
      <label class="field">С даты<input title="Начало периода; если пусто, дата не ограничивается" v-model="f.from" type="date" /></label>
      <label class="field">По дату<input title="Конец периода включительно; если пусто, дата не ограничивается" v-model="f.to" type="date" /></label>
      <label class="field">Номер<input title="Часть номера звонящего или вызываемого, например 1001" v-model="f.q" class="mono" placeholder="часть номера" /></label>
      <label class="field">Итог
        <select title="Отбор по результату звонка: отвеченные, пропущенные и т. д." v-model="f.disposition">
          <option v-for="(t, k) in RESULT_FILTER" :key="k" :value="k">{{ t }}</option>
        </select>
      </label>
      <label class="check"><input title="Оставляет в списке только звонки, у которых есть запись разговора" v-model="f.rec" type="checkbox" /> Только с записью</label>
      <button title="Применить условия: показать звонки по выбранным датам, номеру и итогу" class="primary" @click="search">Найти</button>
      <button title="Очистить все условия и показать звонки за всё время" @click="reset">Сбросить</button>
    </div>
  </section>

  <section class="card scroll">
    <table>
      <thead><tr><th>Время</th><th>Откуда</th><th>Куда</th><th>Тип</th><th>Итог</th><th>Длит.</th><th>Запись</th></tr></thead>
      <tbody>
        <template v-for="c in rows" :key="c.id">
          <tr>
            <td class="nowrap">{{ formatTime(c.started_at) }}</td>
            <td class="mono">{{ c.caller }}<span v-if="abroad(c.caller_country)" class="muted small" :title="`Страна по коду номера: ${c.caller_country}`"> · {{ c.caller_country }}</span><span v-if="c.suspicious" class="pill warn" title="Подозрительный номер">!</span></td>
            <td class="mono">{{ c.callee }}<span v-if="abroad(c.callee_country)" class="muted small" :title="`Страна по коду номера: ${c.callee_country}`"> · {{ c.callee_country }}</span><span v-if="c.answered_by && c.answered_by !== c.callee" class="muted small"> → {{ c.answered_by }}</span></td>
            <td>{{ DIR[c.direction] }}</td>
            <td><span :class="['pill', RESULT_TONE[c.disposition]]" :title="c.reason || undefined">{{ RESULT[c.disposition] }}</span></td>
            <td class="nowrap">{{ dur(c.billsec) }}</td>
            <td>
              <button title="Открывает или закрывает проигрыватель записи этого звонка" v-if="c.recording_id && can('recordings.listen')" class="mini" :aria-label="`Слушать запись звонка ${c.caller} → ${c.callee}`"
                @click="playing = playing === c.id ? null : c.id">{{ playing === c.id ? "Закрыть" : "Слушать" }}</button>
              <span v-else-if="c.recording_id" class="muted small">есть</span>
              <TranscribeButton v-if="c.recording_id && can('recordings.listen')" :id="c.recording_id" :status="c.transcript" @queued="c.transcript = 'queued'" @failed="(m) => (error = m)" />

              <span v-else class="muted">—</span>
            </td>
          </tr>
          <tr v-if="playing === c.id && c.recording_id" class="player">
            <td colspan="7">
              <audio controls autoplay preload="none" :src="`/api/recordings/${c.recording_id}/audio`"></audio>
              <a title="Сохраняет аудиофайл записи на компьютер" class="btn mini" :href="`/api/recordings/${c.recording_id}/audio?download=1`" download>Скачать</a>
            </td>
          </tr>
        </template>
        <tr v-if="!rows.length"><td colspan="7" class="muted">Звонков по этим условиям нет</td></tr>
      </tbody>
    </table>
  </section>
  <div class="pager muted small">
    Найдено: {{ total }} · показано {{ rows.length }}
    <button title="Предыдущая страница списка звонков" class="mini" :disabled="offset === 0" @click="offset -= limit">Назад</button>
    <button title="Следующая страница списка звонков" class="mini" :disabled="offset + limit >= total" @click="offset += limit">Дальше</button>
    <button title="Заново загружает список по текущим условиям" class="mini" @click="load">Обновить</button>
    <label class="per end">На странице <select title="Сколько звонков показывать на одной странице" v-model.number="limit"> <option v-for="n in [10, 20, 50, 100]" :key="n" :value="n">{{ n }}</option> </select></label>
  </div>
</template>

<script setup lang="ts">
import TranscribeButton from "../components/TranscribeButton.vue";
import { onMounted, reactive, ref, watch } from "vue";
import { api, type CallRow } from "../api";
import { can, formatTime } from "../session";

const limit = ref(20);
const DIR = { internal: "Внутренний", inbound: "Входящий", outbound: "Исходящий" } as const;
const dirs = [
  { id: "", title: "Все" }, { id: "inbound", title: "Входящие" },
  { id: "outbound", title: "Исходящие" }, { id: "internal", title: "Внутренние" },
];
const RESULT: Record<string, string> = {
  answered: "Отвечен", no_answer: "Пропущен", busy: "Занято", failed: "Сбой", rejected: "Отклонён", in_progress: "Идёт",
};
const RESULT_FILTER: Record<string, string> = { "": "Любой", ...RESULT };
const RESULT_TONE: Record<string, string> = {
  answered: "ok", no_answer: "warn", busy: "warn", failed: "bad", rejected: "bad", in_progress: "",
};

const f = reactive({ direction: "", from: "", to: "", q: "", disposition: "", rec: false });
const rows = ref<CallRow[]>([]);
const total = ref(0);
const offset = ref(0);
const error = ref("");
const playing = ref<number | null>(null);

function params(): string {
  const p = new URLSearchParams();
  if (f.direction) p.set("direction", f.direction);
  if (f.from) p.set("date_from", f.from);
  if (f.to) p.set("date_to", f.to);
  if (f.q.trim()) p.set("q", f.q.trim());
  if (f.disposition) p.set("disposition", f.disposition);
  if (f.rec) p.set("has_recording", "true");
  return p.toString();
}
// страну показываем только для номеров не из России
const abroad = (c?: string) => !!c && c !== "Россия";
const dur = (s: number) => (s < 60 ? `${s} с` : `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`);

async function load() {
  error.value = "";
  playing.value = null;
  try {
    const r = await api<{ total: number; items: CallRow[] }>(
      "GET", `/api/calls?${params()}&limit=${limit.value}&offset=${offset.value}`);
    rows.value = r.items;
    total.value = r.total;
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);
function search() {
  if (offset.value === 0) load();
  else offset.value = 0; // сработает watch(offset)
}
function reset() {
  Object.assign(f, { direction: "", from: "", to: "", q: "", disposition: "", rec: false });
  search();
}
watch(() => f.direction, search); // выбор типа звонка применяется сразу
watch(limit, search);
watch(offset, load);
</script>

<style scoped>
.btn { display: inline-flex; align-items: center; min-height: 44px; padding: 0 18px; border-radius: 8px;
  border: 1px solid var(--border); background: var(--surface); color: var(--text); text-decoration: none; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.pill.ok { color: var(--ok); }
.pill.warn { background: var(--warn-bg); color: var(--warn-fg); }
.pill.bad { color: var(--err); }
.check { display: flex; gap: 8px; align-items: center; min-height: 44px; }
.mini.on { background: var(--primary); color: var(--on-primary); border-color: var(--primary); }
.player td { background: var(--soft); }
.player audio { width: min(520px, 100%); vertical-align: middle; margin-right: 12px; }
.pager { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
</style>
