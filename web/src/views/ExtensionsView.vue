<template>
  <header class="head">
    <div>
      <h1>Добавочные номера</h1>
      <div class="muted sub">Номера, профили прав набора, группы и пароли SIP</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button :title="t.id === 'numbers' ? 'Список добавочных: номера, имена, профили и пароли SIP' : 'Группы добавочных с общими правами и настройками'" v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.label }}</button>
  </div>
  <ExtensionsTab v-if="tab === 'numbers'" />
  <GroupsTab v-else-if="tab === 'groups'" />
</template>

<script setup lang="ts">
import { ref } from "vue";
import ExtensionsTab from "./ExtensionsTab.vue";
import GroupsTab from "./GroupsTab.vue";

const tabs = [
  { id: "numbers", label: "Номера" },
  { id: "groups", label: "Группы" },
];
const tab = ref("numbers");
</script>
