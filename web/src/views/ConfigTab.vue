<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="notice" role="status" class="ok-note">{{ notice }}</div>

  <section class="card panel" aria-label="Выгрузка конфигурации">
    <h2>Выгрузить конфигурацию</h2>
    <div class="muted">Один файл со всей настройкой станции: номера, группы, маршруты, очереди, меню, расписания, телефоны, антифрод, сценарии тревоги, получатели и общие настройки. Пользователи, звуки, журнал звонков и записи не входят. Файл зашифрован парольной фразой: без неё его не открыть.</div>
    <form class="setting-line" @submit.prevent="doExport">
      <span class="lbl">Парольная фраза<span class="muted hint">Не короче 8 знаков; запомните её — восстановить файл без неё нельзя</span></span>
      <input title="Парольная фраза, которой будет зашифрован файл конфигурации" v-model="phraseOut" type="password" autocomplete="new-password" required minlength="8" aria-label="Парольная фраза выгрузки" />
      <button title="Скачать файл конфигурации станции, зашифрованный парольной фразой" class="primary" :disabled="busy">Скачать файл</button>
    </form>
  </section>

  <section class="card panel" aria-label="Загрузка конфигурации">
    <h2>Загрузить конфигурацию</h2>
    <div class="muted">Загрузка заменяет настройку станции содержимым файла. Сначала показывается, что изменится; применяется после подтверждения. Сделайте копию (раздел «Копии») перед загрузкой.</div>
    <form class="setting-line" @submit.prevent="doPreview">
      <span class="lbl">Файл конфигурации<span class="muted hint">Файл .nodus, выгруженный этой кнопкой на другой или на этой станции</span></span>
      <input title="Выберите файл конфигурации, выгруженный из портала" type="file" accept=".nodus" required aria-label="Файл конфигурации" @change="onFile" />
      <input title="Парольная фраза, которой зашифрован файл" v-model="phraseIn" type="password" autocomplete="off" required aria-label="Парольная фраза файла" />
      <button title="Расшифровать файл и показать, что изменится, ничего не применяя" class="primary" :disabled="busy">Проверить файл</button>
    </form>
    <template v-if="plan">
      <table>
        <thead><tr><th>Раздел</th><th>Сейчас</th><th>В файле</th></tr></thead>
        <tbody>
          <tr v-for="s in plan.sections" :key="s.section">
            <td>{{ s.title }}</td><td class="mono">{{ s.current }}</td><td class="mono">{{ s.file }}</td>
          </tr>
        </tbody>
      </table>
      <div class="muted small">Файл выгружен: {{ plan.exported_at ? new Date(plan.exported_at).toLocaleString("ru-RU") : "—" }}</div>
      <ul class="warn"><li v-for="w in plan.warnings" :key="w">{{ w }}</li></ul>
      <div>
        <button title="Заменить настройку станции содержимым файла; действие нельзя отменить, кроме как из копии" class="primary danger" :disabled="busy" @click="doApply">Применить конфигурацию</button>
        <button title="Отказаться от загрузки, ничего не менять" @click="plan = null">Отмена</button>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { ref } from "vue";

interface Plan { exported_at: string | null; sections: { section: string; title: string; current: number; file: number }[]; warnings: string[] }
const error = ref("");
const notice = ref("");
const busy = ref(false);
const phraseOut = ref("");
const phraseIn = ref("");
const file = ref<File | null>(null);
const plan = ref<Plan | null>(null);

async function fail(res: Response) {
  let msg = `Ошибка ${res.status}`;
  try {
    const d = (await res.json()).detail;
    if (typeof d === "string") msg = d;
    else if (Array.isArray(d)) msg = d.map((x: { msg?: string }) => x.msg).join("; ");
  } catch { /* не JSON */ }
  throw new Error(msg);
}
async function guard(fn: () => Promise<void>) {
  error.value = ""; notice.value = ""; busy.value = true;
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
function onFile(ev: Event) {
  file.value = (ev.target as HTMLInputElement).files?.[0] ?? null;
  plan.value = null;
}
const doExport = () => guard(async () => {
  const res = await fetch("/api/config/export", {
    method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ passphrase: phraseOut.value }),
  });
  if (!res.ok) await fail(res);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `nodus-config-${new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "")}.nodus`;
  a.click();
  URL.revokeObjectURL(url);
  phraseOut.value = "";
  notice.value = "Файл конфигурации скачан";
});
async function send(confirm: boolean) {
  const res = await fetch(`/api/config/import?confirm=${confirm}`, {
    method: "POST", credentials: "same-origin",
    headers: { "X-Passphrase": encodeURIComponent(phraseIn.value), "Content-Type": "application/octet-stream" },
    body: file.value,
  });
  if (!res.ok) await fail(res);
  return res.json();
}
const doPreview = () => guard(async () => {
  if (!file.value) throw new Error("Выберите файл");
  plan.value = await send(false);
});
const doApply = () => guard(async () => {
  await send(true);
  plan.value = null;
  phraseIn.value = "";
  notice.value = "Конфигурация загружена; обновите страницу, чтобы увидеть новые данные";
});
</script>

<style scoped>
.warn { margin: 0; padding-left: 20px; color: var(--muted); }
</style>
