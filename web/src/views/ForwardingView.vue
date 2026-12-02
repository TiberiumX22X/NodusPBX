<template>
  <header class="head"><div><h1>Переадресация</h1><div class="muted sub">Все условия сотрудника в одной строке. Периоды — по времени станции.</div></div></header>
  <div class="bar left">
    <input v-model="q" type="search" aria-label="Поиск" placeholder="Имя, номер или назначение" title="Поиск по сотруднику и номеру назначения" />
    <select v-model="status" aria-label="Состояние" title="Отбор сотрудников по состоянию правил"><option value="">Настроенные номера</option><option value="active">Есть действующие правила</option><option value="scheduled">Ожидают начала</option><option value="ended">Закончились</option><option value="off">Есть отключённые</option><option value="external">На внешний номер</option></select>
    <button class="primary end" title="Настроить одно условие сразу нескольким сотрудникам" :disabled="!loaded" @click="open(null)">Добавить переадресацию</button>
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div><div v-if="note" role="status" class="ok-note">{{ note }}</div>
  <section class="card scroll">
    <table><thead><tr><th>Сотрудник</th><th v-for="c in CONDITIONS" :key="c.value">{{ c.label }}</th><th>Управление</th></tr></thead>
      <tbody><tr v-for="e in visible" :key="e.id">
        <td><strong class="mono">{{ e.number }}</strong><div>{{ e.name }}</div></td>
        <td v-for="c in CONDITIONS" :key="c.value"><button class="rule" :title="`Настроить ${c.label.toLowerCase()} для ${e.number}`" @click="open(e.id,c.value)">
          <template v-if="rule(e.id,c.value)"><span>→ {{ destination(rule(e.id,c.value)!) }}</span><small :class="{ muted: rule(e.id,c.value)!.status !== 'active' }">{{ rule(e.id,c.value)!.status_label }}</small><small>{{ period(rule(e.id,c.value)!) }}</small><small v-if="c.value !== 'always' && unconditional(e.id)" class="priority">Есть правило «Все звонки»</small></template><span v-else class="muted">Не настроено</span>
        </button></td>
        <td><button class="mini" :title="`Открыть все условия ${e.number}`" @click="open(e.id)">Настроить</button><button class="mini" :title="`Отключить все правила ${e.number}, сохранив настройки`" :disabled="busy || !rows.some(r=>r.extension_id===e.id && (r.enabled || r.temporary))" @click="disableAll(e)">Отключить все</button></td>
      </tr><tr v-if="!visible.length"><td colspan="6" class="muted">{{ loaded ? 'Переадресаций нет. Нажмите «Добавить переадресацию»' : 'Загрузка…' }}</td></tr></tbody>
    </table>
  </section>
  <dialog ref="dlg" class="forward-panel" @cancel.prevent="close" @close="opened=false">
    <form @submit.prevent="save">
      <div class="panel-head"><h2>{{ selected ? `${selected.number} · ${selected.name}` : 'Переадресация нескольким сотрудникам' }}</h2><button type="button" title="Закрыть настройки" :disabled="busy" @click="close">Закрыть</button></div>
      <fieldset :disabled="busy">
        <fieldset v-if="!selected" class="grp"><legend>Сотрудники</legend>
          <input v-model="pick" aria-label="Найти сотрудника" title="Отобрать сотрудников по имени или номеру" placeholder="Номер или имя" />
          <div class="pick"><label v-for="e in pickList" :key="e.id" class="chk"><input v-model="form.extension_ids" type="checkbox" :value="e.id" :title="`Выбрать ${e.number}`" />{{ e.number }} · {{ e.name }}</label></div><div class="muted">Выбрано: {{ form.extension_ids.length }}</div>
        </fieldset>
        <nav v-if="selected" class="condition-tabs" aria-label="Условие переадресации"><button v-for="c in CONDITIONS" :key="c.value" type="button" :class="{primary:form.condition===c.value}" :aria-pressed="form.condition===c.value" :title="`Настроить условие ${c.label.toLowerCase()}`" @click="changeCondition(c.value)">{{ c.label }}</button></nav>
        <label v-else class="field">Условие<select v-model="form.condition" title="Когда направлять звонок на другое назначение"><option v-for="c in CONDITIONS" :key="c.value" :value="c.value">{{ c.label }}</option></select></label>
        <p v-if="selected && form.condition!=='always' && unconditional(selected.id)" class="alert">Есть действующее правило «Все звонки». Условные правила сохраняются, но используются только если безусловная переадресация не сформировала маршрут.</p>
        <p v-if="form.condition==='unavailable'" class="muted">Недоступен — аппарат не зарегистрирован или АТС отметила потерю связи. До обнаружения обрыва возможен результат «Не отвечает».</p>
        <p v-if="form.condition==='no_answer'" class="muted">Пустое время ожидания — общая настройка станции.</p>
        <p v-if="editRow?.temporary" class="alert">Задано временное замещение до {{ editRow.temporary.ends_at }}. После окончания вернётся исходное правило.<button type="button" title="Отменить замещение и вернуть исходное правило" @click="cancelTemporary">Отменить замещение</button></p>
        <label class="chk"><input v-model="form.temporary_mode" type="checkbox" title="Сохранить исходное правило и временно заменить его до указанного окончания" />Временное замещение с возвратом прежних настроек</label>
        <label v-if="form.condition==='no_answer'" class="field">Ожидание ответа, секунд<input v-model.number="form.timeout_seconds" type="number" min="5" max="600" title="От 5 до 600 секунд; пусто — общее время станции" /></label>
        <div class="dates"><label class="field">Начало, время станции<input v-model="form.starts_at" type="datetime-local" title="Точное местное время начала; пусто — сразу" /></label><label class="field">Окончание, время станции<input v-model="form.ends_at" type="datetime-local" :required="form.temporary_mode" title="В этот момент правило перестанет действовать; обязательно для замещения" /></label></div>
        <label class="chk"><input v-model="form.enabled" type="checkbox" title="Включить правило; выключенное сохраняет все параметры" />Включено</label>
        <label class="field">Куда<select v-model="form.dest_type" title="Тип назначения"><option value="extension">Добавочный</option><option value="ring_group">Группа вызова</option><option value="external">Внешний номер</option></select></label>
        <template v-if="form.dest_type!=='external'">
          <input v-model="targetQuery" aria-label="Поиск назначения" title="Найти назначение по имени или номеру" placeholder="Поиск назначения" />
          <label class="field">Назначение<select v-model.number="form.dest_id" title="Выберите номер назначения" required><option :value="0" disabled>Выберите</option><option v-for="t in targets" :key="t.id" :value="t.id">{{ t.number }} · {{ t.name }}</option></select></label>
        </template>
        <template v-else><label class="field">Внешний номер<input v-model="form.dest_number" inputmode="tel" title="Номер в формате набора с телефона" required /></label><p class="alert">Вызов может быть платным. Используются права переадресуемого сотрудника.</p></template>
        <div class="dates"><label class="field">С даты<input v-model="form.starts_on" type="date" title="Пусто — действует сразу" /></label><label class="field">По дату включительно<input v-model="form.ends_on" type="date" title="Пусто — без срока окончания" /></label></div>
        <label class="field">Комментарий<input v-model="form.note" maxlength="255" title="Например: отпуск или замещение" /></label>
        <p class="summary">{{ summary }}</p>
        <p v-if="dirty" class="muted" role="status">Есть несохранённые изменения</p>
        <section v-if="preview" class="preview" aria-label="Результат проверки">
          <strong>{{ preview.ok ? 'Настройки проверены' : 'Нужно исправить настройки' }}</strong>
          <div v-for="item in preview.items" :key="item.extension_id"><b>{{ item.number }}</b><span v-if="item.previous"> — будет заменено: {{ item.previous.condition_label }}, → {{ destination(item.previous) }}, {{ period(item.previous) }}</span><span v-else> — новое правило</span><div v-for="msg in item.errors" :key="msg" class="alert">{{ msg }}</div><div v-for="msg in item.warnings" :key="msg" class="muted">{{ msg }}</div></div>
          <p class="muted">{{ preview.note }}</p>
        </section>
        <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
        <div class="panel-actions"><button type="button" title="Проверить назначение и права без звонка и сохранения" @click="check">Проверить настройку</button><button class="primary" title="Сначала показать проверку, затем сохранить с подтверждением замены">{{ preview?.ok ? "Сохранить" : "Проверить перед сохранением" }}</button></div>
        <div v-if="editRow" class="panel-actions"><button type="button" title="Сохранить правило выключенным" :disabled="!editRow.enabled" @click="disableCurrent">Отключить правило</button><button type="button" class="danger" title="Удалить это условие и его настройки" @click="remove">Удалить правило</button></div>
      </fieldset>
    </form>
  </dialog>
