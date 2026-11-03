<template>
  <header class="head">
    <div>
      <h1>Нумерация и права набора</h1>
      <div class="muted sub">Диапазоны номеров, направления и профили прав, проверка набора</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button :title="t.id === 'ranges' ? 'Диапазоны добавочных номеров станции' : t.id === 'levels' ? 'Направления, профили прав набора и исключения' : 'Проверка, разрешён ли набор номера для добавочного'" v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.label }}</button>
  </div>
  <RangesTab v-if="tab === 'ranges'" />
  <LevelsTab v-else-if="tab === 'levels'" />
  <CheckTab v-else-if="tab === 'check'" />
</template>

<script setup lang="ts">
import { ref } from "vue";
import CheckTab from "./CheckTab.vue";
import LevelsTab from "./LevelsTab.vue";
import RangesTab from "./RangesTab.vue";

const tabs = [
  { id: "ranges", label: "Диапазоны" },
  { id: "levels", label: "Уровни набора" },
  { id: "check", label: "Проверка" },
];
const tab = ref("ranges");
</script>
