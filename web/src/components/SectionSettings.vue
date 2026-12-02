<template>
  <section v-if="can('settings.edit')" class="section-settings">
    <button type="button" :title="`Открыть или закрыть настройки: ${title}`" :aria-expanded="open" @click="toggle">{{ open?'Скрыть настройки':'Настройки' }} · {{ title }}</button>
    <SettingsView v-if="open" :section="section" embedded @dirty="dirty=$event" />
  </section>
</template>
<script setup lang="ts">
import {ref} from 'vue';
import {can} from '../session';
import {confirmDiscard} from '../unsavedChanges';
import SettingsView from '../views/SettingsView.vue';
const props=defineProps<{section:string;title:string}>();
const open=ref(new URLSearchParams(window.location.hash.split('?')[1]).get('settings')===props.section),dirty=ref(false);
function toggle(){if(open.value&&dirty.value&&!confirmDiscard())return;open.value=!open.value;dirty.value=false;}
</script>
<style scoped>
.section-settings{display:flex;flex-direction:column;gap:14px}.section-settings>button{align-self:flex-start}
</style>
