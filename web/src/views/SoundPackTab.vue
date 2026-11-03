<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="note" role="status" class="ok-note">{{ note }}</div>
  <section class="card panel" aria-label="Русские подсказки">
    <h2>Русские голосовые подсказки</h2>
    <div class="muted">Стандартные фразы Asterisk (цифры, голосовая почта, конференции, очередь). Пока пакет не включён, станция использует встроенные подсказки. Пакет в состав станции не входит: его скачивают один раз и загружают сюда.</div>
    <dl v-if="st" class="facts">
      <div><dt>Состояние</dt><dd>{{ st.installed ? `Загружен: файлов ${st.files}, ${mb(st.size_bytes)} МБ` : "Не загружен" }}</dd></div>
      <div><dt>Подсказки станции</dt><dd>{{ st.active ? "Русский пакет включён" : "Встроенные" }}</dd></div>
      <div v-if="st.installed && !st.linked"><dt>Подключение</dt><dd>Ссылка для Asterisk появится после следующего обновления станции</dd></div>
    </dl>
    <label class="up">Архив пакета (tar.gz)
      <input title="Файл asterisk-core-sounds-ru-wav-current.tar.gz, скачанный по инструкции ниже" ref="file" type="file" accept=".gz,.tgz,application/gzip" />
    </label>
    <div class="bar">
      <button title="Загрузить выбранный архив и заменить им прежний пакет" class="primary" :disabled="busy" @click="upload">Загрузить пакет</button>
      <button v-if="st && st.installed && !st.active" title="Включить русские подсказки для всех вызовов станции" :disabled="busy" @click="setLang('ru')">Включить русский</button>
      <button v-if="st && st.active" title="Вернуть встроенные подсказки Asterisk" :disabled="busy" @click="setLang('')">Вернуть встроенные</button>
      <button v-if="st && st.installed && !st.active" title="Удалить загруженный пакет со станции" class="danger" :disabled="busy" @click="remove">Удалить пакет</button>
    </div>
    <div v-if="busy" class="muted" role="status">Идёт загрузка и распаковка, это может занять около минуты…</div>
  </section>

  <section class="card panel" aria-label="Где взять пакет">
    <h2>Где скачать пакет</h2>
    <ol class="steps">
      <li>На своём компьютере откройте страницу <span class="mono">downloads.asterisk.org/pub/telephony/sounds/</span> (официальный сайт Asterisk).</li>
      <li>Скачайте архив русских звуков в формате WAV: <span class="mono">asterisk-core-sounds-ru-wav-current.tar.gz</span>. Если такого имени нет, выберите в списке файл с «core-sounds-ru» и «wav» в названии.</li>
      <li>Загрузите скачанный файл кнопкой «Загрузить пакет» выше и нажмите «Включить русский».</li>
    </ol>
    <div class="muted">Лицензия пакета CC BY-SA 3.0: файлы LICENSE и CREDITS из архива сохраняются вместе со звуками. Размер архива порядка десятков мегабайт. Включённый язык действует с ближайшего нового звонка. Приветствия компании и меню IVR записываются отдельно на вкладке «Файлы».</div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api } from "../api";

interface Pack {
  lang: string; installed: boolean; files: number; size_bytes: number; linked: boolean;
  active: boolean; license: boolean; ffmpeg: boolean;
}
const st = ref<Pack | null>(null);
const file = ref<HTMLInputElement | null>(null);
const error = ref("");
const note = ref("");
const busy = ref(false);
const mb = (n: number) => (n / 1048576).toFixed(1);

async function load() {
  try {
    st.value = await api<Pack>("GET", "/api/sound-pack");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

async function upload() {
  error.value = note.value = "";
  const f = file.value?.files?.[0];
  if (!f) {
    error.value = "Выберите архив пакета";
    return;
  }
  busy.value = true;
  try {
    const res = await fetch("/api/sound-pack", {
      method: "POST", credentials: "same-origin", body: f,
      headers: { "Content-Type": "application/gzip" },
    });
    if (!res.ok) {
      const d = (await res.json().catch(() => ({}))).detail;
      throw new Error(typeof d === "string" ? d : `Ошибка ${res.status}`);
    }
    st.value = await res.json();
    if (file.value) file.value.value = "";
    note.value = "Пакет загружен. Чтобы станция заговорила по-русски, нажмите «Включить русский»";
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function setLang(language: string) {
  await run(async () => {
    st.value = await api<Pack>("PUT", "/api/sound-language", { language });
    note.value = language ? "Русские подсказки включены" : "Включены встроенные подсказки";
  });
}
async function remove() {
  if (!confirm("Удалить загруженный пакет русских подсказок?")) return;
  await run(async () => {
    st.value = await api<Pack>("DELETE", "/api/sound-pack");
    note.value = "Пакет удалён";
  });
}
async function run(fn: () => Promise<void>) {
  error.value = note.value = "";
  busy.value = true;
  try {
    await fn();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.up { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.facts { display: grid; gap: 6px; margin: 0; }
.facts > div { display: flex; gap: 12px; }
.facts dt { color: var(--muted); min-width: 160px; }
.facts dd { margin: 0; }
.steps { margin: 0; padding-left: 20px; display: flex; flex-direction: column; gap: 6px; }
</style>
