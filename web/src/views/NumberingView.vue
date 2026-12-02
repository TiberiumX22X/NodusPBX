<template>
  <header class="head"><div><h1>Права звонков</h1><p class="muted">Настройте направления и доступ к звонкам, затем проверьте результат без вызова</p></div></header>
  <nav class="tabs" role="tablist" aria-label="Права звонков"><button v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab===t.id" :class="['tab',{on:tab===t.id}]" :title="t.tip" @click="changeTab(t.id)">{{ t.name }}</button></nav>
  <p v-if="dirty" class="draft-note" role="status">Есть несохранённые изменения. Они начнут действовать только после сохранения.</p>
  <DirectionsTab v-if="tab==='directions'" @dirty="dirty=$event" />
  <LevelsTab v-else-if="tab==='profiles'" @dirty="dirty=$event" />
  <ExceptionsTab v-else-if="tab==='exceptions'" @dirty="dirty=$event" />
  <CheckTab v-else />
</template>
<script setup lang="ts">
import {onBeforeUnmount,onMounted,ref} from 'vue';
import DirectionsTab from './DirectionsTab.vue';
import LevelsTab from './LevelsTab.vue';
import ExceptionsTab from './ExceptionsTab.vue';
import CheckTab from './CheckTab.vue';
type Tab='directions'|'profiles'|'exceptions'|'check';
const tabs:{id:Tab;name:string;tip:string}[]=[{id:'directions',name:'Направления',tip:'Префиксы и порядок отображения'},{id:'profiles',name:'Профили звонков',tip:'Матрица разрешений и назначения'},{id:'exceptions',name:'Исключения',tip:'Отдельные правила точного номера или префикса'},{id:'check',name:'Проверка',tip:'Проверка сохранённых прав и маршрута без звонка'}];
const tab=ref<Tab>('directions'),dirty=ref(false);let lastHash='';
function canLeave(){return !dirty.value||confirm('Отменить несохранённые изменения и перейти в другой раздел?');}
function changeTab(id:Tab){if(id!==tab.value&&canLeave()){dirty.value=false;tab.value=id;}}
function beforeUnload(e:BeforeUnloadEvent){if(dirty.value){e.preventDefault();e.returnValue='';}}
function hashChange(e:HashChangeEvent){if(window.location.hash===lastHash)return;if(!canLeave()){e.stopImmediatePropagation();window.history.replaceState(null,'',lastHash||window.location.pathname);}else dirty.value=false;}
onMounted(()=>{lastHash=window.location.hash;window.addEventListener('beforeunload',beforeUnload);window.addEventListener('hashchange',hashChange,true);});
onBeforeUnmount(()=>{window.removeEventListener('beforeunload',beforeUnload);window.removeEventListener('hashchange',hashChange,true);});
</script>
<style scoped>
.draft-note{background:var(--soft);border-left:3px solid var(--primary);padding:10px 14px;border-radius:6px}.tabs{flex-wrap:wrap}
</style>
