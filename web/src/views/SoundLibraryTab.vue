<template>
  <div v-if="error" class="alert" role="alert">{{ error }}</div><div v-if="note" class="ok-note" role="status">{{ note }}</div>
  <div class="bar"><button title="Назначения звуков по событиям" :class="{primary:mode==='events'}" @click="mode='events'">События и сообщения</button><button title="Все файлы пакета и собственные записи" :class="{primary:mode==='catalog'}" @click="mode='catalog'">Каталог звуков ({{ data.items.length }})</button></div>
  <p class="muted">Звуки выбираются из фактически загруженного пакета. Описания обозначают назначение, точный текст проверяйте прослушиванием. Изменения действуют для новых вызовов; конференция может сохранить профиль до завершения комнаты.</p>
  <div v-if="data.missing.length" class="alert">Отсутствуют выбранные файлы: {{ data.missing.map(m=>`${eventName(m.key)}: ${m.value}`).join('; ') }}. Выберите замену или верните стандартный вариант.</div>
  <template v-if="mode==='events'">
    <div class="bar"><select v-model="group" title="Категория событий" aria-label="Категория событий"><option value="">Все категории</option><option v-for="c in categories" :key="c">{{ c }}</option></select><button title="Предложить найденные штатные файлы; изменения ещё не сохраняются" @click="suggest">Предложить соответствия</button></div>
    <section class="card scroll"><table><thead><tr><th>Событие</th><th>Выбранный звук</th><th>Действия</th></tr></thead><tbody><tr v-for="e in filteredEvents" :key="e.key"><td>{{ e.label }}<div class="muted small">{{ e.category }}</div></td><td>{{ nameOf(values[e.key]||'') }}<div v-if="e.default" class="muted small">Штатный: {{ e.default }}</div></td><td class="actions"><button class="mini" :title="`Выбрать звук: ${e.label}`" @click="choose(e)">Выбрать</button><button class="mini" title="Прослушать выбранную запись без звонка" :disabled="!values[e.key]||values[e.key]==='silent'" @click="listen(values[e.key])">Прослушать</button><button class="mini" title="Вернуть штатное поведение; сохраните изменения" @click="values[e.key]=''">Сбросить</button></td></tr></tbody></table></section>
    <label class="field">Интервал периодического сообщения очередей, секунд<input v-model.number="periodic" type="number" min="15" max="600" title="От 15 до 600 секунд; используется, если выбрано периодическое сообщение" /></label>
    <p v-if="dirty" role="status" class="muted">Есть несохранённые изменения</p><button class="primary" title="Сохранить назначения; отсутствующие файлы необходимо заменить" :disabled="busy||!loaded" @click="save">Сохранить назначения</button>
  </template>
  <template v-else>
    <div class="bar"><input v-model="q" type="search" title="Поиск по имени файла, описанию или месту использования" aria-label="Поиск звука" placeholder="Имя файла или назначение" /><select v-model="source" title="Источник звуков" aria-label="Источник"><option value="">Все источники</option><option>Пакет Asterisk</option><option>Мои файлы</option></select></div>
    <section class="card scroll"><table><thead><tr><th>Файл</th><th>Описание</th><th>Использование</th><th>Действия</th></tr></thead><tbody><tr v-for="item in matching.slice(0,limit)" :key="item.value"><td>{{ item.name }}<div class="muted small">{{ item.source }} · {{ item.formats.join(', ') }}</div></td><td>{{ item.description }}<div class="muted small">{{ item.category }}</div></td><td>{{ item.used_by.join(', ')||'Нет назначений в библиотеке' }}</td><td><button class="mini" title="Прослушать в браузере без звонка" @click="listen(item.value)">Прослушать</button><button v-if="item.value.startsWith('pack:')" class="mini" title="Создать собственную WAV-копию для выбора в IVR и оповещениях" :disabled="busy" @click="copy(item)">В мои файлы</button></td></tr><tr v-if="!matching.length"><td colspan="4">Файлы не найдены. Загрузите языковой пакет или собственные записи.</td></tr></tbody></table></section>
    <button v-if="matching.length>limit" title="Показать ещё сто записей каталога" @click="limit+=100">Показать ещё ({{ matching.length-limit }})</button>
  </template>
  <div v-if="audio"><div class="muted">{{ audioName }}</div><audio :key="audio" :src="audio" controls autoplay @error="error='Не удалось прослушать файл. Для некоторых форматов нужен ffmpeg; проверьте наличие файла.'"></audio></div>
  <dialog ref="dlg" class="dlg" aria-label="Выбор звука"><div class="form"><h2>{{ picking?.label }}</h2><input v-model="pickQ" type="search" title="Поиск по имени и описанию" aria-label="Поиск в пакете" placeholder="Имя или описание" /><button title="Вернуть стандартное поведение Asterisk" @click="set('')">По умолчанию Asterisk</button><button v-if="picking?.optional" title="Проигрывать короткую тишину вместо сообщения" @click="set('silent')">Не проигрывать сообщение</button><div class="picker"><div v-for="item in pickItems.slice(0,pickLimit)" :key="item.value" class="bar"><button :title="`Назначить ${item.name}`" @click="set(item.value)">{{ item.name }} · {{ item.description }}</button><button title="Прослушать перед выбором" @click="listen(item.value)">▶</button></div></div><button v-if="pickItems.length>pickLimit" title="Показать ещё сто результатов выбора" @click="pickLimit+=100">Показать ещё</button><audio v-if="audio" :key="audio" :src="audio" controls></audio><button title="Закрыть без выбора" @click="dlg?.close()">Закрыть</button></div></dialog>
