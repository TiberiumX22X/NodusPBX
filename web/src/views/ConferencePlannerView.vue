<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <p v-if="info" role="status">{{ info }}</p>
  <template v-if="mode === 'templates'">
    <div class="head"><p class="muted">Шаблон сохраняет комнату и выбранных сотрудников. Его можно запустить сразу или по расписанию.</p><button title="Создать шаблон конференции с комнатой и составом участников" :disabled="busy" @click="editTemplate()">Создать шаблон</button></div>
    <section v-if="editingTemplate" class="card editor">
      <form @submit.prevent="saveTemplate">
        <h2>{{ templateId ? 'Изменить шаблон' : 'Новый шаблон' }}</h2>
        <label class="field">Название<input v-model="form.name" title="Название совещания, до 128 символов" maxlength="128" required :disabled="busy" /></label>
        <label class="field">Комната<select v-model.number="form.room_id" title="Комната для запуска конференции" required :disabled="busy"><option :value="0" disabled>Выберите комнату…</option><option v-for="r in rooms" :key="r.id" :value="r.id">{{ r.number }} · {{ r.name }}{{ r.enabled ? '' : ' (выключена)' }}</option></select></label>
        <label class="field">Добавить состав из группы<select v-model.number="groupId" title="Добавить участников сохранённой группы в шаблон" :disabled="busy" @change="addGroup"><option :value="0">Выберите группу…</option><option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }} · {{ g.members.length }} чел.</option></select></label>
        <p class="muted small">Состав фиксируется при сохранении шаблона. Изменение исходной группы его не меняет.</p>
        <ConferenceMemberPicker v-model="form.member_ids" :members="directory" :disabled="busy" />
        <ConferenceStartModes :disabled="busy" v-model="form.muted_member_ids" :ids="form.member_ids" :members="directory" />
        <div class="bar"><button type="button" title="Отменить изменения шаблона" :disabled="busy" @click="editingTemplate = false">Отмена</button><button class="primary" title="Сохранить комнату и состав шаблона" :disabled="busy || !form.room_id || !form.member_ids.length">Сохранить шаблон</button></div>
      </form>
    </section>
    <div class="template-grid">
      <section v-for="t in templates" :key="t.id" class="card template-card">
        <h2>{{ t.name }}</h2><p>{{ roomLabel(t.room_id) }}</p>
        <p class="muted">{{ t.member_ids.length }} участников: {{ t.member_ids.map(memberLabel).join(', ') }}</p>
        <div class="bar"><button class="primary" title="Позвонить участникам шаблона прямо сейчас" :disabled="busy || !t.room_id" @click="start(t)">Собрать участников</button><button title="Изменить комнату или состав шаблона; изменения будут применяться к будущим запускам расписания" :disabled="busy" @click="editTemplate(t)">Изменить</button><button class="danger" title="Удалить шаблон вместе с его расписаниями" :disabled="busy" @click="removeTemplate(t)">Удалить</button></div>
      </section>
    </div>
    <p v-if="loaded && !templates.length" class="muted">Шаблонов пока нет. Сохраните комнату и состав для регулярных совещаний.</p>
  </template>
  <template v-else>
    <div class="head"><div><p>Станция сама пригласит участников, даже если браузер закрыт.</p><p class="muted small">Часовой пояс станции: {{ session.timezone }}. Опоздавшие более чем на 5 минут запуски пропускаются.</p></div><button title="Добавить автоматический запуск шаблона" :disabled="busy || !templates.length" @click="editSchedule()">Добавить расписание</button></div>
    <p v-if="loaded && !templates.length" class="muted">Сначала создайте шаблон на вкладке «Шаблоны».</p>
    <section v-if="editingSchedule" class="card editor">
      <form @submit.prevent="saveSchedule">
        <h2>{{ scheduleId ? 'Изменить расписание' : 'Новое расписание' }}</h2>
        <label class="field">Шаблон<select v-model.number="scheduleForm.template_id" title="Шаблон с комнатой и списком участников" required :disabled="busy"><option :value="0" disabled>Выберите шаблон…</option><option v-for="t in templates" :key="t.id" :value="t.id">{{ t.name }} · {{ roomLabel(t.room_id) }}</option></select></label>
        <label class="field">Ближайший запуск ({{ scheduleForm.timezone }})<input v-model="localDate" title="Дата и местное время запуска в указанном часовом поясе" type="datetime-local" required :disabled="busy" /></label>
        <label class="field">Повтор<select v-model="scheduleForm.recurrence" title="Однократное, ежедневное или еженедельное совещание" :disabled="busy"><option v-for="(name, key) in repeatNames" :key="key" :value="key">{{ name }}</option></select></label>
        <label class="check"><input v-model="scheduleForm.enabled" title="Выключенное расписание не запускает вызовы" type="checkbox" :disabled="busy" /> Включено</label>
        <p class="muted small">При запуске используется текущий состав шаблона. Длительность конференции не ограничивается расписанием.</p>
        <div class="bar"><button type="button" title="Отменить изменения расписания" :disabled="busy" @click="editingSchedule = false">Отмена</button><button class="primary" title="Сохранить автоматическое приглашение участников" :disabled="busy || !scheduleForm.template_id">Сохранить расписание</button></div>
      </form>
    </section>
    <section class="card scroll"><table aria-label="Расписание конференций"><thead><tr><th>Совещание</th><th>Ближайший запуск</th><th>Повтор</th><th>Состояние / последний запуск</th><th>Действия</th></tr></thead><tbody>
      <tr v-for="s in schedules" :key="s.id"><td>{{ templates.find(t => t.id === s.template_id)?.name ?? 'Шаблон удалён' }}</td><td>{{ scheduleTime(s) }}<small class="muted zone">{{ s.timezone }}</small></td><td>{{ repeatNames[s.recurrence] }}</td><td>{{ s.enabled ? 'Включено' : 'Выключено / выполнено' }}<small class="muted zone">{{ s.last_note || 'Ещё не запускалось' }}</small></td><td><div class="bar"><button title="Изменить дату, повтор или включение расписания" :disabled="busy" @click="editSchedule(s)">Изменить</button><button class="danger" title="Удалить будущие автоматические запуски; текущий разговор продолжится" :disabled="busy" @click="removeSchedule(s)">Удалить</button></div></td></tr>
      <tr v-if="loaded && !schedules.length"><td colspan="5" class="muted">Автоматических запусков пока нет</td></tr>
    </tbody></table></section>
  </template>
