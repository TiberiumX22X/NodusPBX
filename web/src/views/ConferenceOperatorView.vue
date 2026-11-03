<template>
  <div class="head">
    <h1>Оператор конференций</h1>
    <p class="muted">Кто сейчас в комнатах: заглушить, отключить, позвонить группе, закрыть. Обновляется само: раз в 4 секунды, а пока кому-то звоним — чаще.</p>
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="info" role="status" class="muted">{{ info }}</div>
  <p v-if="loaded && !rooms.length" class="muted">Комнат нет или все выключены. Комнаты создаёт администратор в разделе «Конференции».</p>
  <div class="rooms">
    <section v-for="r in rooms" :key="r.id" class="room" :aria-label="`Комната ${r.number}`">
      <header>
        <h2><span class="mono">{{ r.number }}</span> {{ r.name }}</h2>
        <span class="pill" :class="people(r).length ? 'ok' : ''" title="Сколько человек сейчас в комнате">{{ people(r).length }} в комнате</span>
      </header>
      <ul v-if="people(r).length" class="who">
        <li v-for="p in people(r)" :key="p.channel">
          <span class="mono">{{ p.number }}</span>
          <span class="nm">{{ p.name || "—" }}<small v-if="p.moderator"> · модератор</small></span>
          <span class="st" :class="{ off: p.muted }">{{ p.muted ? "без звука" : "говорит" }}</span>
          <button :title="p.muted ? `Вернуть звук участнику ${p.number}` : `Отключить микрофон участника ${p.number}; слышать он продолжит`" :class="['mini', 'tog', p.muted ? 'unmute' : 'mute']" @click="act(r, 'mute', { channel: p.channel, muted: !p.muted })">{{ p.muted ? "Включить звук" : "Заглушить" }}</button>
          <button :title="`Отключить ${p.number} от конференции: он выйдет из комнаты`" class="mini danger" @click="act(r, 'kick', { channel: p.channel })">Отключить</button>
        </li>
      </ul>
      <p v-else class="muted">В комнате никого нет</p>
      <ul v-if="absentOf(r).length" class="who absent">
        <li v-for="a in absentOf(r)" :key="a.number">
          <span class="mono">{{ a.number }}</span>
          <span class="nm">{{ a.name || "—" }}</span>
          <span class="st" :class="ringing(a) ? 'ring' : 'off'">{{ ringing(a) ? "звоним…" : a.status }}</span>
          <button :title="ringing(a) ? `Звонок на ${a.number} ещё идёт; можно набрать повторно` : `Позвонить на ${a.number} ещё раз и соединить с комнатой`" :class="['mini', 'redial', { wait: ringing(a) }]" @click="callAgain(r, a.number)">{{ ringing(a) ? "Ещё раз" : "Перезвонить" }}</button>
        </li>
      </ul>
      <footer class="row">
        <select :title="`Группа, которую нужно вызвать в комнату ${r.number}`" v-model.number="pick[r.id]" :aria-label="`Группа для комнаты ${r.number}`">
          <option :value="0">Группа участников…</option>
          <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }} ({{ g.members.length }})</option>
        </select>
        <button :title="`Вызвать всех участников выбранной группы в комнату ${r.number}`" :disabled="!pick[r.id]" @click="invite(r)">Позвонить группе</button>
        <button :title="`Завершить конференцию ${r.number}: все участники будут отключены`" class="danger end" :disabled="!people(r).length" @click="endAll(r)">Закрыть</button>
      </footer>
    </section>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { api, type ConfGroupRow, type ConfPerson, type RoomRow } from "../api";

interface Absent { number: string; name: string; status: string }
const rooms = ref<RoomRow[]>([]);
const groups = ref<ConfGroupRow[]>([]);
const live = reactive<Record<number, { people: ConfPerson[]; absent: Absent[] }>>({});
const pick = reactive<Record<number, number>>({});
const error = ref("");
const info = ref("");
const loaded = ref(false);
let timer: number | undefined;

const people = (r: RoomRow) => live[r.id]?.people ?? [];
const ringing = (a: Absent) => a.status === "вызов идёт";
const absentOf = (r: RoomRow) => live[r.id]?.absent ?? [];

async function refresh() {
  try {
    for (const r of rooms.value) {
      const d = await api<{ participants: ConfPerson[]; absent: Absent[] }>("GET", `/api/conference-rooms/${r.id}/live`);
      live[r.id] = { people: d.participants, absent: d.absent ?? [] };
    }
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
}
async function load() {
  try {
    rooms.value = (await api<RoomRow[]>("GET", "/api/conference-rooms")).filter((r) => r.enabled);
    groups.value = await api<ConfGroupRow[]>("GET", "/api/conference-groups");
  } catch (e) {
    error.value = (e as Error).message;
  }
  loaded.value = true;
  await refresh();
}
async function act(r: RoomRow, path: string, body?: object) {
  error.value = "";
  info.value = "";
  try {
    return await api<Record<string, number>>("POST", `/api/conference-rooms/${r.id}/${path}`, body);
  } catch (e) {
    error.value = (e as Error).message;
    return null;
  } finally {
    await refresh();
  }
}
async function endAll(r: RoomRow) {
  if (!confirm(`Отключить всех участников и закрыть конференцию ${r.number}?`)) return;
  await act(r, "end");
}
async function callAgain(r: RoomRow, number: string) {
  const res = await act(r, "call", { number });
  if (res) info.value = res.called ? `Звоним на ${number}` : `${number} уже в комнате`;
}
async function invite(r: RoomRow) {
  const res = await act(r, "invite", { group_id: pick[r.id] });
  if (res) info.value = `Звонок идёт: ${res.called}, уже в комнате: ${res.already_in}, не удалось: ${res.failed}`;
}
// пока кому-то звоним — опрашиваем чаще, чтобы оператор сразу видел, что человек не взял трубку
const anyRinging = () => rooms.value.some((r) => absentOf(r).some(ringing));
function schedule() {
  timer = window.setTimeout(async () => {
    await refresh();
    schedule();
  }, anyRinging() ? 1500 : 4000);
}
onMounted(async () => {
  await load();
  schedule();
});
onBeforeUnmount(() => window.clearTimeout(timer));
</script>

<style scoped>
.rooms { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 360px), 1fr)); gap: 16px; }
.room { border: 1px solid var(--border); border-radius: 12px; background: var(--surface); padding: 16px; display: flex; flex-direction: column; gap: 12px; }
.room header { display: flex; justify-content: space-between; gap: 8px; align-items: center; flex-wrap: wrap; }
.room h2 { margin: 0; font-size: 1.1rem; }
.who { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.who li { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.who .nm { flex: 1 1 120px; min-width: 0; overflow-wrap: anywhere; }
.who .st { color: var(--ok, inherit); }
.who .st.off, .absent .st { color: var(--muted); }
.st.ring { color: var(--amber); font-weight: 600; }
.tog { color: #fff; border-color: transparent; font-weight: 600; }
.tog.mute { background: var(--amber); color: #3a2503; }
.tog.unmute { background: var(--ok); }
.redial { background: var(--primary); color: var(--on-primary); border-color: transparent; font-weight: 600; }
.redial.wait { background: var(--soft); color: var(--head); border-color: var(--border); }
.absent { border-top: 1px dashed var(--border); padding-top: 8px; }
.row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: auto; }
.row .end { margin-left: auto; }
</style>
