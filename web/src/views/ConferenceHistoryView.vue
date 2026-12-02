<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div class="head"><div><p>Запуски, приглашения и подключения с телефона.</p><p class="muted small">История собирается с момента установки этого обновления. Записи появляются после завершения и обработки конференции.</p></div><div class="bar"><select v-model.number="roomId" title="Отобрать историю по комнате" @change="offset=0; load()"><option :value="0">Все комнаты</option><option v-for="r in rooms" :key="r.id" :value="r.id">{{ r.number }} · {{ r.name }}</option></select><button title="Обновить историю и наличие записей" :disabled="busy" @click="load">Обновить</button></div></div>
  <section v-for="r in rows" :key="r.id" class="card history-row">
    <header><div><strong>{{ r.title }}</strong><p>{{ r.room_number }} · {{ r.room_name }} · {{ formatTime(r.started_at) }}</p></div><span>{{ sourceNames[r.source] ?? r.source }}</span></header>
    <p :class="['small', {alert: ['failed','missed','starting'].includes(r.state)}]">{{ r.source === 'phone' ? 'Вызов в комнату' : stateNames[r.state] ?? r.state }}{{ r.note ? ` · ${r.note}` : '' }}</p>
    <details v-if="r.calls.length"><summary>Участники и результаты ({{ r.calls.length }})</summary><div class="scroll"><table><thead><tr><th>Вызов</th><th>Результат</th><th>Разговор</th><th>Запись</th></tr></thead><tbody><tr v-for="c in r.calls" :key="c.id"><td>{{ c.caller }} → {{ c.callee }}</td><td>{{ c.answered_at && !c.ended_at ? 'Подключён' : callNames[c.disposition] ?? c.disposition }}<small v-if="c.reason" class="muted reason">{{ c.reason }}</small></td><td>{{ Math.floor(c.billsec/60) }} мин {{ c.billsec%60 }} с</td><td><template v-if="c.recording_id && can('recordings.listen')"><audio controls preload="none" :src="`/api/recordings/${c.recording_id}/audio`" :aria-label="`Запись конференции ${r.room_number}`"></audio><a title="Скачать запись конференции" :href="`/api/recordings/${c.recording_id}/audio?download=1`" download>Скачать</a></template><span v-else class="muted">—</span></td></tr></tbody></table></div></details>
  </section>
  <p v-if="!busy && !rows.length" class="muted">В выбранной истории пока нет конференций</p>
  <div class="bar"><span class="muted">Всего: {{ total }}</span><button title="Предыдущая страница истории" :disabled="busy || offset===0" @click="offset-=20; load()">Назад</button><button title="Следующая страница истории" :disabled="busy || offset+20>=total" @click="offset+=20; load()">Дальше</button></div>
</template>
<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { api, type RoomRow } from '../api';
import { can, formatTime } from '../session';
import { callNames, sourceNames, stateNames, type ConferenceRun } from '../conferences';
const rows=ref<ConferenceRun[]>([]),rooms=ref<RoomRow[]>([]),roomId=ref(0),offset=ref(0),total=ref(0),busy=ref(false),error=ref('');
let sequence=0;
async function load(){ const seq=++sequence; busy.value=true; error.value=''; try {const d=await api<{items:ConferenceRun[];total:number}>('GET',`/api/conference-history?limit=20&offset=${offset.value}${roomId.value?`&room_id=${roomId.value}`:''}`); if(seq===sequence){rows.value=d.items;total.value=d.total;}}catch(e){if(seq===sequence)error.value=(e as Error).message;}finally{if(seq===sequence)busy.value=false;} }
onMounted(async()=>{try{rooms.value=await api<RoomRow[]>('GET','/api/conference-rooms');}catch(e){error.value=(e as Error).message;}await load();});
</script>
<style scoped>
.bar,header { display:flex; flex-wrap:wrap; gap:10px; align-items:center; }header { justify-content:space-between; }header p { margin:6px 0; color:var(--muted); }.history-row { padding:18px; margin-bottom:12px; }summary { cursor:pointer; }.reason { display:block; }audio { max-width:240px; height:32px; vertical-align:middle; margin-right:8px; }
</style>
