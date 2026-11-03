<template>
  <header class="head">
    <div>
      <h1>Группы, очереди и меню</h1>
      <div class="muted sub">Группы вызова, очереди, голосовые меню (IVR), рабочие часы с календарём праздников</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button v-for="t in tabs" :title="t.tip" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.title }}</button>
  </div>
  <RingGroupsTab v-if="tab === 'groups'" />
  <QueuesTab v-else-if="tab === 'queues'" />
  <IvrTab v-else-if="tab === 'ivr'" />
  <SchedulesTab v-else />
</template>

<script setup lang="ts">
import { ref } from "vue";
import RingGroupsTab from "./RingGroupsTab.vue";
import SchedulesTab from "./SchedulesTab.vue";
import QueuesTab from "./QueuesTab.vue";
import IvrTab from "./IvrTab.vue";

const tabs = [
  { id: "groups", title: "Группы вызова", tip: "Номера, по которым звонят сразу нескольким сотрудникам" }, { id: "queues", title: "Очереди", tip: "Очереди ожидания с операторами и объявлением места" },
  { id: "ivr", title: "Меню IVR", tip: "Голосовые меню: выбор отдела нажатием клавиш" },
  { id: "schedules", title: "Расписания", tip: "Рабочие часы, праздники и маршрут вне времени работы" },
];
const tab = ref("groups");
</script>
