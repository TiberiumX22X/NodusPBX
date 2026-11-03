<template>
  <span class="tzp">
    <select :title="title" :aria-label="label" :disabled="disabled" :value="selected" @change="onSelect">
      <option v-if="emptyLabel !== undefined" value="">{{ emptyLabel }}</option>
      <optgroup label="Россия">
        <option v-for="z in RUSSIA" :key="z.id" :value="z.id">{{ z.label }}</option>
      </optgroup>
      <optgroup label="Соседние страны и UTC">
        <option v-for="z in NEIGHBORS" :key="z.id" :value="z.id">{{ z.label }}</option>
      </optgroup>
      <option :value="OTHER">Другой пояс…</option>
    </select>
    <input v-if="selected === OTHER" class="mono" :title="`Любой пояс IANA, например ${example}; список подсказок появится при вводе`" :aria-label="`${label}: другой пояс`" list="tzp-all"
      :disabled="disabled" :value="modelValue" placeholder="Region/City" @input="emit('update:modelValue', ($event.target as HTMLInputElement).value.trim())" />
    <datalist v-if="selected === OTHER" id="tzp-all"><option v-for="z in all" :key="z" :value="z" /></datalist>
  </span>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { NEIGHBORS, OTHER, RUSSIA, isListed } from "../timezones";

const props = defineProps<{ modelValue: string; title: string; label: string; emptyLabel?: string; disabled?: boolean }>();
const emit = defineEmits<{ "update:modelValue": [string] }>();
const example = "Asia/Dubai";
const all = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] }).supportedValuesOf?.("timeZone") ?? [];
const forceOther = ref(false);
const known = (v: string) => (v === "" && props.emptyLabel !== undefined) || isListed(v);
const selected = computed(() => (forceOther.value || !known(props.modelValue) ? OTHER : props.modelValue));
watch(() => props.modelValue, (v) => { if (known(v)) forceOther.value = false; });
function onSelect(e: Event) {
  const v = (e.target as HTMLSelectElement).value;
  if (v === OTHER) { forceOther.value = true; return; }
  forceOther.value = false;
  emit("update:modelValue", v);
}
</script>

<style scoped>
.tzp { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
</style>
