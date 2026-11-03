<template>
  <SettingsForm :fields="ONEC_FIELDS" :lead="ONEC_LEAD" save-title="Сохранить настройки подключения к 1С" />
  <section class="card panel ldap">
    <form class="setting-line" @submit.prevent="savePassword">
      <span class="lbl">Пароль пользователя 1С<span class="muted hint">{{ hasPassword ? "Пароль задан; введите новый, чтобы заменить" : "Пароль ещё не задан" }}</span></span>
      <span class="inline">
        <input title="Пароль пользователя 1С ; хранится зашифрованным" v-model="password" type="password" autocomplete="new-password" aria-label="Пароль пользователя 1С" />
        <button title="Сохранить пароль пользователя 1С" :disabled="!password">Сохранить пароль</button>
      </span>
    </form>
    <div class="bar left">
      <button title="Соединиться с 1С и сосчитать записи, ничего не меняя" :disabled="busy" @click="run('test')">Проверить подключение</button>
      <button title="Показать, сколько записей будет добавлено и обновлено, ничего не меняя" :disabled="busy" @click="run('preview')">Предпросмотр</button>
      <button title="Загрузить сотрудников из 1С в справочник" class="primary" :disabled="busy" @click="run('import')">Обновить справочник</button>
    </div>
    <div class="bar left">
      <button title="Выбрать файл CSV, выгруженный из 1С: столбцы ФИО, Должность, Подразделение, Телефон, Почта, Дата увольнения" :disabled="busy" @click="picker?.click()">Загрузить файл из 1С</button>
      <input title="Файл CSV с сотрудниками из 1С" ref="picker" type="file" accept=".csv,text/csv" hidden @change="fromFile" />
    </div>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="msg" class="ok-note" role="status">{{ msg }}</div>
    <div v-if="last" class="muted small">Последнее обновление: {{ last }}</div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { api } from "../api";
import SettingsForm from "../components/SettingsForm.vue";
import { ONEC_FIELDS, ONEC_LEAD } from "../settingsFields";

const emit = defineEmits<{ (e: "changed"): void }>();
const hasPassword = ref(false);
const lastSync = ref<Record<string, unknown>>({});
const password = ref("");
const error = ref("");
const msg = ref("");
const busy = ref(false);
const picker = ref<HTMLInputElement | null>(null);

const last = computed(() => {
  const s = lastSync.value;
  if (!s || !s.at) return "";
  return `${new Date(String(s.at)).toLocaleString("ru-RU")}: добавлено ${s.new ?? 0}, обновлено ${s.updated ?? 0}, убрано ${s.removed ?? 0}`;
});

async function loadStatus() {
  const s = await api<{ has_password: boolean; last_sync: Record<string, unknown> }>("GET", "/api/onec/status");
  hasPassword.value = s.has_password;
  lastSync.value = s.last_sync;
}
onMounted(() => loadStatus().catch((e) => (error.value = (e as Error).message)));

async function savePassword() {
  error.value = ""; msg.value = "";
  try {
    await api("PUT", "/api/onec/password", { password: password.value });
    password.value = "";
    msg.value = "Пароль сохранён";
    await loadStatus();
  } catch (e) {
    error.value = (e as Error).message;
  }
}

interface Plan { total: number; new: number; updated: number; missing: number; dismissed: number }
async function fromFile(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  input.value = "";
  if (!f) return;
  busy.value = true; error.value = ""; msg.value = "";
  try {
    const text = await f.text();
    const p = await api<Plan>("POST", "/api/onec/file", { csv: text });
    if (!window.confirm(`В файле записей: ${p.total}, уволенных ${p.dismissed}. Добавить ${p.new}, обновить ${p.updated}?`)) return;
    const r = await api<{ new: number; updated: number; removed: number }>("POST", "/api/onec/file", { csv: text, apply: true });
    msg.value = `Готово: добавлено ${r.new}, обновлено ${r.updated}, убрано ${r.removed}.`;
    await loadStatus();
    emit("changed");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

async function run(what: "test" | "preview" | "import") {
  busy.value = true; error.value = ""; msg.value = "";
  try {
    if (what === "test") {
      const r = await api<{ ok: boolean; message: string }>("POST", "/api/onec/test");
      if (r.ok) msg.value = r.message; else error.value = r.message;
    } else if (what === "preview") {
      const p = await api<Plan>("POST", "/api/onec/preview");
      msg.value = `В 1С записей: ${p.total}, из них уволенных ${p.dismissed}. Будет добавлено ${p.new}, обновлено ${p.updated}, пропало из 1С ${p.missing}.`;
    } else {
      const r = await api<{ new: number; updated: number; removed: number }>("POST", "/api/onec/import");
      msg.value = `Готово: добавлено ${r.new}, обновлено ${r.updated}, убрано ${r.removed}.`;
      await loadStatus();
      emit("changed");
    }
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.inline { display: inline-flex; gap: 8px; flex-wrap: wrap; }
</style>
