<template>
  <p class="muted">Исключения проверяются раньше матрицы. Сначала сравнивается длина номера/префикса, затем точное совпадение, область профиля и запрет при равных условиях.</p>
  <p v-if="error" role="alert" class="alert">{{ error }}</p>
  <section class="card editor"><form @submit.prevent="save"><h2>{{ editId?'Изменить исключение':'Новое исключение' }}</h2><label class="field">Совпадение<select v-model="form.match_type" title="Точный номер совпадёт только целиком; начало номера — также с более длинными номерами" :disabled="busy"><option value="exact">Точный номер</option><option value="prefix">Начинается с</option></select></label><label class="field">Номер или начало номера<input v-model="form.pattern" title="Только цифры, например 112 или 8800" inputmode="numeric" pattern="[0-9]{1,32}" maxlength="32" required :disabled="busy" /></label><label class="field">Для кого<select v-model.number="form.profile_id" title="Общее исключение или правило действующего профиля звонков" :disabled="busy"><option :value="0">Для всех</option><option v-for="p in state?.profiles??[]" :key="p.id" :value="p.id">{{ p.name }}</option></select></label><label class="field">Действие<select v-model="form.allow" title="Разрешить или запретить совпавшие номера" :disabled="busy"><option :value="true">Разрешить</option><option :value="false">Запретить</option></select></label><div class="actions"><button title="Сохранить исключение" class="primary" :disabled="busy">{{ editId?'Сохранить исключение':'Добавить исключение' }}</button><button v-if="editId||dirty" title="Отменить редактирование исключения" type="button" :disabled="busy" @click="reset">Отмена</button></div></form></section>
  <label class="field search">Поиск<input v-model="query" title="Найти исключение по номеру или названию профиля" placeholder="Номер или профиль" /></label>
  <section class="card scroll"><table><thead><tr><th>Совпадение</th><th>Номер</th><th>Область</th><th>Действие</th><th>Управление</th></tr></thead><tbody><tr v-for="x in filtered" :key="x.id"><td>{{ x.match_type==='exact'?'Точный номер':'Начинается с' }}</td><td class="mono">{{ x.pattern }}</td><td>{{ profileName(x.profile_id) }}</td><td>{{ x.allow?'Разрешить':'Запретить' }}</td><td><div class="actions"><button :title="`Изменить исключение ${x.pattern}`" :disabled="busy" @click="edit(x)">Изменить</button><button :title="`Удалить исключение ${x.pattern}`" class="danger" :disabled="busy" @click="remove(x)">Удалить</button></div></td></tr><tr v-if="!filtered.length"><td colspan="5" class="muted">Исключений по этим условиям нет</td></tr></tbody></table></section>
</template>
<script setup lang="ts">
import {computed,onMounted,reactive,ref,watch} from 'vue';
import {api} from '../api';
import type {NumberingState} from '../numbering';
const emit=defineEmits<{dirty:[value:boolean]}>();
type Exception=NumberingState['exceptions'][number];
const state=ref<NumberingState>(),busy=ref(false),error=ref(''),query=ref(''),editId=ref(0);
const form=reactive({pattern:'',profile_id:0,allow:true,match_type:'exact'});
const base=ref('');
const draft=computed(()=>JSON.stringify({pattern:form.pattern,profile_id:form.profile_id,allow:form.allow,match_type:form.match_type}));
const dirty=computed(()=>base.value?draft.value!==base.value:!!form.pattern||form.profile_id!==0||!form.allow||form.match_type!=='exact');
watch(dirty,v=>emit('dirty',v));
const profileName=(id:number|null)=>id?state.value?.profiles.find(p=>p.id===id)?.name??'Удалённый профиль':'Для всех';
const filtered=computed(()=>(state.value?.exceptions??[]).filter(x=>`${x.pattern} ${profileName(x.profile_id)}`.toLowerCase().includes(query.value.toLowerCase())));
async function load(){state.value=await api<NumberingState>('GET','/api/numbering/workspace');}
async function run(fn:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';try{await fn();}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
function reset(){base.value='';editId.value=0;Object.assign(form,{pattern:'',profile_id:0,allow:true,match_type:'exact'});}
function edit(x:Exception){editId.value=x.id;Object.assign(form,{...x,profile_id:x.profile_id??0});base.value=draft.value;}
async function save(){await run(async()=>{await api(editId.value?'PUT':'POST',`/api/exceptions${editId.value?`/${editId.value}`:''}`,{pattern:form.pattern,profile_id:form.profile_id||null,allow:form.allow,match_type:form.match_type});reset();await load();});}
async function remove(x:Exception){if(confirm(`Удалить исключение ${x.pattern}? Будут применяться остальные правила.`))await run(async()=>{await api('DELETE',`/api/exceptions/${x.id}`);if(editId.value===x.id)reset();await load();});}
onMounted(()=>run(load));
</script>
<style scoped>
.editor{padding:18px;margin:16px 0}.editor form{display:flex;gap:12px;align-items:end;flex-wrap:wrap}.editor h2,.editor .actions{width:100%;margin:0}.editor .field{flex:1;min-width:140px}.actions{display:flex;flex-wrap:wrap;gap:8px}.search{max-width:400px;margin:16px 0}
</style>
