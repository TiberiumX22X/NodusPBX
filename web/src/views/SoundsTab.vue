<template>
  <div class="bar">
    <label class="up">Название
      <input title="Название файла для выбора в меню, до 128 знаков" v-model="name" maxlength="128" placeholder="Например, Приветствие" />
    </label>
    <label class="up">{{ ffmpeg ? "Файл (wav, mp3, ogg, m4a)" : "Файл (wav, 8000 Гц, 16 бит, моно)" }}
      <input :title="ffmpeg ? 'Звуковой файл; станция сама приведёт его к нужному виду' : 'Файл WAV, 8000 Гц, 16 бит, моно'" ref="file" type="file" :accept="ffmpeg ? 'audio/*,.wav,.mp3,.ogg,.m4a' : '.wav,audio/wav'" />
    </label>
    <button title="Загрузить выбранный файл на станцию" class="primary" :disabled="busy" @click="upload">Загрузить</button>
  </div>
  <div v-if="ffmpeg" class="muted hint">Формат не важен: станция сама приведёт запись к телефонному виду (8 кГц, моно).</div>
  <div v-else class="muted hint">На станции нет программы преобразования звука, поэтому нужен готовый wav: 8000 Гц, 16 бит, моно.</div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>Название</th><th>Длительность</th><th>Размер</th><th>Используется</th><th>Прослушать</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="s in rows" :key="s.id">
          <td class="strong">{{ s.name }}</td>
          <td>{{ (s.duration_ms / 1000).toFixed(1) }} с</td>
          <td>{{ Math.round(s.size_bytes / 1024) }} КБ</td>
          <td>{{ s.used_by || "—" }}</td>
          <td><audio controls preload="none" :src="`/api/sounds/${s.id}/audio`" :aria-label="`Прослушать: ${s.name}`"></audio></td>
          <td><button title="Удалить файл; меню, где он используется, останутся без него" class="mini danger" @click="remove(s)">Удалить</button></td>
        </tr>
        <tr v-if="!rows.length"><td colspan="6" class="muted">Файлов нет</td></tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, type SoundRow } from "../api";

const rows = ref<SoundRow[]>([]);
const name = ref("");
const file = ref<HTMLInputElement | null>(null);
const error = ref("");
const busy = ref(false);

const ffmpeg = ref(false);

async function load() {
  try {
    ffmpeg.value = (await api<{ ffmpeg: boolean }>("GET", "/api/sound-pack")).ffmpeg;
    rows.value = await api<SoundRow[]>("GET", "/api/sounds");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

async function upload() {
  error.value = "";
  const f = file.value?.files?.[0];
  if (!f || !name.value.trim()) {
    error.value = "Укажите название и выберите файл";
    return;
  }
  busy.value = true;
  try {
    const res = await fetch(`/api/sounds?name=${encodeURIComponent(name.value.trim())}`, {
      method: "POST", credentials: "same-origin", body: await f.arrayBuffer(),
      headers: { "Content-Type": "application/octet-stream" },
    });
    if (!res.ok) {
      const d = (await res.json().catch(() => ({}))).detail;
      throw new Error(typeof d === "string" ? d : `Ошибка ${res.status}`);
    }
    name.value = "";
    if (file.value) file.value.value = "";
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function remove(s: SoundRow) {
  if (!confirm(`Удалить файл «${s.name}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/sounds/${s.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
</script>

<style scoped>
.strong { font-weight: 500; }
.bar { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; }
.up { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.hint { margin: 8px 0; }
</style>
