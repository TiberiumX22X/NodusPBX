<template>
  <header class="head"><div><h1>Конференции</h1><p class="muted">Собрать участников, управлять разговором или запланировать совещание</p></div></header>
  <nav class="conference-tabs" aria-label="Разделы конференций"><button v-for="t in tabs" :key="t.id" :title="t.tip" :class="{selected:tab===t.id}" :aria-current="tab===t.id?'page':undefined" @click="tab=t.id; draft=undefined">{{ t.name }}</button></nav>
  <ConferenceOperatorView v-if="tab==='live'" :room-id="roomId" @template="makeTemplate" />
  <ConferencesView v-else-if="tab==='rooms' || tab==='groups'" :key="tab" :section="tab" @operate="openRoom" />
  <ConferencePlannerView v-else-if="tab==='templates' || tab==='schedule'" :key="tab" :mode="tab" :draft="draft" />
  <ConferenceHistoryView v-else />
</template>
<script setup lang="ts">
import { ref } from 'vue';
import ConferenceOperatorView from './ConferenceOperatorView.vue';
import ConferencesView from './ConferencesView.vue';
import ConferencePlannerView from './ConferencePlannerView.vue';
import ConferenceHistoryView from './ConferenceHistoryView.vue';
type Tab='live'|'rooms'|'groups'|'templates'|'schedule'|'history';
const tabs: {id:Tab;name:string;tip:string}[]=[{id:'live',name:'Управление',tip:'Текущие участники и приглашения'},{id:'rooms',name:'Комнаты',tip:'Номера комнат, PIN и ведущие'},{id:'groups',name:'Группы',tip:'Сохранённые группы сотрудников'},{id:'templates',name:'Шаблоны',tip:'Комната и состав для быстрого запуска'},{id:'schedule',name:'Расписание',tip:'Автоматическое приглашение участников по времени'},{id:'history',name:'История',tip:'Результаты приглашений, подключений и записи'}];
const tab=ref<Tab>('live'),roomId=ref<number>(),draft=ref<{roomId:number;members:number[]}>();
function openRoom(id:number){roomId.value=id;tab.value='live';}
function makeTemplate(id:number,members:number[]){draft.value={roomId:id,members};tab.value='templates';}
</script>
<style scoped>
.conference-tabs { display:flex; flex-wrap:wrap; gap:6px; margin-bottom:20px; padding-bottom:12px; border-bottom:1px solid var(--border); }.conference-tabs button { background:transparent; }.conference-tabs button.selected { background:var(--primary); border-color:var(--primary); color:var(--on-primary); }
</style>
