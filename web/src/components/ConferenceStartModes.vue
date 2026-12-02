<template>
  <section v-if="ids.length" class="start-modes" aria-label="Микрофоны при подключении">
    <header><strong>Микрофоны при подключении</strong><div class="buttons"><button type="button" :disabled="disabled" title="При следующем приглашении все выбранные войдут с выключенным микрофоном" @click="emit('update:modelValue', [...ids])">Всем выключить</button><button type="button" :disabled="disabled" title="При следующем приглашении все выбранные смогут говорить сразу" @click="emit('update:modelValue', [])">Всем включить</button></div></header>
    <p class="muted small">Только начальное состояние. В текущем разговоре микрофоны меняются на вкладке «Управление».</p>
    <input v-model="query" title="Найти выбранного участника, чтобы изменить его начальный микрофон" placeholder="Найти в выбранных: номер или имя" />
    <small class="muted">Показано {{ visibleIds.length }} из {{ ids.length }}</small>
    <div class="mode-list"><label v-for="id in visibleIds" :key="id"><span>{{ label(id) }}</span><select :disabled="disabled" :value="modelValue.includes(id) ? 'muted' : 'open'" :title="`Микрофон при входе: ${label(id)}`" @change="setMode(id, ($event.target as HTMLSelectElement).value === 'muted')"><option value="open">Включён — говорит сразу</option><option value="muted">Выключен — только слушает</option></select></label></div>
  </section>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { ConferenceMember } from '../conferences';
const props=defineProps<{ids:number[];members:ConferenceMember[];modelValue:number[];disabled?:boolean}>();
const query=ref('');
const visibleIds=computed(()=>props.ids.filter(id=>label(id).toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())));
watch(()=>props.ids,()=>{query.value='';});
const emit=defineEmits<{'update:modelValue':[value:number[]]}>();
const label=(id:number)=>{const m=props.members.find(m=>m.id===id);return m?`${m.number} · ${m.name}`:`Добавочный (${id})`;};
function setMode(id:number,muted:boolean){emit('update:modelValue',muted?[...new Set([...props.modelValue,id])]:props.modelValue.filter(x=>x!==id));}
</script>
<style scoped>
.start-modes > input{width:100%;margin:8px 0}.start-modes > small{display:block;margin:4px 0}
header,.buttons {display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between}.buttons button {font-size:.85rem;padding:4px 8px}.mode-list{max-height:min(300px,30vh);overflow:auto;scrollbar-gutter:stable;border:1px solid var(--border);border-radius:8px;padding:8px}.mode-list label{display:grid;grid-template-columns:minmax(100px,1fr) minmax(180px,1fr);gap:10px;align-items:center;padding:6px}.mode-list label+label{border-top:1px solid var(--border)}.mode-list select{font-size:.85rem;width:100%}@media(max-width:600px){.mode-list label{grid-template-columns:1fr}}
</style>