</template>
<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue';
import { api, type ConfGroupRow, type RoomRow } from '../api';
import { session } from '../session';
import { repeatNames, type ConferenceMember, type ConferenceSchedule, type ConferenceTemplate } from '../conferences';
import ConferenceStartModes from '../components/ConferenceStartModes.vue';
import ConferenceMemberPicker from '../components/ConferenceMemberPicker.vue';
const props = defineProps<{ mode: 'templates' | 'schedule'; draft?: {roomId: number; members: number[]} }>();
const rooms = ref<RoomRow[]>([]), groups = ref<ConfGroupRow[]>([]), directory = ref<ConferenceMember[]>([]), templates = ref<ConferenceTemplate[]>([]), schedules = ref<ConferenceSchedule[]>([]);
const busy = ref(false), loaded = ref(false), error = ref(''), info = ref('');
const editingTemplate = ref(false), editingSchedule = ref(false), templateId = ref(0), scheduleId = ref(0), groupId = ref(0), localDate = ref('');
const form = reactive({name: '', room_id: 0, member_ids: [] as number[], muted_member_ids: [] as number[]});
watch(()=>form.member_ids, ids=>{form.muted_member_ids=form.muted_member_ids.filter(id=>ids.includes(id));},{deep:true});
const scheduleForm = reactive({template_id: 0, recurrence: 'once', enabled: true, timezone: session.timezone});
const roomLabel = (id: number | null) => { const r = rooms.value.find(r => r.id === id); return r ? `${r.number} · ${r.name}` : 'Комната удалена — измените шаблон'; };
const memberLabel = (id: number) => { const e = directory.value.find(e => e.id === id); return e ? `${e.number} ${e.name}` : `удалённый (${id})`; };
const scheduleTime = (s: ConferenceSchedule) => new Intl.DateTimeFormat('ru-RU', {timeZone: s.timezone, dateStyle: 'short', timeStyle: 'short'}).format(new Date(s.next_run_at));
function asLocal(iso: string, zone: string) {
  const parts = new Intl.DateTimeFormat('en-CA', {timeZone: zone, year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(new Date(iso));
  const p = Object.fromEntries(parts.map(p => [p.type, p.value])); return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
}
async function load() {
  const [r,g,d,t,s] = await Promise.all([api<RoomRow[]>('GET','/api/conference-rooms'),api<ConfGroupRow[]>('GET','/api/conference-groups'),api<ConferenceMember[]>('GET','/api/conference-directory'),api<ConferenceTemplate[]>('GET','/api/conference-templates'),api<ConferenceSchedule[]>('GET','/api/conference-schedules')]);
  rooms.value=r; groups.value=g; directory.value=d; templates.value=t; schedules.value=s; loaded.value=true;
}
async function command(fn: () => Promise<void>) { if (busy.value) return; busy.value=true; error.value=''; info.value=''; try { await fn(); await load(); } catch(e) { error.value=(e as Error).message; } finally {busy.value=false;} }
function editTemplate(t?: ConferenceTemplate) { templateId.value=t?.id??0; groupId.value=0; Object.assign(form,{name:t?.name??'',room_id:t?.room_id??rooms.value[0]?.id??0,member_ids:[...(t?.member_ids??[])],muted_member_ids:[...(t?.muted_member_ids??[])]}); editingTemplate.value=true; }
function addGroup() { const g=groups.value.find(g=>g.id===groupId.value); if(g) {form.member_ids=[...new Set([...form.member_ids,...g.members.map(m=>m.id)])];form.muted_member_ids=[...new Set([...form.muted_member_ids,...g.members.filter(m=>m.start_muted).map(m=>m.id)])];} groupId.value=0; }
async function saveTemplate() { await command(async()=>{ await api(templateId.value?'PUT':'POST',`/api/conference-templates${templateId.value?`/${templateId.value}`:''}`,form); editingTemplate.value=false; info.value='Шаблон сохранён'; }); }
async function removeTemplate(t: ConferenceTemplate) { if(confirm(`Удалить шаблон «${t.name}» и все его расписания?`)) await command(async()=>{await api('DELETE',`/api/conference-templates/${t.id}`); if(templateId.value===t.id) editingTemplate.value=false;}); }
async function start(t: ConferenceTemplate) { if(!confirm(`Собрать участников «${t.name}» в ${roomLabel(t.room_id)}?`)) return; await command(async()=>{ const r=await api<Record<string,number>>('POST',`/api/conference-templates/${t.id}/start`); info.value=`Приглашений: ${r.called}; уже подключены или вызваны: ${r.already_in}; не отправлено: ${r.failed}`; }); }
function editSchedule(s?: ConferenceSchedule) { scheduleId.value=s?.id??0; Object.assign(scheduleForm,{template_id:s?.template_id??templates.value[0]?.id??0,recurrence:s?.recurrence??'once',enabled:s?.enabled??true,timezone:s?.timezone??session.timezone}); localDate.value=asLocal(s?.next_run_at??new Date(Date.now()+3600000).toISOString(),scheduleForm.timezone); editingSchedule.value=true; }
async function saveSchedule() { await command(async()=>{await api(scheduleId.value?'PUT':'POST',`/api/conference-schedules${scheduleId.value?`/${scheduleId.value}`:''}`,{...scheduleForm,next_run_at:localDate.value}); editingSchedule.value=false; info.value='Расписание сохранено';}); }
async function removeSchedule(s: ConferenceSchedule) { if(confirm('Удалить расписание? Будущие вызовы по нему прекратятся.')) await command(async()=>{await api('DELETE',`/api/conference-schedules/${s.id}`); if(scheduleId.value===s.id) editingSchedule.value=false;}); }
onMounted(async()=>{ try {await load(); if(props.draft){ editTemplate(); form.room_id=props.draft.roomId; form.member_ids=[...props.draft.members]; }} catch(e){error.value=(e as Error).message;} });
</script>
<style scoped>
.template-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(min(100%,320px),1fr)); gap:14px; }.template-card,.editor { padding:20px; }.template-card h2 { font-size:1.1rem; margin:0; }.template-card p { overflow-wrap:anywhere; }.bar { display:flex; flex-wrap:wrap; gap:8px; }.editor { max-width:760px; margin-bottom:18px; }.editor form { display:grid; gap:12px; }.zone { display:block; margin-top:5px; }.check { display:flex; align-items:center; gap:8px; }.check input { width:18px; height:18px; min-height:0; }
</style>
