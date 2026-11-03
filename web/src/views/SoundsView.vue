<template>
  <header class="head">
    <div>
      <h1>Звуки</h1>
      <div class="muted sub">Свои записи, музыка ожидания, системные сообщения и русские голосовые подсказки станции</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button v-for="t in tabs" :title="t.tip" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.title }}</button>
  </div>
  <SoundsTab v-if="tab === 'files'" />
  <MediaTab v-else-if="tab === 'media'" @goto="tab = $event" />
  <SoundPackTab v-else />
</template>

<script setup lang="ts">
import { ref } from "vue";
import SoundsTab from "./SoundsTab.vue";
import MediaTab from "./MediaTab.vue";
import SoundPackTab from "./SoundPackTab.vue";

const tabs = [
  { id: "files", title: "Файлы", tip: "Свои записи для меню IVR и оповещений: загрузка, прослушивание, удаление" },
  { id: "media", title: "Музыка и сообщения", tip: "Какая музыка играет на удержании и какие сообщения слышит абонент вместо сигналов" },
  { id: "pack", title: "Языковой пакет", tip: "Русские голосовые подсказки Asterisk: загрузка архива и включение" },
];
const tab = ref("files");
</script>
