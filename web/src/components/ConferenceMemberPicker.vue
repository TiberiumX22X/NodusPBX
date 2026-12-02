<template>
  <div class="member-picker">
    <div v-if="modelValue.length" class="chosen">
      <button v-for="id in modelValue" :key="id" type="button" :title="`Убрать из выбранных: ${label(id)}`" :disabled="disabled" @click="emit('update:modelValue', modelValue.filter(x => x !== id))">{{ label(id) }} ×</button>
    </div>
    <input v-model="query" title="Поиск добавочного по номеру или имени" :disabled="disabled" placeholder="Номер или имя сотрудника" aria-label="Поиск участника" />
    <div class="results">
      <button v-for="e in found.slice(0, 8)" :key="e.id" type="button" :disabled="disabled" :title="`Выбрать ${e.number} · ${e.name}`" @click="emit('update:modelValue', [...modelValue, e.id]); query = ''">{{ e.number }} · {{ e.name }}</button>
      <small class="muted" v-if="found.length > 8">Найдено {{ found.length }} — уточните поиск</small>
      <small class="muted" v-if="query && !found.length">Ничего не найдено</small>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue';
import type { ConferenceMember } from '../conferences';
const props = defineProps<{ modelValue: number[]; members: ConferenceMember[]; disabled?: boolean }>();
const emit = defineEmits<{ 'update:modelValue': [value: number[]] }>();
const query = ref('');
const label = (id: number) => { const e = props.members.find(e => e.id === id); return e ? `${e.number} · ${e.name}` : `Удалённый добавочный (${id})`; };
const found = computed(() => props.members.filter(e => !props.modelValue.includes(e.id) && `${e.number} ${e.name}`.toLocaleLowerCase().includes(query.value.trim().toLocaleLowerCase())));
</script>
<style scoped>
.chosen, .results { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0; }
.member-picker input { width: 100%; }
.chosen { max-height: 130px; overflow: auto; scrollbar-gutter: stable; }
.chosen button { background: var(--soft); }
.results button, .chosen { max-height: 130px; overflow: auto; scrollbar-gutter: stable; }
.chosen button { padding: 5px 9px; font-size: .88rem; min-height: 32px; }
.results small { width: 100%; }
</style>
