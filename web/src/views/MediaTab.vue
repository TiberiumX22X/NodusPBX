<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="loaded && !sounds.length" role="status" class="ok-note">
    <b>Своих файлов пока нет.</b> Музыке на удержании нужны свои записи с вкладки «Файлы». Для системных сообщений можно выбрать и звук языкового пакета.
    <button title="Перейти на вкладку «Файлы», чтобы загрузить запись" class="mini" @click="emit('goto', 'files')">Загрузить файл</button>
  </div>
  <section class="card panel" aria-label="Музыка на удержании">
    <h2>Музыка на удержании</h2>
    <div class="muted">Играет, когда абонент ставит звонок на удержание и пока звонящий ждёт в очереди. Это ваши файлы с вкладки «Файлы» или звуки из языкового пакета; играют по кругу: сначала свои файлы, затем звуки пакета. Если список пуст, на удержании тишина.</div>
    <ol class="list">
      <li v-for="(id, i) in track" :key="id" class="item">
        <span class="strong">{{ nameOf(id) }}</span>
        <span class="acts">
          <button :title="`${nameOf(id)}: поднять файл выше — он заиграет раньше`" class="mini" :disabled="i === 0" :aria-label="`Выше: ${nameOf(id)}`" @click="move(i, -1)">↑</button>
          <button :title="`${nameOf(id)}: опустить файл ниже — он заиграет позже`" class="mini" :disabled="i === track.length - 1" :aria-label="`Ниже: ${nameOf(id)}`" @click="move(i, 1)">↓</button>
          <button :title="`${nameOf(id)}: убрать файл из музыки на удержании`" class="mini danger" :aria-label="`Убрать: ${nameOf(id)}`" @click="track.splice(i, 1)">Убрать</button>
        </span>
      </li>
      <li v-if="!track.length" class="muted">Список пуст</li>
    </ol>
    <label class="setting-line">
      <span class="lbl">Добавить в список</span>
      <select title="Выберите свой файл или звук языкового пакета, который нужно добавить в плейлист удержания" v-model="toAdd" :disabled="!freeSounds.length && !freePack.length" aria-label="Добавить файл в музыку на удержании" @change="add">
        <option value="">{{ !sounds.length && !pack.wav.length ? "Нет файлов: загрузите на вкладке «Файлы»" : freeSounds.length || freePack.length ? "Выберите звук" : "Все звуки уже в списке" }}</option>
        <optgroup v-if="freeSounds.length" label="Мои файлы">
          <option v-for="s in freeSounds" :key="s.id" :value="`own:${s.id}`">{{ s.name }} · {{ (s.duration_ms / 1000).toFixed(0) }} с</option>
        </optgroup>
        <optgroup v-if="freePack.length" label="Языковой пакет">
          <option v-for="n in freePack" :key="n" :value="`pack:${n}`">{{ n }}{{ pack.suggestMoh.includes(n) ? " — рекомендуется" : "" }}</option>
        </optgroup>
      </select>
    </label>
    <div v-if="mohSuggested" role="note" class="muted small">Список был пуст: подставлен подходящий звук языкового пакета. Проверьте его на слух ниже и нажмите «Сохранить музыку». Это фраза ожидания, не музыка: для музыки загрузите свои файлы.</div>
    <div v-if="mohNote" role="status" class="ok-note">{{ mohNote }}</div>
    <div><button title="Сохранить список музыки на удержании" class="primary" :disabled="busy" @click="saveMoh">Сохранить музыку</button></div>
  </section>

  <section v-if="!hideMessages" class="card panel" aria-label="Системные сообщения">
    <h2>Системные сообщения</h2>
    <div class="muted">Что слышит свой абонент вместо стандартного сигнала. Если файл не выбран, остаётся обычный сигнал. Сообщение «занято» слышат и внешние звонящие; «неверный номер» и «ошибка набора» только свои абоненты.</div>
    <label v-for="m in MESSAGES" :key="m.key" class="setting-line">
      <span class="lbl">{{ m.label }}<span class="muted hint">{{ m.hint }}</span></span>
      <select :title="`${m.label}: звук, который услышит абонент вместо стандартного сигнала`" v-model="sel[m.key]" :aria-label="m.label">
        <option value="">Стандартный сигнал</option>
        <optgroup v-if="sounds.length" label="Мои файлы">
          <option v-for="s in sounds" :key="s.id" :value="`own:${s.id}`">{{ s.name }}</option>
        </optgroup>
        <optgroup v-if="pack.names.length" label="Языковой пакет">
          <option v-for="n in pack.names" :key="n" :value="`pack:${n}`">{{ n }}{{ pack.suggest[m.key] === n ? " — рекомендуется" : "" }}</option>
        </optgroup>
      </select>
    </label>
    <div v-if="!pack.names.length" class="muted small">Языковой пакет не загружен: его загружают на вкладке «Языковой пакет», тогда здесь появятся его звуки.</div>
    <div v-if="suggested" role="note" class="muted small">Для пустых сообщений подставлены подходящие звуки языкового пакета. Проверьте их на слух ниже и нажмите «Сохранить сообщения».</div>
    <div v-if="msgNote" role="status" class="ok-note">{{ msgNote }}</div>
    <div><button title="Сохранить выбранные системные сообщения" class="primary" :disabled="busy" @click="saveMsg">Сохранить сообщения</button></div>
  </section>

  <section class="card panel" aria-label="Проверка звука">
    <h2>Проверить звук</h2>
    <div class="muted">Станция позвонит на выбранный добавочный и проиграет звук, чтобы убедиться, что выбран именно тот. Телефон может ответить сам.</div>
    <label class="setting-line">
      <span class="lbl">Звук</span>
      <select title="Какой звук проиграть: выбранный для сообщения, свой файл или звук языкового пакета" v-model="testSound" aria-label="Звук для проверки">
        <option value="">Выберите звук</option>
        <optgroup label="Выбрано для сообщений">
          <option v-for="m in MESSAGES" :key="m.key" :value="sel[m.key]" :disabled="!sel[m.key]">{{ m.label }}{{ sel[m.key] ? "" : " — стандартный сигнал" }}</option>
        </optgroup>
        <optgroup v-if="sounds.length" label="Мои файлы">
          <option v-for="s in sounds" :key="s.id" :value="`own:${s.id}`">{{ s.name }}</option>
        </optgroup>
        <optgroup v-if="pack.names.length" label="Языковой пакет">
          <option v-for="n in pack.names" :key="n" :value="`pack:${n}`">{{ n }}</option>
        </optgroup>
      </select>
    </label>
    <label class="setting-line">
      <span class="lbl">Позвонить на добавочный</span>
      <select title="На какой добавочный позвонить; он должен быть включён и зарегистрирован" v-model="testExt" aria-label="Добавочный для проверки">
        <option value="">Выберите добавочный</option>
        <option v-for="e in exts" :key="e.id" :value="e.number">{{ e.number }}{{ e.name ? " · " + e.name : "" }}</option>
      </select>
    </label>
    <div v-if="testNote" role="status" class="ok-note">{{ testNote }}</div>
    <div class="bar">
      <button title="Позвонить на выбранный добавочный и проиграть выбранный звук" class="primary" :disabled="busy || !testSound || !testExt" @click="runTest">Позвонить и проиграть</button>
      <button v-if="testSound.startsWith('pack:')" title="Прослушать звук прямо в браузере, без звонка" type="button" @click="listen">Прослушать здесь</button>
    </div>
  </section>
