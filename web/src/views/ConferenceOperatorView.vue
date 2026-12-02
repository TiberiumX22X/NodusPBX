<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <p v-if="info" role="status">{{ info }}</p>
  <div class="workspace">
    <aside class="room-list card" aria-label="Комнаты конференций">
      <input v-model="query" title="Найти комнату по номеру или названию" placeholder="Найти комнату" />
      <p class="muted small">Активные комнаты сверху</p>
      <button v-for="r in sorted" :key="r.id" :disabled="busy" :title="`Открыть комнату ${r.number} ${r.name}`" :class="['room-choice', { selected: selected === r.id }]" :aria-pressed="selected === r.id" @click="choose(r.id)">
        <span><strong class="mono">{{ r.number }}</strong> {{ r.name }}</span>
        <small :class="{ active: peopleOf(r.id).length }">{{ live[r.id]?.error ? 'Нет связи' : live[r.id] ? `${peopleOf(r.id).length} участников` : 'Загрузка…' }}</small>
      </button>
      <p v-if="loaded && !rooms.length" class="muted">Нет включённых комнат. Создайте комнату на вкладке «Комнаты».</p>
      <p v-else-if="loaded && !sorted.length" class="muted">Комната не найдена</p>
    </aside>
    <section v-if="room" class="room-detail card">
      <header class="room-head">
        <div><h2>{{ room.number }} · {{ room.name }}</h2><p class="muted">Подключены {{ people.length }} / {{ room.max_participants }} · Звоним {{ ringing.length }} · Не подключены {{ absent.length - ringing.length }}</p></div>
        <span class="muted small">{{ live[selected]?.updated ? `Обновлено ${new Date(live[selected]!.updated).toLocaleTimeString('ru-RU')}` : 'Получаем состояние…' }}</span>
      </header>
      <p v-if="live[selected]?.error" role="alert" class="alert">Нет актуального состояния: {{ live[selected]?.error }}. Команды временно недоступны.</p>
      <div class="toolbar">
        <button title="Выключить микрофоны обычных участников, не меняя микрофоны ведущих" :disabled="blocked || !people.some(p => !p.moderator && !p.muted)" @click="muteAudience">Выключить микрофоны, кроме ведущих</button>
        <button title="Повторить вызов неответившим и занятым; исключить уже вызванных, отказавшихся и недоступных" :disabled="blocked || !retryCount" @click="retry">Перезвонить неответившим ({{ retryCount }})</button>
        <button title="Отменить ожидающие приглашения, сохранив текущий разговор" :disabled="blocked || !ringing.length" @click="cancelInvites">Отменить приглашения</button>
      </div>
      <ConferenceParticipants :people="people" :blocked="blocked" @mute="p => act('mute', {channel:p.channel,muted:!p.muted})" @kick="kick" />
      <details v-if="absent.length" open class="absent"><summary>Приглашённые вне комнаты ({{ absent.length }})</summary>
        <div v-for="a in absent" :key="a.number" class="absent-row"><span><strong>{{ a.number }}</strong> {{ a.name }}</span><span>{{ a.status === 'вызов идёт' ? 'Звоним…' : a.status }}</span><button :title="`Снова пригласить ${a.number} в комнату`" :disabled="blocked || a.status === 'вызов идёт'" @click="callAgain(a.number)">Перезвонить</button></div>
      </details>
      <section class="invite-panel" aria-label="Приглашение участников">
        <h3>Пригласить сотрудников</h3>
        <form class="single-invite" @submit.prevent="inviteNumber">
          <label class="field">Пригласить один номер<input v-model="singleNumber" title="Внутренний номер зарегистрированного добавочного, например 7002" placeholder="Например, 7002" inputmode="numeric" pattern="[0-9]{1,32}" maxlength="32" required :disabled="busy" /></label>
          <label class="single-muted"><input v-model="singleMuted" type="checkbox" title="Пригласить этого участника с выключенным микрофоном" :disabled="busy" /> Войти с выключенным микрофоном</label>
          <button class="primary" title="Позвонить указанному внутреннему номеру и подключить его к текущей комнате" :disabled="blocked || !knownNumber">Пригласить номер</button>
          <small v-if="singleNumber.trim() && !knownNumber" class="muted">Такой внутренний номер не найден. Используйте добавочный станции.</small>
        </form>
        <div class="group-call"><select v-model.number="group" title="Выбрать сохранённую группу участников"><option :value="0">Выберите группу…</option><option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }} · {{ g.members.length }} чел.</option></select><button title="Позвонить выбранной группе; повторные вызовы уже приглашённых не отправляются" :disabled="blocked || !group" @click="callGroup">Позвонить группе</button></div>
        <ConferenceMemberPicker v-model="chosen" :members="directory" :disabled="busy" />
        <div class="toolbar"><button class="primary" title="Позвонить выбранным сотрудникам и подключить ответивших к комнате" :disabled="blocked || !chosen.length" @click="inviteChosen">Пригласить выбранных ({{ chosen.length }})</button><button title="Сохранить выбранный состав и комнату как шаблон запуска" :disabled="busy || !chosen.length" @click="emit('template', room.id, [...chosen])">Сохранить как шаблон</button></div>
      </section>
      <footer class="room-footer"><span class="muted">{{ room.record ? 'Запись включена в настройках комнаты' : 'Запись выключена' }}</span><button class="danger" title="Отключить всех участников и отменить ожидающие приглашения" :disabled="blocked || (!people.length && !ringing.length)" @click="endAll">Завершить конференцию</button></footer>
    </section>
    <section v-else class="card muted">Выберите комнату для управления конференцией</section>
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue';
import { api, type ConfGroupRow, type ConfPerson, type RoomRow } from '../api';
import ConferenceMemberPicker from '../components/ConferenceMemberPicker.vue';
import ConferenceParticipants from '../components/ConferenceParticipants.vue';
import type { ConferenceMember } from '../conferences';
const props = defineProps<{ roomId?: number }>();
const emit = defineEmits<{ template: [roomId: number, members: number[]] }>();
interface Absent { number: string; name: string; status: string }
interface Live { people: ConfPerson[]; absent: Absent[]; updated: number; error: string }
const rooms = ref<RoomRow[]>([]), groups = ref<ConfGroupRow[]>([]), directory = ref<ConferenceMember[]>([]);
const selected = ref(0), query = ref(''), group = ref(0), chosen = ref<number[]>([]);
const singleNumber=ref(''),singleMuted=ref(false);
const knownNumber=computed(()=>directory.value.some(e=>e.number===singleNumber.value.trim()));
const live = reactive<Record<number, Live>>({});
const busy = ref(false), loaded = ref(false), error = ref(''), info = ref('');
let stopped = false, timer: number | undefined, refreshPromise: Promise<void> | undefined;
const room = computed(() => rooms.value.find(r => r.id === selected.value));
const peopleOf = (id: number) => live[id]?.people ?? [];
const people = computed(() => peopleOf(selected.value));
const absent = computed(() => live[selected.value]?.absent ?? []);
const ringing = computed(() => absent.value.filter(a => a.status === 'вызов идёт'));
const retryCount = computed(() => absent.value.filter(a => ['не ответил', 'занято', 'не удалось дозвониться'].includes(a.status)).length);
const blocked = computed(() => busy.value || !live[selected.value] || !!live[selected.value]?.error);
const sorted = computed(() => rooms.value.filter(r => `${r.number} ${r.name}`.toLowerCase().includes(query.value.toLowerCase())).sort((a,b) => Number(!!peopleOf(b.id).length) - Number(!!peopleOf(a.id).length) || a.number.localeCompare(b.number, 'ru', {numeric:true})));
const duration = (s: number) => `${Math.floor(s / 60)} мин ${s % 60} с`;
function choose(id: number) { singleNumber.value=''; singleMuted.value=false; selected.value = id; chosen.value = []; group.value = 0; info.value = ''; }
watch(() => props.roomId, id => { if (id) choose(id); });
async function refresh() {
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
    const pending = [...rooms.value];
    await Promise.all(Array.from({length: Math.min(4, pending.length)}, async () => {
      while (!stopped && pending.length) {
        const r = pending.shift()!;
        try {
          const d = await api<{participants: ConfPerson[]; absent: Absent[]}>('GET', `/api/conference-rooms/${r.id}/live`);
          if (!stopped) live[r.id] = {people: d.participants, absent: d.absent ?? [], updated: Date.now(), error: ''};
        } catch (e) { if (!stopped) live[r.id] = {people: live[r.id]?.people ?? [], absent: live[r.id]?.absent ?? [], updated: live[r.id]?.updated ?? 0, error: (e as Error).message}; }
      }
    }));
  })().finally(() => { refreshPromise = undefined; });
  return refreshPromise;
}
async function act(path: string, body?: object) {
  if (blocked.value || !room.value) return null;
  busy.value = true; error.value = ''; info.value = '';
  const rid = room.value.id;
  try { return await api<Record<string, number>>('POST', `/api/conference-rooms/${rid}/${path}`, body); }
  catch(e) { error.value = (e as Error).message; return null; }
  finally { if (refreshPromise) await refreshPromise; await refresh(); busy.value = false; }
}
function report(r: Record<string, number> | null) { if (r) info.value = `Приглашений отправлено: ${r.called}. Уже подключены или вызваны: ${r.already_in}. Не отправлено: ${r.failed}.`; }
async function inviteNumber(){if(!knownNumber.value)return;const r=await act('call',{number:singleNumber.value.trim(),start_muted:singleMuted.value});report(r);if(r)singleNumber.value='';}
async function callGroup() { report(await act('invite', {group_id: group.value})); }
async function callAgain(number: string) { report(await act('call', {number})); }
async function inviteChosen() { const r = await act('invite-members', {member_ids: chosen.value}); report(r); if (r) chosen.value = []; }
async function retry() { if (confirm(`Повторить приглашения неответившим и занятым (${retryCount.value})?`)) report(await act('retry')); }
async function kick(p: ConfPerson) { if (confirm(`Отключить ${p.number} ${p.name} от конференции?`)) await act('kick', {channel:p.channel}); }
async function muteAudience() { if (!confirm('Выключить микрофоны всем, кроме ведущих?')) return; const r = await act('mute-audience'); if (r) info.value = `Микрофонов выключено: ${r.changed}; не удалось: ${r.failed}`; }
async function cancelInvites() { if (confirm('Отменить ожидающие приглашения? Текущий разговор продолжится.')) { const r = await act('cancel-invites'); if (r) info.value = `Приглашений отменено: ${r.cancelled}`; } }
async function endAll() { if (confirm(`Завершить конференцию ${room.value?.number}? Все участники будут отключены, ожидающие приглашения отменены.`)) { const r = await act('end'); if (r) info.value = `Конференция завершена. Отключено: ${r.kicked}`; } }
function schedule() { if (stopped) return; timer = window.setTimeout(async () => { await refresh(); schedule(); }, Object.values(live).some(r => r.absent.some(a => a.status === 'вызов идёт')) ? 1500 : 4000); }
onMounted(async () => {
  try { const [r,g,d] = await Promise.all([api<RoomRow[]>('GET','/api/conference-rooms'), api<ConfGroupRow[]>('GET','/api/conference-groups'), api<ConferenceMember[]>('GET','/api/conference-directory')]); if (stopped) return; rooms.value = r.filter(r => r.enabled); groups.value = g; directory.value = d; selected.value = rooms.value.some(r => r.id === props.roomId) ? props.roomId! : rooms.value[0]?.id ?? 0; await refresh(); }
  catch(e) { error.value = (e as Error).message; }
  loaded.value = true; schedule();
});
onBeforeUnmount(() => { stopped = true; window.clearTimeout(timer); });
</script>
<style scoped>
.workspace { display: grid; grid-template-columns: minmax(190px, 250px) minmax(0, 1fr); gap: 16px; align-items: start; }
.room-list { display: grid; gap: 6px; padding: 12px; }
.room-list input { width: 100%; }
.room-choice { text-align: left; display: grid; gap: 5px; padding: 10px; background: transparent; }
.room-choice.selected { border-color: var(--primary); background: var(--soft); }
.room-choice small { color: var(--muted); }.room-choice .active { color: var(--ok); }
.room-detail { padding: 20px; min-width: 0; }
.room-head, .room-footer { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; }
h2 { margin: 0; }.room-head p { margin: 8px 0 14px; }
.toolbar, .actions, .group-call { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.toolbar { margin: 12px 0; }.actions button { padding: 5px 8px; font-size: .85rem; }
.invite-panel, .room-footer, .absent { border-top: 1px solid var(--border); margin-top: 18px; padding-top: 14px; }
.invite-panel h3 { margin-top: 0; }.absent {max-height:220px;overflow:auto;}
.single-invite{display:flex;flex-wrap:wrap;gap:10px;align-items:end;margin-bottom:18px;padding-bottom:14px;border-bottom:1px solid var(--border)}.single-invite .field{min-width:180px}.single-muted{display:flex;gap:6px;align-items:center;align-self:center;font-size:.85rem}.single-muted input{width:17px;height:17px;min-height:0}.single-invite small{width:100%}
.absent summary { cursor: pointer; margin-bottom: 10px; }
.absent-row { display: grid; grid-template-columns: 1fr 150px auto; gap: 10px; align-items: center; margin: 6px 0; }
@media (max-width: 900px) { .workspace { grid-template-columns: 1fr; }.room-list { grid-template-columns: repeat(auto-fit,minmax(160px,1fr)); }.room-list > input,.room-list > p { grid-column: 1 / -1; }.absent-row { grid-template-columns: 1fr auto; }.absent-row > span:first-child { grid-column: 1 / -1; } }
</style>
