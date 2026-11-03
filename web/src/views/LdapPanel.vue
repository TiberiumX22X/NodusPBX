<template>
  <SettingsForm :fields="LDAP_FIELDS" :lead="LDAP_LEAD" save-title="Сохранить настройки подключения к каталогу" />
  <section class="card panel ldap">
    <form class="setting-line" @submit.prevent="savePassword">
      <span class="lbl">Пароль учётной записи<span class="muted hint">{{ hasPassword ? "Пароль задан; введите новый, чтобы заменить" : "Пароль ещё не задан" }}</span></span>
      <span class="inline">
        <input title="Пароль учётной записи для чтения каталога; хранится зашифрованным" v-model="password" type="password" autocomplete="new-password" aria-label="Пароль учётной записи каталога" />
        <button title="Сохранить пароль учётной записи каталога" :disabled="!password">Сохранить пароль</button>
      </span>
    </form>
    <div class="bar left">
      <button title="Соединиться с каталогом и сосчитать записи, ничего не меняя" :disabled="busy" @click="run('test')">Проверить подключение</button>
      <button title="Показать, сколько записей будет добавлено и обновлено, ничего не меняя" :disabled="busy" @click="run('preview')">Предпросмотр</button>
      <button title="Загрузить сотрудников из каталога в справочник" class="primary" :disabled="busy" @click="run('import')">Обновить справочник</button>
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
import { LDAP_FIELDS, LDAP_LEAD } from "../settingsFields";

const emit = defineEmits<{ (e: "changed"): void }>();
const hasPassword = ref(false);
const lastSync = ref<Record<string, unknown>>({});
const password = ref("");
const error = ref("");
const msg = ref("");
const busy = ref(false);

const last = computed(() => {
  const s = lastSync.value;
  if (!s || !s.at) return "";
  return `${new Date(String(s.at)).toLocaleString("ru-RU")}: добавлено ${s.new ?? 0}, обновлено ${s.updated ?? 0}, убрано ${s.removed ?? 0}`;
});

async function loadStatus() {
  const s = await api<{ has_password: boolean; last_sync: Record<string, unknown> }>("GET", "/api/ldap/status");
  hasPassword.value = s.has_password;
  lastSync.value = s.last_sync;
}
onMounted(() => loadStatus().catch((e) => (error.value = (e as Error).message)));

async function savePassword() {
  error.value = ""; msg.value = "";
  try {
    await api("PUT", "/api/ldap/password", { password: password.value });
    password.value = "";
    msg.value = "Пароль сохранён";
    await loadStatus();
  } catch (e) {
    error.value = (e as Error).message;
  }
}

interface Plan { total: number; new: number; updated: number; missing: number; dismissed: number }
async function run(what: "test" | "preview" | "import") {
  busy.value = true; error.value = ""; msg.value = "";
  try {
    if (what === "test") {
      const r = await api<{ ok: boolean; message: string }>("POST", "/api/ldap/test");
      if (r.ok) msg.value = r.message; else error.value = r.message;
    } else if (what === "preview") {
      const p = await api<Plan>("POST", "/api/ldap/preview");
      msg.value = `В каталоге записей: ${p.total}, из них уволенных ${p.dismissed}. Будет добавлено ${p.new}, обновлено ${p.updated}, пропало из каталога ${p.missing}.`;
    } else {
      const r = await api<{ new: number; updated: number; removed: number }>("POST", "/api/ldap/import");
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