</template>

<script setup lang="ts">
defineProps<{hideMessages?:boolean}>();
import { computed, onMounted, reactive, ref } from "vue";
import { api, type SoundRow } from "../api";

const MESSAGES = [
  { key: "invalid_number", label: "Неверный номер", hint: "Набрали номер, которого нет или на который нет маршрута" },
  { key: "busy", label: "Номер занят", hint: "Все, кому звонили, заняты" },
  { key: "error", label: "Ошибка набора", hint: "Набор запрещён правами или звонок не удалось выполнить" },
] as const;

const emit = defineEmits<{ goto: [string] }>();
const loaded = ref(false);
const sounds = ref<SoundRow[]>([]);
const track = ref<string[]>([]);
const mohSuggested = ref(false);
const sel = reactive<Record<string, string>>({ invalid_number: "", busy: "", error: "" });
const pack = reactive<{ names: string[]; wav: string[]; suggest: Record<string, string>; suggestMoh: string[] }>({ names: [], wav: [], suggest: {}, suggestMoh: [] });
const exts = ref<{ id: number; number: string; name: string }[]>([]);
const suggested = ref(false);
const testSound = ref("");
const testExt = ref("");
const testNote = ref("");
const toAdd = ref("");
const error = ref("");
const mohNote = ref("");
const msgNote = ref("");
const busy = ref(false);

