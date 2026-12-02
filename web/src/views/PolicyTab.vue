<template>
  <section class="card panel">
    <div class="muted">Значения хранятся в настройках станции; изменения действуют на новые входы и пароли.</div>
    <label v-for="f in fields" :key="f.key" class="setting-line">
      <span>{{ f.label }}</span>
      <span class="setting-inp">
        <input :title="`Целое число, единица измерения: ${f.unit}`" v-model="values[f.key]" class="mono num" inputmode="numeric" :aria-label="f.label" />
        <span class="muted">{{ f.unit }}</span>
      </span>
    </label>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="saved" role="status" class="ok-note">Политика сохранена</div>
    <div><button title="Сохранить политику паролей и входа; действует на новые входы и смену паролей" class="primary" :disabled="busy" @click="save">Сохранить политику</button></div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { api, type SettingRow } from "../api";

import {useUnsavedChanges} from "../unsavedChanges";
const emit=defineEmits<{dirty:[value:boolean]}>();
const loaded=ref(false);
const fields = [
  { key: "auth.password_min_length", label: "Минимальная длина пароля", unit: "символов" },
  { key: "auth.password_max_age_days", label: "Срок смены пароля (0 — без срока)", unit: "дней" },
  { key: "auth.max_failed_attempts", label: "Неудачных попыток до блокировки", unit: "раз" },
  { key: "auth.lockout_minutes", label: "Время блокировки", unit: "минут" },
  { key: "auth.session_ttl_minutes", label: "Срок жизни сессии", unit: "минут" },
];
const values = reactive<Record<string, string>>({});
const original = reactive<Record<string,string>>({});
const dirty=computed(()=>loaded.value&&fields.some(f=>(values[f.key]??"").trim()!==original[f.key]));
useUnsavedChanges(dirty);watch(dirty,v=>emit("dirty",v));
const error = ref("");
const saved = ref(false);
const busy = ref(false);

onMounted(async () => {
  try {
    const rows = await api<SettingRow[]>("GET", "/api/settings");
    for (const f of fields) {
      const v = String(rows.find((r) => r.key === f.key)?.value ?? "");
      values[f.key] = v;
      original[f.key] = v;
    }
    loaded.value=true;
  } catch (e) {
    error.value = (e as Error).message;
  }
});

async function save() {
  error.value = "";
  saved.value = false;
  busy.value = true;
  try {
    for (const f of fields) {
      const text = values[f.key].trim();
      if (text === original[f.key]) continue;
      if (!/^\d+$/.test(text)) throw new Error(`«${f.label}»: нужно целое число`);
      try {
        await api("PUT", `/api/settings/${f.key}`, { value: Number(text) });
      } catch (e) {
        throw new Error(`«${f.label}»: ${(e as Error).message}`);
      }
      original[f.key] = text;
    }
    saved.value = true;
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.num { width: 88px; text-align: right; }
</style>
