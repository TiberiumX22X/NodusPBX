<template>
  <header class="head">
    <div>
      <h1>Автонастройка телефонов</h1>
      <div class="muted sub">Устройства, модели с шаблонами и прошивки: всё, что нужно, чтобы телефон сам получил настройку по MAC</div>
    </div>
  </header>
  <SectionSettings section="phones" title="Автонастройка" />
  <nav class="tabs" aria-label="Разделы автонастройки">
    <a v-for="t in TABS" :key="t.id" :href="`#/${t.id}`" :title="t.tip" :aria-current="tab === t.id ? 'page' : undefined"
      :class="['tab', 'btn', { on: tab === t.id }]">{{ t.title }}</a>
  </nav>
  <div class="embedded">
    <DevicesView v-if="tab === 'devices'" />
    <ModelsView v-else-if="tab === 'models'" />
    <FirmwareView v-else-if="tab === 'firmware'" />
    <PhoneProfilesView v-else-if="tab === 'phoneprofiles'" />
    <KeyTemplatesView v-else />
  </div>
</template>

<script setup lang="ts">
import SectionSettings from "../components/SectionSettings.vue";
import PhoneProfilesView from "./PhoneProfilesView.vue";
import DevicesView from "./DevicesView.vue";
import ModelsView from "./ModelsView.vue";
import FirmwareView from "./FirmwareView.vue";
import KeyTemplatesView from "./KeyTemplatesView.vue";

defineProps<{ tab: string }>();
const TABS = [
  { id: "devices", title: "Устройства", tip: "Список телефонов: MAC, номер, модель, состояние; добавить, найти в сети, импортировать" },
  { id: "phoneprofiles", title: "Профили аппаратов", tip: "Общие параметры аппаратов и наследование индивидуальных исключений" },
  { id: "keytemplates", title: "Клавиши", tip: "Общие наборы клавиш BLF для телефонов и отделов" },
  { id: "models", title: "Модели и шаблоны", tip: "Какие модели телефонов поддерживаются и какие параметры они получают" },
  { id: "firmware", title: "Прошивки", tip: "Файлы прошивок по моделям, версии на аппаратах и раздача с портала" },
];
</script>
