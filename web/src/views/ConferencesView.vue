<template>
  <header class="head">
    <div>
      <h1>Конференции</h1>
      <div class="muted sub">Комнаты: вход по номеру с любого добавочного, при необходимости — по PIN</div>
    </div>
    <div class="bar"><button v-if="canRooms" title="Открыть форму новой комнаты: номер, PIN, лимит и модераторы" class="primary" @click="openDlg(null)">Создать комнату</button></div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead><tr><th>Номер</th><th>Название</th><th>PIN</th><th>Модераторы</th><th>Лимит</th><th>Запись</th><th>Состояние</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id">
          <td class="mono">{{ r.number }}</td>
          <td class="strong">{{ r.name }}</td>
          <td class="mono">{{ r.pin ?? "без PIN" }}</td>
          <td>{{ r.moderators.map((m) => m.number).join(", ") || "—" }}</td>
          <td>{{ r.max_participants }}</td>
          <td>{{ r.record ? "Пишется" : "—" }}</td>
          <td>{{ r.enabled ? "Включена" : "Выключена" }}</td>
          <td class="actions">
            <button title="Показать, кто сейчас в комнате, и управлять участниками" class="mini" @click="openLive(r)">Участники</button>
            <button v-if="canRooms" title="Изменить параметры комнаты: номер, PIN, лимит, модераторов" class="mini" @click="openDlg(r)">Изменить</button>
            <button v-if="canRooms" title="Удалить комнату; набрать её номер станет нельзя" class="mini danger" @click="remove(r)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="8" class="muted">Комнат пока нет. {{ canRooms ? "Нажмите «Создать комнату»; номер комнаты должен входить в один из диапазонов номерного плана (его добавляет администратор в «Нумерации»)." : "Комнату создаёт администратор или оператор конференций." }}</td></tr>
      </tbody>
    </table>
  </section>

  <header class="head sec">
    <div>
      <h2>Группы участников</h2>
      <div class="muted sub">Вызов всей группы в комнату одной кнопкой (в окне «Участники»)</div>
    </div>
    <div class="bar"><button title="Открыть форму новой группы для быстрого вызова в комнату" @click="openGroup(null)">Создать группу</button></div>
  </header>
  <section class="card scroll">
    <table>
      <thead><tr><th>Название</th><th>Участники</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="g in groups" :key="g.id">
          <td class="strong">{{ g.name }}</td>
          <td>{{ g.members.map((m) => m.number).join(", ") || "—" }}</td>
          <td class="actions">
            <button title="Изменить название и состав группы" class="mini" @click="openGroup(g)">Изменить</button>
            <button title="Удалить группу; сами добавочные останутся" class="mini danger" @click="removeGroup(g)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!groups.length"><td colspan="3" class="muted">Групп нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Комната" : "Новая комната" }}</h2>
      <label class="field">Номер
        <input title="Внутренний номер комнаты, цифры; по нему входят в конференцию" v-model="form.number" required class="mono" inputmode="numeric" />
      </label>
      <label class="field">Название
        <input title="Название комнаты для списков, до 128 знаков" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">PIN (4–16 цифр, пусто — без PIN)
        <input title="Цифровой PIN для входа, 4–16 цифр; пусто — вход без PIN" v-model="form.pin" class="mono" inputmode="numeric" autocomplete="off" />
      </label>
      <label class="field">Код модератора (4–16 цифр, пусто — нет)
        <input title="Цифровой код модератора, 4–16 цифр; пусто — кода нет" v-model="form.moderator_pin" class="mono" inputmode="numeric" autocomplete="off" />
      </label>
      <label class="field">Лимит участников
        <input title="Максимум одновременных участников, от 2 до 500" v-model.number="form.max_participants" type="number" min="2" max="500" />
      </label>
      <fieldset class="grp">
        <legend>Модераторы (входят без PIN и управляют комнатой)</legend>
        <ul class="members">
          <li v-for="id in form.moderator_ids" :key="id">
            <span>{{ label(id) }}</span>
            <button :title="`${label(id)}: убрать выбранного добавочного из модераторов комнаты`" type="button" class="mini danger" :aria-label="`Убрать модератора: ${label(id)}`" @click="form.moderator_ids = form.moderator_ids.filter((x) => x !== id)">Убрать</button>
          </li>
        </ul>
        <select title="Выберите добавочного, который станет модератором" v-model.number="toAdd" aria-label="Добавить модератора" @change="addTo(form.moderator_ids)">
          <option :value="0">Добавить модератора…</option>
          <option v-for="e in freeFor(form.moderator_ids)" :key="e.id" :value="e.id">{{ e.number }} · {{ e.name }}</option>
        </select>
      </fieldset>
      <label class="chk"><input title="Вся конференция пишется в один файл с начала до конца" v-model="form.record" type="checkbox" /> Записывать конференцию целиком</label>
      <label class="chk"><input title="Выключенная комната не принимает звонки" v-model="form.enabled" type="checkbox" /> Включена</label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить комнату" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>

  <dialog ref="liveDlg" class="dlg wide" @close="stopLive">
    <div class="form">
      <h2>Участники: {{ liveRoom?.number }} · {{ liveRoom?.name }}</h2>
      <div v-if="liveError" role="alert" class="alert">{{ liveError }}</div>
      <div class="scroll">
        <table aria-label="Участники конференции">
          <thead><tr><th>Номер</th><th>Имя</th><th>Роль</th><th>В комнате</th><th>Звук</th><th>Действия</th></tr></thead>
          <tbody>
            <tr v-for="p in people" :key="p.channel">
              <td class="mono">{{ p.number }}</td>
              <td>{{ p.name || "—" }}</td>
              <td>{{ p.moderator ? "Модератор" : "Участник" }}</td>
              <td>{{ p.since ? `с ${clock(p.since)} (${duration(p.seconds)})` : "—" }}</td>
              <td>{{ p.muted ? "Без звука" : "Говорит" }}</td>
              <td class="actions">
                <button :title="p.muted ? 'Вернуть участнику звук: он снова сможет говорить' : 'Отключить микрофон участника; слышать он продолжит'" class="mini" @click="mute(p)">{{ p.muted ? "Включить звук" : "Заглушить" }}</button>
                <button :title="`Отключить ${p.number} от конференции: он выйдет из комнаты`" class="mini danger" @click="kick(p)">Отключить</button>
              </td>
            </tr>
            <tr v-if="!people.length"><td colspan="6" class="muted">В комнате никого нет</td></tr>
          </tbody>
        </table>
      </div>
      <div v-if="absent.length" class="scroll">
        <table aria-label="Приглашённые, которых нет в комнате">
          <thead><tr><th>Номер</th><th>Имя</th><th>Состояние</th><th>Действия</th></tr></thead>
          <tbody>
            <tr v-for="a in absent" :key="a.number">
              <td class="mono">{{ a.number }}</td>
              <td>{{ a.name || "—" }}</td>
              <td>{{ a.status }}</td>
              <td class="actions">
                <button :title="`Позвонить на ${a.number} ещё раз и соединить с комнатой`" class="mini" @click="callAgain(a.number)">Перезвонить</button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <div class="row inv">
        <select title="Группа, которую нужно вызвать в эту комнату" v-model.number="inviteGroup" aria-label="Группа для вызова">
          <option :value="0">Группа участников…</option>
          <option v-for="g in groups" :key="g.id" :value="g.id">{{ g.name }} ({{ g.members.length }})</option>
        </select>
        <button title="Вызвать всех участников выбранной группы в комнату" :disabled="!inviteGroup" @click="invite">Позвонить группе</button>
      </div>
      <div v-if="liveInfo" role="status" class="muted">{{ liveInfo }}</div>
      <div class="row">
        <button title="Завершить конференцию: все участники будут отключены" class="danger" :disabled="!people.length" @click="endAll">Закрыть конференцию</button>
        <button title="Закрыть окно; конференция продолжится" @click="liveDlg?.close()">Закрыть окно</button>
      </div>
    </div>
  </dialog>

  <dialog ref="grpDlg" class="dlg" @close="grpError = ''">
    <form class="form" @submit.prevent="saveGroup">
      <h2>{{ grpId ? "Группа участников" : "Новая группа" }}</h2>
      <label class="field">Название группы
        <input title="Название группы для списков, до 128 знаков" v-model="grp.name" required maxlength="128" />
      </label>
      <fieldset class="grp">
        <legend>Участники</legend>
        <ul class="members">
          <li v-for="id in grp.member_ids" :key="id">
            <span>{{ label(id) }}</span>
            <button :title="`${label(id)}: убрать добавочного из группы; сам добавочный не удаляется`" type="button" class="mini danger" :aria-label="`Убрать из группы: ${label(id)}`" @click="grp.member_ids = grp.member_ids.filter((x) => x !== id)">Убрать</button>
          </li>
        </ul>
        <label class="field">Найти и добавить участника
          <input title="Начните вводить номер или имя: список ниже сузится, нажмите на нужного человека, чтобы добавить его в группу" v-model="grpQuery" placeholder="номер или имя" autocomplete="off" aria-label="Поиск участника по номеру или имени" />
        </label>
        <ul class="found" aria-live="polite">
          <li v-for="e in found" :key="e.id">
            <button :title="`Добавить в группу: ${e.number} · ${e.name}`" type="button" class="mini" @click="grp.member_ids.push(e.id); grpQuery = ''">{{ e.number }} · {{ e.name }}</button>
          </li>
          <li v-if="!found.length" class="muted small">{{ grpQuery.trim() ? "Ничего не найдено" : "Все добавочные уже в группе" }}</li>
          <li v-else-if="foundMore" class="muted small">Показаны первые {{ found.length }} из {{ foundMore }}: уточните поиск</li>
        </ul>
      </fieldset>
      <div v-if="grpError" role="alert" class="alert">{{ grpError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="grpDlg?.close()">Отмена</button>
        <button title="Сохранить группу" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { can } from "../session";

import { api, type ConfGroupRow, type ConfPerson, type ExtensionRow, type RoomRow } from "../api";

const canRooms = can("routes.edit") || can("conferences.operate");

const rows = ref<RoomRow[]>([]);
const groups = ref<ConfGroupRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const toAdd = ref(0);
const grpQuery = ref("");
const foundAll = computed(() => {
  const q = grpQuery.value.trim().toLowerCase();
  return freeFor(grp.member_ids).filter(
    (e) => !q || e.number.toLowerCase().includes(q) || (e.name ?? "").toLowerCase().includes(q));
});
const found = computed(() => foundAll.value.slice(0, 8));
const foundMore = computed(() => (foundAll.value.length > 8 ? foundAll.value.length : 0));
const form = reactive({
  number: "", name: "", pin: "", moderator_pin: "", max_participants: 20, enabled: true,
  record: false, moderator_ids: [] as number[],
});

const label = (id: number) => {
  const e = extensions.value.find((x) => x.id === id);
  return e ? `${e.number} · ${e.name}` : String(id);
};
const freeFor = (ids: number[]) => extensions.value.filter((e) => !ids.includes(e.id));
function addTo(ids: number[]) {
  if (toAdd.value) ids.push(toAdd.value);
  toAdd.value = 0;
}

async function load() {
  try {
    [rows.value, groups.value, extensions.value] = await Promise.all([
      api<RoomRow[]>("GET", "/api/conference-rooms"),
      api<ConfGroupRow[]>("GET", "/api/conference-groups"),
      api<ExtensionRow[]>("GET", "/api/extensions"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(r: RoomRow | null) {
  editId.value = r?.id ?? null;
  Object.assign(form, {
    number: r?.number ?? "", name: r?.name ?? "", pin: r?.pin ?? "",
    moderator_pin: r?.moderator_pin ?? "", max_participants: r?.max_participants ?? 20,
    enabled: r?.enabled ?? true, record: r?.record ?? false,
    moderator_ids: r?.moderators.map((m) => m.id) ?? [],
  });
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body = { ...form, pin: form.pin || null, moderator_pin: form.moderator_pin || null };
  try {
    if (editId.value) await api("PUT", `/api/conference-rooms/${editId.value}`, body);
    else await api("POST", "/api/conference-rooms", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(r: RoomRow) {
  if (!confirm(`Удалить комнату «${r.name}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/conference-rooms/${r.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}

// ---- живой состав ----
const liveDlg = ref<HTMLDialogElement | null>(null);
const liveRoom = ref<RoomRow | null>(null);
const people = ref<ConfPerson[]>([]);
const absent = ref<{ number: string; name: string; status: string }[]>([]);
const liveError = ref("");
const liveInfo = ref("");
const inviteGroup = ref(0);
let timer: number | undefined;

const two = (n: number) => String(n).padStart(2, "0");
const clock = (iso: string) => {
  const d = new Date(iso);
  return `${two(d.getHours())}:${two(d.getMinutes())}`;
};
const duration = (s: number) =>
  s >= 3600 ? `${Math.floor(s / 3600)} ч ${two(Math.floor((s % 3600) / 60))} мин`
    : `${Math.floor(s / 60)} мин ${two(s % 60)} с`;

async function refreshLive() {
  if (!liveRoom.value) return;
  try {
    const r = await api<{ participants: ConfPerson[]; absent: { number: string; name: string; status: string }[] }>("GET", `/api/conference-rooms/${liveRoom.value.id}/live`);
    people.value = r.participants;
    absent.value = r.absent ?? [];
    liveError.value = "";
  } catch (e) {
    liveError.value = (e as Error).message;
  }
}
async function openLive(r: RoomRow) {
  liveRoom.value = r;
  people.value = [];
  absent.value = [];
  liveInfo.value = "";
  inviteGroup.value = 0;
  liveDlg.value?.showModal();
  await refreshLive();
  timer = window.setInterval(refreshLive, 4000);
}
function stopLive() {
  window.clearInterval(timer);
  liveRoom.value = null;
}
onBeforeUnmount(stopLive);

async function act(path: string, body?: object) {
  liveError.value = "";
  try {
    return await api<Record<string, number>>("POST", `/api/conference-rooms/${liveRoom.value?.id}/${path}`, body);
  } catch (e) {
    liveError.value = (e as Error).message;
    return null;
  } finally {
    await refreshLive();
  }
}
const kick = (p: ConfPerson) => act("kick", { channel: p.channel });
const mute = (p: ConfPerson) => act("mute", { channel: p.channel, muted: !p.muted });
async function endAll() {
  if (!confirm("Отключить всех участников и закрыть конференцию?")) return;
  await act("end");
}
async function callAgain(number: string) {
  const r = await act("call", { number });
  if (r) liveInfo.value = r.called ? `Звоним на ${number}` : `${number} уже в комнате`;
}
async function invite() {
  const r = await act("invite", { group_id: inviteGroup.value });
  if (r) liveInfo.value = `Звонок идёт: ${r.called}, уже в комнате: ${r.already_in}, не удалось: ${r.failed}`;
}

// ---- группы участников ----
const grpDlg = ref<HTMLDialogElement | null>(null);
const grpId = ref<number | null>(null);
const grpError = ref("");
const grp = reactive({ name: "", member_ids: [] as number[] });
function openGroup(g: ConfGroupRow | null) {
  grpQuery.value = "";
  grpId.value = g?.id ?? null;
  Object.assign(grp, { name: g?.name ?? "", member_ids: g?.members.map((m) => m.id) ?? [] });
  grpDlg.value?.showModal();
}
async function saveGroup() {
  grpError.value = "";
  try {
    if (grpId.value) await api("PUT", `/api/conference-groups/${grpId.value}`, grp);
    else await api("POST", "/api/conference-groups", grp);
    grpDlg.value?.close();
    await load();
  } catch (e) {
    grpError.value = (e as Error).message;
  }
}
async function removeGroup(g: ConfGroupRow) {
  if (!confirm(`Удалить группу «${g.name}»?`)) return;
  try {
    await api("DELETE", `/api/conference-groups/${g.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.chk { display: flex; gap: 8px; align-items: center; }
.chk input { min-height: 0; width: 18px; height: 18px; }
.sec { margin-top: 24px; }
.found { list-style: none; margin: 8px 0 0; padding: 0; display: flex; flex-wrap: wrap; gap: 6px; }
.members { margin: 0 0 8px; padding-left: 20px; display: flex; flex-direction: column; gap: 6px; }
.members li span { margin-right: 8px; }
.inv { align-items: center; }
.wide { min-width: min(720px, 94vw); }
</style>
