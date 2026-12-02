<template>
  <p class="muted">Порядок ниже задаёт порядок отображения и столбцов матрицы. При звонке всегда выбирается самый длинный префикс; внутренние номера определяются диапазонами.</p>
  <p v-if="error" class="alert" role="alert">{{ error }}</p><p v-if="info" role="status">{{ info }}</p>
  <div class="save-bar"><span>{{ dirty?'Есть несохранённые изменения':'Изменения сохранены' }}</span><button title="Сохранить порядок, названия и префиксы одним действием" class="primary" :disabled="!dirty||busy||invalid" @click="save">Сохранить изменения</button><button title="Отменить черновик и загрузить сохранённые направления" :disabled="busy||!dirty" @click="discard">Отменить изменения</button></div>
  <section class="card scroll"><table><thead><tr><th>Порядок</th><th>Направление</th><th>Префиксы</th><th>Действия</th></tr></thead><tbody>
    <tr v-for="(d,i) in rows" :key="d.id" @dragover.prevent @drop.prevent="drop(i)">
      <td class="order"><button :title="`Перетащить направление ${d.name}`" :disabled="busy" draggable="true" @dragstart="beginDrag($event,i)" @dragend="drag=-1">⠿</button><span>{{ i+1 }}</span><button :title="`Переместить ${d.name} вверх`" :disabled="busy||i===0" @click="move(i,i-1)">↑</button><button :title="`Переместить ${d.name} вниз`" :disabled="busy||i===rows.length-1" @click="move(i,i+1)">↓</button></td>
      <td><input v-model="d.name" :title="`Название направления ${d.name}`" :disabled="busy" maxlength="64" aria-label="Название направления" /></td>
      <td><input v-if="d.kind==='prefix'" v-model="d.text" :title="`Префиксы направления ${d.name}: только цифры через запятую, например 8, 7`" :disabled="busy" aria-label="Префиксы направления" placeholder="Например, 810" /><span v-else class="muted">По внутренним диапазонам</span><small v-if="d.kind==='prefix'&&!d.text.trim()" class="muted">Не настроено</small></td>
      <td><button v-if="d.kind==='prefix'" :title="`Удалить направление ${d.name} вместе с клетками прав на него`" class="danger" :disabled="busy||dirty" @click="remove(d.id,d.name)">Удалить</button><span v-else class="muted">Системное</span></td>
    </tr>
  </tbody></table></section>
  <p v-if="invalid" class="alert">Проверьте названия и префиксы: допустимы цифры, одинаковый префикс нельзя назначить разным направлениям.</p>
  <details v-if="issues.length" open><summary>Пересечения префиксов ({{ issues.length }})</summary><p v-for="(issue,i) in issues" :key="i" :class="issue.kind==='duplicate'?'alert':'muted'">{{ issue.detail }}</p></details>
  <form class="add-form card" @submit.prevent="add"><h3>Новое направление</h3><label class="field">Название<input v-model="newName" title="Название нового направления" required maxlength="64" :disabled="busy||dirty" /></label><label class="field">Префиксы<input v-model="newPrefixes" title="Начала номеров: только цифры через запятую" placeholder="Например, 8800" :disabled="busy||dirty" /></label><button title="Создать новое направление с указанными префиксами" :disabled="busy||dirty">Добавить направление</button><small v-if="dirty" class="muted">Перед созданием или удалением сохраните либо отмените текущие изменения.</small></form>
</template>
<script setup lang="ts">
import {computed,onMounted,ref,watch} from 'vue';
import {api} from '../api';
import {moveDirection,prefixIssues,type NumberingState} from '../numbering';
const emit=defineEmits<{dirty:[value:boolean]}>();
interface Draft {id:number;name:string;kind:string;text:string}
const rows=ref<Draft[]>([]),baseline=ref(''),version=ref(''),busy=ref(false),error=ref(''),info=ref(''),drag=ref(-1),newName=ref(''),newPrefixes=ref('');
const prefixes=(text:string)=>[...new Set(text.split(/[,;\s]+/).filter(Boolean))];
const payload=computed(()=>rows.value.map(d=>({id:d.id,name:d.name.trim(),prefixes:prefixes(d.text),kind:d.kind})));
const dirty=computed(()=>!!baseline.value&&JSON.stringify(payload.value)!==baseline.value);
const issues=computed(()=>prefixIssues(payload.value));
const invalid=computed(()=>payload.value.some(d=>!d.name||d.name.length>64||d.prefixes.some(p=>!/^\d{1,32}$/.test(p)))||new Set(payload.value.map(d=>d.name)).size!==rows.value.length||issues.value.some(i=>i.kind==='duplicate'));
watch([dirty,newName,newPrefixes],()=>emit('dirty',dirty.value||!!newName.value.trim()||!!newPrefixes.value.trim()));
function accept(s:NumberingState){rows.value=s.directions.map(d=>({id:d.id,name:d.name,kind:d.kind,text:d.prefixes.join(', ')}));version.value=s.direction_version;baseline.value=JSON.stringify(payload.value);}
async function load(){accept(await api<NumberingState>('GET','/api/numbering/workspace'));}
async function command(fn:()=>Promise<void>){if(busy.value)return;busy.value=true;error.value='';info.value='';try{await fn();}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
async function save(){await command(async()=>{accept(await api<NumberingState>('PUT','/api/numbering/directions',{version:version.value,directions:payload.value}));info.value='Направления и порядок сохранены';});}
async function discard(){if(confirm('Отменить несохранённые изменения направлений?'))await command(load);}
function beginDrag(event:DragEvent,index:number){drag.value=index;event.dataTransfer?.setData('text/plain',String(index));if(event.dataTransfer)event.dataTransfer.effectAllowed='move';}
function move(from:number,to:number){rows.value=moveDirection(rows.value,from,to);}
function drop(to:number){if(drag.value>=0&&!busy.value)move(drag.value,to);drag.value=-1;}
async function add(){await command(async()=>{await api('POST','/api/directions',{name:newName.value,prefixes:prefixes(newPrefixes.value),sort_order:rows.value.length+1});newName.value='';newPrefixes.value='';await load();});}
async function remove(id:number,name:string){if(confirm(`Удалить «${name}»? Права на это направление будут удалены из профилей.`))await command(async()=>{await api('DELETE',`/api/directions/${id}`);await load();});}
onMounted(()=>command(load));
</script>
<style scoped>
.save-bar,.order{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.save-bar{margin:14px 0;position:sticky;top:0;background:var(--surface);padding:10px;z-index:3;border:1px solid var(--border);border-radius:8px}.save-bar span{flex:1}.order{min-width:170px}.order button{padding:4px 8px;min-height:30px}.order button[draggable]{cursor:grab}td input{width:100%;min-width:130px}td small{display:block}.add-form{padding:16px;display:flex;flex-wrap:wrap;gap:12px;align-items:end;margin-top:18px}.add-form h3,.add-form small{width:100%;margin:0}.add-form .field{flex:1;min-width:170px}details{margin:16px 0}summary{cursor:pointer}
</style>