</template>
<script setup lang="ts">
import {computed,onMounted,reactive,ref} from 'vue';
import {api} from '../api';
import {useUnsavedChanges} from '../unsavedChanges';
type Event={key:string;label:string;category:string;default:string;optional:boolean};
type Item={value:string;name:string;description:string;category:string;source:string;formats:string[];used_by:string[]};
type Data={periodic_seconds?:number;events:Event[];items:Item[];assignments:Record<string,string>;missing:{key:string;value:string}[]};
const data=ref<Data>({events:[],items:[],assignments:{},missing:[]}),values=reactive<Record<string,string>>({});
const periodic=ref(60),originalPeriodic=ref(60);
const mode=ref('events'),group=ref(''),source=ref(''),q=ref(''),pickQ=ref(''),error=ref(''),note=ref(''),audio=ref(''),audioName=ref(''),busy=ref(false),loaded=ref(false),original=ref('');
const limit=ref(100),pickLimit=ref(100);
const picking=ref<Event|null>(null),dlg=ref<HTMLDialogElement|null>(null);
const dirty=computed(()=>loaded.value&&(JSON.stringify(values)!==original.value||periodic.value!==originalPeriodic.value));useUnsavedChanges(computed(()=>dirty.value||busy.value));
const categories=computed(()=>[...new Set(data.value.events.map(e=>e.category))]);
const filteredEvents=computed(()=>data.value.events.filter(e=>!group.value||e.category===group.value));
const match=(i:Item,s:string)=>`${i.name} ${i.description} ${i.used_by.join(' ')}`.toLowerCase().includes(s.toLowerCase().trim());
const matching=computed(()=>data.value.items.filter(i=>(!source.value||i.source===source.value)&&match(i,q.value)));
const pickItems=computed(()=>data.value.items.filter(i=>match(i,pickQ.value)));
const nameOf=(v:string)=>v==='silent'?'Не проигрывать':v?data.value.items.find(i=>i.value===v)?.name??v:'По умолчанию Asterisk';
const eventName=(k:string)=>data.value.events.find(e=>e.key===k)?.label??k;
function accept(d:Data){periodic.value=d.periodic_seconds??60;originalPeriodic.value=periodic.value;data.value=d;Object.keys(values).forEach(k=>delete values[k]);Object.assign(values,d.assignments);original.value=JSON.stringify(values);loaded.value=true;}
onMounted(async()=>{try{accept(await api<Data>('GET','/api/sound-library'));}catch(e){error.value=(e as Error).message;}});
function choose(e:Event){pickLimit.value=100;picking.value=e;pickQ.value='';dlg.value?.showModal();}
function set(v:string){if(picking.value)values[picking.value.key]=v;dlg.value?.close();}
function listen(v:string){audioName.value=nameOf(v);audio.value=v.startsWith('pack:')?'/api/sound-pack/audio?name='+encodeURIComponent(v.slice(5)):'/api/sounds/'+encodeURIComponent(v.slice(4))+'/audio';}
function suggest(){for(const e of data.value.events){if(!values[e.key]&&e.default&&data.value.items.some(i=>i.value==='pack:'+e.default))values[e.key]='pack:'+e.default;}note.value='Предложены только найденные файлы. Прослушайте и сохраните изменения.';}
async function save(){busy.value=true;error.value='';try{accept(await api<Data>('PUT','/api/sound-library',{assignments:values,periodic_seconds:periodic.value}));note.value='Назначения сохранены';}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
async function copy(i:Item){if(!confirm(`Создать WAV-копию «${i.name}» в своих файлах?`))return;busy.value=true;try{await api('POST','/api/sound-library/import?name='+encodeURIComponent(i.value.slice(5)),{});const d=await api<Data>('GET','/api/sound-library');data.value.items=d.items;note.value='Копия добавлена в «Файлы» и доступна для IVR и оповещений';}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
</script>
<style scoped>
.picker{max-height:50vh;overflow:auto}.picker .bar{flex-wrap:nowrap}.picker .bar>button:first-child{flex:1;text-align:left}audio{max-width:100%}
</style>
