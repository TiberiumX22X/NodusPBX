<template>
  <header class="head">
    <div>
      <h1>Звуки и сообщения</h1>
      <div class="muted sub">Свои записи, музыка ожидания, системные сообщения и русские голосовые подсказки станции</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button v-for="t in tabs" :title="t.tip" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.title }}</button>
  </div>
  <SoundLibraryTab v-if="tab === 'library'" />
  <SoundsTab v-else-if="tab === 'files'" />
  <MediaTab :hide-messages="true" v-else-if="tab === 'media'" @goto="tab = $event" />
  <SoundPackTab v-else />
</template>

<script setup lang="ts">
import { ref } from "vue";
import SoundLibraryTab from "./SoundLibraryTab.vue";
import SoundsTab from "./SoundsTab.vue";
import MediaTab from "./MediaTab.vue";
import SoundPackTab from "./SoundPackTab.vue";

const tabs = [
  {id:"library",title:"События и каталог",tip:"Все звуки установленного пакета и назначения сообщений"},
  { id: "files", title: "Файлы", tip: "Свои записи для меню IVR и оповещений: загрузка, прослушивание, удаление" },
  { id: "media", title: "Музыка и проверка", tip: "Какая музыка играет на удержании и какие сообщения слышит абонент вместо сигналов" },
  { id: "pack", title: "Языковой пакет", tip: "Русские голосовые подсказки Asterisk: загрузка архива и включение" },
];
const tab = ref("library");
</script>