const freeSounds = computed(() => sounds.value.filter((s) => !track.value.includes(`own:${s.id}`)));
const freePack = computed(() => pack.wav.filter((n) => !track.value.includes(`pack:${n}`)));
const nameOf = (id: string) => (id.startsWith("pack:") ? `${id.slice(5)} (языковой пакет)` : sounds.value.find((s) => `own:${s.id}` === id)?.name ?? `файл ${id.slice(4)}`);

async function load() {
  error.value = "";
  try {
    const [s, m, mm, pk, ex] = await Promise.all([
      api<SoundRow[]>("GET", "/api/sounds"),
      api<{ sound_ids: number[]; pack_tracks: string[] }>("GET", "/api/moh"),
      api<Record<string, number>>("GET", "/api/system-messages"),
      api<{ names: string[]; wav_names: string[]; suggest_moh: string[]; suggest: Record<string, string>; chosen: Record<string, string> }>("GET", "/api/sound-pack/sounds"),
      api<{ id: number; number: string; name: string }[]>("GET", "/api/extensions"),
    ]);
    sounds.value = s;
    track.value = [...m.sound_ids.map((i) => `own:${i}`), ...(m.pack_tracks ?? []).map((n) => `pack:${n}`)];
    pack.wav = pk.wav_names ?? [];
    pack.suggestMoh = pk.suggest_moh ?? [];
    mohSuggested.value = false;
    if (!track.value.length && pack.suggestMoh.length) { track.value = [`pack:${pack.suggestMoh[0]}`]; mohSuggested.value = true; }
    pack.names = pk.names;
    pack.suggest = pk.suggest;
    exts.value = ex;
    suggested.value = false;
    for (const m2 of MESSAGES) {
      const k = m2.key;
      if (mm[k]) sel[k] = `own:${mm[k]}`;
      else if (pk.chosen[k]) sel[k] = `pack:${pk.chosen[k]}`;
      else if (pk.suggest[k]) { sel[k] = `pack:${pk.suggest[k]}`; suggested.value = true; }
      else sel[k] = "";
    }
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loaded.value = true;
  }
}
onMounted(load);

function add() {
  if (toAdd.value) track.value.push(toAdd.value);
  toAdd.value = "";
}

function move(i: number, d: number) {
  const j = i + d;
  [track.value[i], track.value[j]] = [track.value[j], track.value[i]];
}

async function saveMoh() {
  error.value = "";
  mohNote.value = "";
  busy.value = true;
  try {
    const r = await api<{ reloaded: boolean }>("PUT", "/api/moh", {
      sound_ids: track.value.filter((t) => t.startsWith("own:")).map((t) => Number(t.slice(4))),
      pack_tracks: track.value.filter((t) => t.startsWith("pack:")).map((t) => t.slice(5)),
    });
    mohNote.value = r.reloaded
      ? "Сохранено, Asterisk перечитал музыку"
      : "Сохранено, но Asterisk недоступен: музыка обновится после его перезапуска";
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

async function saveMsg() {
  error.value = "";
  msgNote.value = "";
  busy.value = true;
  try {
    const own: Record<string, number> = {};
    const packs: Record<string, string> = {};
    for (const m of MESSAGES) {
      const v = sel[m.key];
      own[m.key] = v.startsWith("own:") ? Number(v.slice(4)) : 0;
      packs[m.key] = v.startsWith("pack:") ? v.slice(5) : "";
    }
    await api("PUT", "/api/system-messages", own);
    await api("PUT", "/api/system-messages/pack", packs);
    suggested.value = false;
    msgNote.value = "Сообщения сохранены";
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

async function runTest() {
  error.value = "";
  testNote.value = "";
  busy.value = true;
  try {
    const v = testSound.value;
    const body = v.startsWith("own:") ? { number: testExt.value, sound_id: Number(v.slice(4)) } : { number: testExt.value, pack: v.slice(5) };
    const r = await api<{ status: string }>("POST", "/api/sound-test", body);
    testNote.value = r.status;
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

function listen() {
  void new Audio(`/api/sound-pack/audio?name=${encodeURIComponent(testSound.value.slice(5))}`).play();
}
</script>

<style scoped>
.list { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 6px; }
.item { display: flex; justify-content: space-between; gap: 12px; align-items: center; padding: 8px 12px;
  border: 1px solid var(--border); border-radius: 8px; }
.acts { display: flex; gap: 6px; }
</style>
