<template>
  <header class="head">
    <div>
      <h1>Записи разговоров</h1>
      <div class="muted sub">Все записи одним списком · слушать и скачивать можно здесь же · настройки хранения и записи доступны ниже</div>
    </div>
  </header>
  <SectionSettings section="rec" title="Запись и хранение" />
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <section class="card filters">
    <div class="row">
      <label class="field">С даты<input title="Начало периода; если пусто, дата не ограничивается" v-model="f.from" type="date" /></label>
      <label class="field">По дату<input title="Конец периода включительно; если пусто, дата не ограничивается" v-model="f.to" type="date" /></label>
      <label class="field">Номер<input title="Часть номера звонящего или вызываемого, например 1001" v-model="f.q" class="mono" placeholder="часть номера" @keydown.enter="search" /></label>
      <label class="field">Добавочный<input title="Точный номер добавочного, который участвовал в разговоре" v-model="f.extension" class="mono" placeholder="например 1001" @keydown.enter="search" /></label>
      <label class="field">Длительность от
        <select title="Показывать только разговоры не короче выбранной длительности" v-model.number="f.min">
          <option v-for="o in MIN" :key="o[0]" :value="o[0]">{{ o[1] }}</option>
        </select>
      </label>
      <label class="field">Тип звонка
        <select title="Отбор по типу звонка: внутренний, входящий, исходящий" v-model="f.direction">
          <option v-for="(t, k) in DIR_FILTER" :key="k" :value="k">{{ t }}</option>
        </select>
      </label>
      <button title="Применить условия: показать записи по выбранным датам, номеру и длительности" class="primary" @click="search">Найти</button>
      <button title="Очистить все условия и показать записи за всё время" @click="reset">Сбросить</button>
    </div>
  </section>

  <section class="card scroll">
    <table>
      <thead><tr><th>Время</th><th>Откуда</th><th>Куда</th><th>Тип</th><th>Длит.</th><th>Запись</th></tr></thead>
      <tbody>
        <template v-for="c in rows" :key="c.id">
          <tr>
            <td class="nowrap">{{ formatTime(c.started_at) }}</td>
            <td class="mono">{{ c.caller }}<span v-if="abroad(c.caller_country)" class="muted small" :title="`Страна по коду номера: ${c.caller_country}`"> · {{ c.caller_country }}</span></td>
            <td class="mono">{{ c.callee }}<span v-if="abroad(c.callee_country)" class="muted small" :title="`Страна по коду номера: ${c.callee_country}`"> · {{ c.callee_country }}</span><span v-if="c.answered_by && c.answered_by !== c.callee" class="muted small"> → {{ c.answered_by }}</span></td>
            <td>{{ DIR[c.direction] }}</td>
            <td class="nowrap">{{ dur(c.billsec) }}</td>
            <td class="actions">
              <button title="Открывает или закрывает проигрыватель этой записи" class="mini" :aria-label="`Слушать запись звонка ${c.caller} → ${c.callee}`"
                @click="playing = playing === c.id ? null : c.id">{{ playing === c.id ? "Закрыть" : "Слушать" }}</button>
              <TranscribeButton v-if="c.recording_id && can('recordings.listen')" :id="c.recording_id" :status="c.transcript" @queued="c.transcript = 'queued'" @failed="(m) => (error = m)" />
              <button v-if="can('recordings.delete') && c.recording_id" title="Удаляет файл этой записи без возможности восстановления; звонок в журнале останется" class="mini danger" :aria-label="`Удалить запись звонка ${c.caller} → ${c.callee}`" @click="remove(c)">Удалить</button>
            </td>
          </tr>
          <tr v-if="playing === c.id && c.recording_id" class="player">
            <td colspan="6">
              <audio controls autoplay preload="none" :src="`/api/recordings/${c.recording_id}/audio`"></audio>
              <a title="Сохраняет аудиофайл записи на компьютер" class="btn mini" :href="`/api/recordings/${c.recording_id}/audio?download=1`" download>Скачать</a>
            </td>
          </tr>
        </template>
        <tr v-if="!rows.length"><td colspan="6" class="muted">Записей по этим условиям нет</td></tr>
      </tbody>
    </table>
  </section>
  <div class="pager muted small">
    Найдено: {{ total }} · показано {{ rows.length }}
    <button title="Предыдущая страница списка записей" class="mini" :disabled="offset === 0" @click="offset -= limit">Назад</button>
    <button title="Следующая страница списка записей" class="mini" :disabled="offset + limit >= total" @click="offset += limit">Дальше</button>
    <button title="Заново загружает список по текущим условиям" class="mini" @click="load">Обновить</button>
    <label class="per end">На странице <select title="Сколько записей показывать на одной странице" v-model.number="limit"> <option v-for="n in [10, 20, 50, 100]" :key="n" :value="n">{{ n }}</option> </select></label>
  </div>
</template>

<script setup lang="ts">
import SectionSettings from "../components/SectionSettings.vue";
import TranscribeButton from "../components/TranscribeButton.vue";
import { onMounted, reactive, ref, watch } from "vue";
import { api, type CallRow } from "../api";
import { can, formatTime } from "../session";

const limit = ref(20);
async function remove(c: CallRow) {
  if (!c.recording_id || !confirm(`Удалить запись звонка ${c.caller} → ${c.callee}? Восстановить её будет нельзя.`)) return;
  try {
    await api("DELETE", `/api/recordings/${c.recording_id}`);
    playing.value = null;
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
const DIR: Record<string, string> = { internal: "Внутренний", inbound: "Входящий", outbound: "Исходящий" };
const DIR_FILTER: Record<string, string> = { "": "Любой", ...DIR };
const MIN: [number, string][] = [[0, "любая"], [10, "10 секунд"], [30, "30 секунд"], [60, "1 минута"], [300, "5 минут"]];

const f = reactive({ from: "", to: "", q: "", extension: "", min: 0, direction: "" });
const rows = ref<CallRow[]>([]);
const total = ref(0);
const offset = ref(0);
const error = ref("");
const playing = ref<number | null>(null);

function params(): string {
  const p = new URLSearchParams();
  if (f.from) p.set("date_from", f.from);
  if (f.to) p.set("date_to", f.to);
  if (f.q.trim()) p.set("q", f.q.trim());
  if (f.extension.trim()) p.set("extension", f.extension.trim());
  if (f.min) p.set("min_seconds", String(f.min));
  if (f.direction) p.set("direction", f.direction);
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
      "GET", `/api/recordings?${params()}&limit=${limit.value}&offset=${offset.value}`);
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
  Object.assign(f, { from: "", to: "", q: "", extension: "", min: 0, direction: "" });
  search();
}
watch(limit, search);
watch(offset, load);
</script>

<style scoped>
.player td { background: var(--soft); }
.player audio { width: min(520px, 100%); vertical-align: middle; margin-right: 12px; }
.pager { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
