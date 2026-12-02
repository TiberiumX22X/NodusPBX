<template>
  <form class="card panel" @submit.prevent="save">
    <div v-if="lead" class="muted">{{ lead }}</div>
    <label v-for="f in fields" :key="f.key" class="setting-line">
      <span class="lbl">{{ f.label }}<span class="muted hint">{{ f.hint }}</span></span>
      <TimezonePicker v-if="f.tz" v-model="values[f.key]" :label="f.label" :title="f.hint" :disabled="busy||!loaded||isOff(f)" />
      <select :title="f.hint" v-else-if="opts(f)" :disabled="busy||!loaded||isOff(f)" v-model="values[f.key]" :aria-label="f.label">
        <option v-for="c in opts(f)" :key="c[0]" :value="c[0]">{{ c[1] }}</option>
      </select>
      <input :title="f.hint" v-else v-model="values[f.key]" :disabled="busy||!loaded||isOff(f)" :class="{ mono: f.number, num: f.number }"
        :inputmode="f.number ? 'numeric' : undefined" :aria-label="f.label" />
    </label>
    <p v-if="dirty" role="status" class="muted">Есть несохранённые изменения</p>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="saved" role="status" class="ok-note">Сохранено</div>
    <div><button :title="saveTitle" class="primary" :disabled="busy||!loaded">Сохранить</button></div>
  </form>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { api, type SettingRow } from "../api";
import { opts, type Field } from "../settingsFields";
import {useUnsavedChanges} from "../unsavedChanges";
import TimezonePicker from "./TimezonePicker.vue";

const props = defineProps<{ fields: Field[]; lead?: string; saveTitle?: string }>();
const emit = defineEmits<{ saved: []; dirty:[value:boolean] }>();
const loaded=ref(false);
const values = reactive<Record<string, string>>({});
const original = reactive<Record<string, unknown>>({});
const error = ref("");
const saved = ref(false);
const busy = ref(false);

const isOff = (f: Field) => !!f.off && f.off(values);

const show = (key: string) => {
  const v = original[key];
  return Array.isArray(v) ? v.join(", ") : String(v ?? "");
};

async function load() {
  try {
    const rows = await api<SettingRow[]>("GET", "/api/settings");
    for (const r of rows) original[r.key] = r.value;
    for (const f of props.fields) values[f.key] = show(f.key);
    loaded.value=true;
  } catch (e) {
    error.value = (e as Error).message;
  }
}
const dirty=computed(()=>loaded.value&&props.fields.some(f=>!isOff(f)&&(values[f.key]??"").trim()!==show(f.key)));
const leaving=computed(()=>dirty.value||busy.value);
useUnsavedChanges(leaving);watch(dirty,value=>emit("dirty",value));
onMounted(load);

async function save() {
  error.value = "";
  saved.value = false;
  const out: Record<string, unknown> = {};
  for (const f of props.fields) {
    if (isOff(f)) continue;
    const text = (values[f.key] ?? "").trim();
    if (f.bool) {
      if ((text === "true") !== original[f.key]) out[f.key] = text === "true";
    } else if (f.list) {
      const items = text.split(/[,;\s]+/).filter(Boolean);
      if (JSON.stringify(items) !== JSON.stringify(original[f.key])) out[f.key] = items;
    } else if (f.number) {
      if (!/^\d+$/.test(text)) {
        error.value = `«${f.label}»: нужно целое число`;
        return;
      }
      if (Number(text) !== original[f.key]) out[f.key] = Number(text);
    } else if (text !== original[f.key]) {
      out[f.key] = text;
    }
  }
  if (!Object.keys(out).length) {
    saved.value = true;
    return;
  }
  busy.value = true;
  try {
    await api("PUT", "/api/settings", { values: out });
    Object.assign(original, out);
    for (const f of props.fields) values[f.key] = show(f.key);
    saved.value = true;
    emit("saved");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.num { width: 120px; text-align: right; }
</style>
