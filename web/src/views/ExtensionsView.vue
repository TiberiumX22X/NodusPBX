<template>
  <header class="head">
    <div>
      <h1>Добавочные номера</h1>
      <div class="muted sub">Номера сотрудников, диапазоны, группы и пароли SIP</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button :title="t.tip" v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="select(t.id)">{{ t.label }}</button>
  </div>
  <ExtensionsTab v-if="tab === 'numbers' && can('extensions.edit')" />
  <RangesTab v-else-if="tab === 'ranges' && can('extensions.edit')" />
  <GroupsTab v-else-if="tab === 'groups' && can('extensions.edit')" />
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import ExtensionsTab from "./ExtensionsTab.vue";
import GroupsTab from "./GroupsTab.vue";
import RangesTab from "./RangesTab.vue";
import {can} from "../session";

const allTabs = [
  { permission:"extensions.edit", id: "numbers", label: "Номера", tip: "Список добавочных: номера, имена, профили и пароли SIP" },
  { permission:"extensions.edit", id: "ranges", label: "Диапазоны", tip: "Диапазоны, внутри которых можно создавать добавочные номера" },
  { permission:"extensions.edit", id: "groups", label: "Группы сотрудников", tip: "Группы сотрудников с общими правами и настройками" },
];
const tabs=computed(()=>allTabs.filter(t=>can(t.permission)));
const initial = new URLSearchParams(window.location.hash.split("?")[1]).get("tab");
const tab = ref(tabs.value.find(t=>t.id===initial)?.id??tabs.value[0]?.id??"");
function select(id:string){
  tab.value=id;
  const params=new URLSearchParams(window.location.hash.split("?")[1]);params.set("tab",id);
  window.history.replaceState(null,"",`#/extensions?${params}`);
}
</script>
