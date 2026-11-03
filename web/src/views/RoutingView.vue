<template>
  <header class="head">
    <div>
      <h1>Транки и маршруты</h1>
      <div class="muted sub">Куда уходят внешние вызовы и кому приходят входящие</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button :title="t.id === 'trunks' ? 'Линии к провайдерам и другим станциям' : t.id === 'inbound' ? 'Кому приходят входящие вызовы по номерам' : t.id === 'outbound' ? 'Через какой транк уходят набранные номера' : 'Проверка, куда пойдёт вызов с заданным номером'" v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.title }}</button>
  </div>
  <TrunksTab v-if="tab === 'trunks'" />
  <InboundTab v-else-if="tab === 'inbound'" />
  <OutboundTab v-else-if="tab === 'outbound'" />
  <RouteCheck v-else />
</template>

<script setup lang="ts">
import { ref } from "vue";
import InboundTab from "./InboundTab.vue";
import OutboundTab from "./OutboundTab.vue";
import RouteCheck from "./RouteCheck.vue";
import TrunksTab from "./TrunksTab.vue";

const tabs = [
  { id: "trunks", title: "Транки" },
  { id: "inbound", title: "Входящие" },
  { id: "outbound", title: "Исходящие" },
  { id: "check", title: "Проверка маршрута" },
];
const tab = ref("trunks");
</script>