</template>
<script setup lang="ts">
import {computed,onMounted,reactive,ref,watch} from 'vue';
import {api,type ForwardRow} from '../api';
import {dateOnly as date} from '../format';
import {useUnsavedChanges} from '../unsavedChanges';
type Person={id:number;number:string;name:string};
type Preview={ok:boolean;note:string;items:{extension_id:number;number:string;replace:boolean;previous:ForwardRow|null;errors:string[];warnings:string[]}[]};
const CONDITIONS=[{value:'always',label:'Все звонки'},{value:'busy',label:'Если занят'},{value:'no_answer',label:'Нет ответа'},{value:'unavailable',label:'Недоступен'}];
const rows=ref<ForwardRow[]>([]),extensions=ref<Person[]>([]),groups=ref<Person[]>([]);
const q=ref(''),status=ref(''),pick=ref(''),targetQuery=ref(''),error=ref(''),note=ref(''),dlgError=ref('');
const loaded=ref(false),busy=ref(false),opened=ref(false),selectedId=ref<number|null>(null),dlg=ref<HTMLDialogElement|null>(null),preview=ref<Preview|null>(null),original=ref('');
const form=reactive({extension_ids:[] as number[],condition:'always',dest_type:'extension',dest_id:0,dest_number:'',starts_on:'',ends_on:'',enabled:true,note:'',starts_at:'',ends_at:'',timeout_seconds:'' as number|string,temporary_mode:false});
const selected=computed(()=>extensions.value.find(e=>e.id===selectedId.value));
const rule=(id:number,condition:string)=>rows.value.find(r=>r.extension_id===id&&r.condition===condition);
const unconditional=(id:number)=>rule(id,'always')?.status==='active';
const editRow=computed(()=>selectedId.value ? rule(selectedId.value,form.condition) : undefined);
const dirty=computed(()=>opened.value&&JSON.stringify(form)!==original.value);
useUnsavedChanges(computed(()=>dirty.value||busy.value));
watch(form,()=>{preview.value=null;dlgError.value='';});
const destination=(r:ForwardRow)=>`${(r.effective_target??r.target).number??'Назначение удалено'}${(r.effective_target??r.target).name?' · '+(r.effective_target??r.target).name:''}`;
const period=(r:ForwardRow)=>r.temporary_active?`Замещение до ${r.temporary?.ends_at.replace('T',' ')}`:r.starts_at||r.ends_at?`${r.starts_at?'с '+r.starts_at.replace('T',' '):''} ${r.ends_at?'до '+r.ends_at.replace('T',' '):''}`:r.starts_on||r.ends_on?`${r.starts_on?'с '+date(r.starts_on):''} ${r.ends_on?'по '+date(r.ends_on):''}`:'без срока';
const match=(e:Person,s:string)=>`${e.number} ${e.name}`.toLowerCase().includes(s.toLowerCase().trim());
const visible=computed(()=>extensions.value.filter(e=>{
  const rr=rows.value.filter(r=>r.extension_id===e.id);
  const search=match(e,q.value)||rr.some(r=>`${r.target.number??''} ${r.target.name??''}`.toLowerCase().includes(q.value.toLowerCase().trim()));
  return rr.length>0&&search&&(!status.value||(status.value==='none'?!rr.length:status.value==='external'?rr.some(r=>r.external):rr.some(r=>r.status===status.value)));
}));
const pickList=computed(()=>extensions.value.filter(e=>match(e,pick.value)));
const targets=computed(()=>(form.dest_type==='extension'?extensions.value:groups.value).filter(e=>(e.id===form.dest_id||match(e,targetQuery.value))&&!(form.dest_type==='extension'&&form.extension_ids.includes(e.id))));
const summary=computed(()=>{
  const target=form.dest_type==='external'?form.dest_number:(form.dest_type==='extension'?extensions.value:groups.value).find(e=>e.id===form.dest_id)?.number;
  return `${form.enabled?'Правило включено':'Правило сохранится выключенным'}: ${CONDITIONS.find(c=>c.value===form.condition)?.label.toLowerCase()} → ${target||'выберите назначение'}. ${form.starts_on?'С '+date(form.starts_on)+'. ':''}${form.ends_on?'По '+date(form.ends_on)+' включительно.':'Без срока окончания.'} ${form.starts_at?"Начало: "+form.starts_at.replace("T"," "):""} ${form.ends_at?"Окончание: "+form.ends_at.replace("T"," "):""} ${form.temporary_mode?"После окончания вернётся исходное правило.":""}`;
});
function body(){return {starts_at:form.starts_at||null,ends_at:form.ends_at||null,timeout_seconds:form.timeout_seconds===''?null:Number(form.timeout_seconds),temporary_mode:form.temporary_mode,condition:form.condition,dest_type:form.dest_type,dest_id:form.dest_type==='external'?null:form.dest_id||null,dest_number:form.dest_type==='external'?form.dest_number:null,starts_on:form.starts_on||null,ends_on:form.ends_on||null,enabled:form.enabled,note:form.note||null};}
async function load(){rows.value=await api<ForwardRow[]>('GET','/api/forwards');}
function fill(condition:string){
  const r=selectedId.value?rule(selectedId.value,condition):undefined;
  Object.assign(form,{extension_ids:selectedId.value?[selectedId.value]:[],condition,dest_type:r?.dest_type??'extension',dest_id:r?.dest_id??0,dest_number:r?.dest_number??'',starts_on:r?.starts_on??'',ends_on:r?.ends_on??'',enabled:r?.enabled??true,note:r?.note??'',starts_at:r?.starts_at?.slice(0,16)??'',ends_at:r?.ends_at?.slice(0,16)??'',timeout_seconds:r?.timeout_seconds??'',temporary_mode:false});
  targetQuery.value='';original.value=JSON.stringify(form);preview.value=null;dlgError.value='';
}
function open(id:number|null,condition='always'){selectedId.value=id;pick.value='';fill(condition);opened.value=true;dlg.value?.showModal();}
function close(){if(busy.value)return;if(dirty.value&&!confirm('Закрыть без сохранения изменений?'))return;opened.value=false;dlg.value?.close();}
function changeCondition(c:string){if(c===form.condition)return;if(dirty.value&&!confirm('Сменить условие без сохранения изменений?'))return;fill(c);}
async function validate(){preview.value=await api<Preview>('POST','/api/forwards/preview',{...body(),extension_ids:form.extension_ids});return preview.value;}
async function check(){busy.value=true;dlgError.value='';try{await validate();}catch(e){dlgError.value=(e as Error).message;}finally{busy.value=false;}}
async function save(){
  busy.value=true;dlgError.value='';
  try{
    // Первое нажатие показывает результат проверки до любого изменения.
    if(!preview.value){await validate();return;}
    if(!preview.value.ok)return;
    if(preview.value.items.some(i=>i.replace)&&!confirm(`Заменить существующие правила: ${preview.value.items.filter(i=>i.replace).map(i=>i.number).join(', ')}?`))return;
    if(editRow.value)await api('PUT',`/api/forwards/${editRow.value.id}`,body());
    else await api('POST','/api/forwards',{...body(),extension_ids:form.extension_ids});
    original.value=JSON.stringify(form);note.value='Переадресация сохранена';await load();opened.value=false;dlg.value?.close();
  }catch(e){dlgError.value=(e as Error).message;}finally{busy.value=false;}
}
async function disableCurrent(){
  if(!editRow.value||!confirm('Отключить правило, сохранив его настройки?'))return;
  busy.value=true;try{const r=editRow.value;await api('PUT',`/api/forwards/${r.id}`,{...r,enabled:false});await load();fill(form.condition);note.value='Правило отключено';}catch(e){dlgError.value=(e as Error).message;}finally{busy.value=false;}
}
async function cancelTemporary(){
  if(!editRow.value||!confirm('Отменить замещение и вернуть исходное правило?'))return;
  busy.value=true;try{await api('PUT',`/api/forwards/${editRow.value.id}`,{...body(),cancel_temporary:true,temporary_mode:false});await load();fill(form.condition);}catch(e){dlgError.value=(e as Error).message;}finally{busy.value=false;}
}
async function remove(){
  if(!editRow.value||!confirm('Удалить правило вместе с его настройками?'))return;
  busy.value=true;try{await api('DELETE',`/api/forwards/${editRow.value.id}`);await load();fill(form.condition);note.value='Правило удалено';}catch(e){dlgError.value=(e as Error).message;}finally{busy.value=false;}
}
async function disableAll(e:Person){
  if(!confirm(`Отключить все переадресации ${e.number}, сохранив настройки?`))return;
  busy.value=true;error.value='';try{await api('POST',`/api/forwards/extension/${e.id}/disable`,{});await load();note.value=`Переадресации ${e.number} отключены`;}catch(err){error.value=(err as Error).message;}finally{busy.value=false;}
}
onMounted(async()=>{
  try{const [rr,catalog]=await Promise.all([api<ForwardRow[]>('GET','/api/forwards'),api<{extensions:Person[];groups:Person[]}>('GET','/api/forwards/catalog')]);rows.value=rr;extensions.value=catalog.extensions;groups.value=catalog.groups;loaded.value=true;
    const id=Number(new URLSearchParams(location.hash.split('?')[1]).get('extension'));if(extensions.value.some(e=>e.id===id))open(id);
  }catch(e){error.value=(e as Error).message;}
});
</script>
<style scoped>
.rule{display:block;width:100%;text-align:left;border:0;background:transparent;padding:8px;white-space:normal;min-width:130px}.rule small{display:block;margin-top:4px;font-size:12px}.priority{color:var(--warn,#9a6500)}
.forward-panel{position:fixed;inset:0 0 0 auto;margin:0;width:min(640px,100%);max-width:100%;height:100dvh;max-height:100dvh;border:0;border-left:1px solid var(--border);padding:24px;overflow:auto;background:var(--surface);color:var(--text,#111)}
.forward-panel::backdrop{background:#0005}.panel-head{display:flex;align-items:start;gap:12px;justify-content:space-between}.panel-head h2{margin:0 0 20px}.forward-panel fieldset{border:0;padding:0;margin:0;min-width:0}.forward-panel .grp{border:1px solid var(--border);padding:12px;margin-bottom:16px}.pick{max-height:200px;overflow:auto;margin:12px 0}.chk{display:flex;align-items:center;gap:8px;margin:8px 0}.condition-tabs,.panel-actions{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}.dates{display:grid;grid-template-columns:1fr 1fr;gap:12px}.summary,.preview{border-top:1px solid var(--border);padding-top:16px}.preview>div{margin:12px 0}.field{margin:12px 0}.field input,.field select{width:100%}
@media(max-width:600px){.forward-panel{padding:16px}.dates{grid-template-columns:1fr}}
</style>
