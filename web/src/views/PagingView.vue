<template>
  <header class="head">
    <div>
      <h1>Оповещение</h1>
      <div class="muted sub">Голосовое сообщение на выбранные телефоны</div>
    </div>
  </header>
  <SectionSettings section="page" title="Оповещение" />
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <section class="card step">
    <h2>1. Кому</h2>
    <div v-if="mode === 'multicast'" class="muted">
      Групповая рассылка идёт на адрес {{ aud?.multicast }}: сообщение услышат все телефоны, настроенные на него.
    </div>
    <div v-else class="chips" role="group" aria-label="Адресаты">
      <button title="Оповестить все телефоны сразу" type="button" :class="['chip', { on: allPhones }]" :aria-pressed="allPhones" @click="allPhones = true; picked = []">
        Все номера · {{ aud?.all.online ?? 0 }} на связи из {{ aud?.all.total ?? 0 }}
      </button>
      <button :title="`Добавить или убрать группу «${g.name}» из адресатов`" v-for="g in aud?.groups ?? []" :key="g.id" type="button"
        :class="['chip', { on: !allPhones && picked.includes(g.id) }]" :aria-pressed="!allPhones && picked.includes(g.id)"
        @click="toggle(g.id)">Группа «{{ g.name }}» · {{ g.online }} из {{ g.total }}</button>
    </div>
  </section>

  <section class="card step">
    <h2>2. Сообщение</h2>
    <label class="field">Голосовой файл из библиотеки
      <select title="Запись из библиотеки, которая прозвучит на телефонах" v-model.number="soundId">
        <option :value="0">Выберите сообщение</option>
        <option v-for="s in sounds" :key="s.id" :value="s.id">{{ s.name }} · {{ (s.duration_ms / 1000).toFixed(0) }} с</option>
      </select>
    </label>
    <audio v-if="soundId" controls preload="none" :src="`/api/sounds/${soundId}/audio`" aria-label="Прослушать сообщение"></audio>
    <div v-if="!sounds.length" class="muted">Файлов нет: загрузите запись в разделе «Звуки» → «Файлы».</div>
  </section>

  <section class="card step">
    <h2>3. Способ доставки</h2>
    <label class="radio"><input title="Один поток на все телефоны, настроенные на групповой адрес" v-model="mode" type="radio" value="multicast" :disabled="!aud?.multicast" />
      <span><b>Групповая рассылка (multicast)</b><br /><span class="muted">Один поток на всех телефонов сразу, за секунды и без нагрузки на каналы.
        {{ aud?.multicast ? "" : "Адрес не задан: Работа → Оповещение → Настройки." }}</span></span></label>
    <label class="radio"><input title="Каждый телефон вызывается отдельно в пределах пула оповещения" v-model="mode" type="radio" value="sip" />
      <span><b>Вызовы пачками (SIP)</b><br /><span class="muted">Вызов каждого телефона в пределах пула оповещения. Для телефонов без multicast.</span></span></label>
  </section>

  <div class="bar">
    <button title="Запускает оповещение: выбранное сообщение услышат все адресаты" class="primary" :disabled="busy || !soundId || (mode === 'sip' && !allPhones && !picked.length)" @click="start">Начать оповещение</button>
  </div>

  <h2>Запуски</h2>
  <section class="card scroll">
    <table>
      <thead><tr><th>Когда</th><th>Сообщение</th><th>Способ</th><th>Состояние</th><th>Итог</th><th></th></tr></thead>
      <tbody>
        <tr v-for="j in jobs" :key="j.id">
          <td>{{ when(j.created_at) }}</td>
          <td>{{ j.sound }}</td>
          <td>{{ j.mode === "multicast" ? "Multicast" : "SIP" }}</td>
          <td>{{ STATUS[j.status] }}<span v-if="j.error" class="muted"> · {{ j.error }}</span></td>
          <td>
            <template v-if="j.mode === 'sip'">Дозвонились: {{ j.answered }} из {{ j.total }}<span v-if="j.busy + j.no_answer + j.failed" class="muted"> (занято {{ j.busy }}, не ответили {{ j.no_answer }}, ошибок {{ j.failed }})</span></template>
            <template v-else>Адресатов на связи: {{ j.total }}</template>
          </td>
          <td><button title="Останавливает оповещение, не дожидаясь завершения" v-if="j.status === 'queued' || j.status === 'running'" class="mini danger" @click="cancel(j)">Остановить</button></td>
        </tr>
        <tr v-if="!jobs.length"><td colspan="6" class="muted">Запусков пока не было</td></tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import SectionSettings from "../components/SectionSettings.vue";
import { whenFull as when } from "../format";
import { onMounted, onUnmounted, ref } from "vue";
import { api, type PageJobRow, type PagingAudience, type SoundRow } from "../api";

const STATUS = { queued: "В очереди", running: "Идёт", done: "Завершено", cancelled: "Остановлено", failed: "Ошибка" };
const aud = ref<PagingAudience | null>(null);
const sounds = ref<SoundRow[]>([]);
const jobs = ref<PageJobRow[]>([]);
const allPhones = ref(true);
const picked = ref<number[]>([]);
const soundId = ref(0);
const mode = ref<"sip" | "multicast">("sip");
const error = ref("");
const busy = ref(false);
let timer: number | undefined;

function toggle(id: number) {
  allPhones.value = false;
  picked.value = picked.value.includes(id) ? picked.value.filter((x) => x !== id) : [...picked.value, id];
  if (!picked.value.length) allPhones.value = true;
}
async function loadJobs() {
  try {
    jobs.value = await api<PageJobRow[]>("GET", "/api/paging/jobs");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
async function load() {
  try {
    [aud.value, sounds.value] = await Promise.all([
      api<PagingAudience>("GET", "/api/paging/audience"),
      api<SoundRow[]>("GET", "/api/sounds"),
    ]);
    if (aud.value.multicast) mode.value = "multicast";
  } catch (e) {
    error.value = (e as Error).message;
  }
  await loadJobs();
}
onMounted(() => { load(); timer = window.setInterval(loadJobs, 3000); });
onUnmounted(() => window.clearInterval(timer));

async function start() {
  error.value = "";
  const n = mode.value === "multicast" ? "всем телефонам группы рассылки" : allPhones.value ? "всем телефонам на связи" : "выбранным группам";
  if (!confirm(`Начать оповещение ${n}?`)) return;
  busy.value = true;
  try {
    await api("POST", "/api/paging", {
      sound_id: soundId.value, mode: mode.value,
      group_ids: mode.value === "sip" && !allPhones.value ? picked.value : null,
    });
    await loadJobs();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function cancel(j: PageJobRow) {
  try {
    await api("POST", `/api/paging/jobs/${j.id}/cancel`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await loadJobs();
}
</script>

<style scoped>
.step { padding: 16px; margin-bottom: 12px; display: flex; flex-direction: column; gap: 10px; }
.step h2 { margin: 0; font-size: 15px; }
.chips { display: flex; flex-wrap: wrap; gap: 8px; }
.chip { padding: 8px 12px; border: 1px solid var(--border, #d6e3e5); border-radius: 18px; background: transparent; cursor: pointer; color: inherit; }
.chip.on { background: var(--primary, #1f7380); color: var(--on-primary, #fff); border-color: var(--primary, #1f7380); }
.bar { margin: 12px 0 20px; }
</style>
