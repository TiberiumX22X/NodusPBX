<template>
  <header class="head">
    <div>
      <h1>Голосовая почта</h1>
      <div class="muted sub">Сообщения, оставленные тем, кто не дозвонился; ящики добавочных и пересылка на почту</div>
    </div>
  </header>
  <SectionSettings section="vm" title="Голосовая почта" />
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div class="tabs" role="tablist">
    <button v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab === t.id" :title="t.tip"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.label }}</button>
  </div>

  <template v-if="tab === 'messages'">
    <section class="panel">
      <div class="setting-line">
        <label class="setting-inp">Добавочный
          <input title="Показать сообщения только для этого добавочного; пусто — для всех" v-model="ext" maxlength="32" placeholder="Все" @change="loadMessages" />
        </label>
        <label class="setting-inp"><input title="Скрыть уже прослушанные сообщения" v-model="onlyNew" type="checkbox" @change="loadMessages" /> Только новые</label>
        <button title="Обновить список сообщений" @click="loadMessages">Обновить</button>
      </div>
    </section>
    <section class="card scroll">
      <table>
        <thead><tr><th>Когда</th><th>Кому</th><th>Имя</th><th>От кого</th><th>Имя звонящего</th><th>Длит., с</th><th>Прослушать</th><th>Почта</th><th>Действия</th></tr></thead>
        <tbody>
          <tr v-for="m in msgs" :key="m.id" :class="{ fresh: m.new }">
            <td>{{ when(m.created_at) }}</td>
            <td class="strong mono">{{ m.number }}</td>
            <td>{{ m.name }}</td>
            <td class="mono">{{ m.caller || "—" }}</td>
            <td>{{ m.caller_name || "—" }}</td>
            <td>{{ m.seconds }}</td>
            <td><audio :title="`Сообщение для ${m.number}; после прослушивания помечается прочитанным`" controls preload="none" :src="`/api/voicemail/messages/${m.id}/audio`" @play="m.new = false"></audio></td>
            <td><span v-if="m.email_error" class="bad" :title="m.email_error">ошибка</span><span v-else-if="m.emailed">отправлено</span><span v-else class="muted">—</span></td>
            <td class="actions">
              <a :title="`Скачать сообщение ${m.id} файлом`" class="mini" :href="`/api/voicemail/messages/${m.id}/audio?download=true`">Скачать</a>
              <button v-if="!m.new" :title="`Снова показать сообщение ${m.id} как новое`" class="mini" @click="unread(m)">Не прочитано</button>
              <button :title="`Удалить сообщение ${m.id} вместе с файлом`" class="mini danger" @click="remove(m)">Удалить</button>
            </td>
          </tr>
          <tr v-if="!msgs.length"><td colspan="9" class="muted">Сообщений нет</td></tr>
        </tbody>
      </table>
    </section>
  </template>

  <template v-else>
    <section class="card scroll">
      <table>
        <thead><tr><th>Номер</th><th>Имя</th><th>Ящик</th><th>Почта</th><th>Приветствие</th><th>Сообщений</th><th>Действия</th></tr></thead>
        <tbody>
          <tr v-for="b in boxes" :key="b.extension_id">
            <td class="strong mono">{{ b.number }}</td>
            <td>{{ b.name }}</td>
            <td>{{ b.enabled ? "Включён" : "Выключен" }}</td>
            <td>{{ b.email || "—" }}<span v-if="b.email" class="muted"> · {{ b.attach ? "с файлом" : "без файла" }}</span></td>
            <td>{{ b.greeting || "Стандартное" }}</td>
            <td>{{ b.messages }}<span v-if="b.new" class="muted"> · новых {{ b.new }}</span></td>
            <td class="actions"><button v-if="canEdit" :title="`Настроить голосовую почту добавочного ${b.number}`" class="mini" @click="openDlg(b)">Настроить</button></td>
          </tr>
          <tr v-if="!boxes.length"><td colspan="7" class="muted">Добавочных нет</td></tr>
        </tbody>
      </table>
    </section>
    <div class="muted small">Пересылка на почту идёт через почтовый сервер первого включённого канала «e-mail» (Система → События → Каналы).</div>
  </template>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>Голосовая почта {{ cur?.number }} · {{ cur?.name }}</h2>
      <label class="check"><input title="Если добавочный не ответил, звонящему предложат оставить сообщение" type="checkbox" v-model="form.enabled" /> Ящик включён</label>
      <label class="field">Почта для пересылки
        <input title="Адрес, куда присылать письмо с новым сообщением; пусто — только в портале" v-model="form.email" type="email" maxlength="255" placeholder="имя@сервер" />
      </label>
      <label class="check"><input title="Прикладывать к письму запись сообщения (до 10 МБ)" type="checkbox" v-model="form.attach" /> Прикладывать запись к письму</label>
      <label class="field">Приветствие
        <select title="Запись из библиотеки звуков, которую услышит звонящий перед сигналом" v-model="form.greeting_sound_id">
          <option :value="null">Стандартное (только сигнал)</option>
          <option v-for="s in sounds" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select>
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить настройки ящика" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import SectionSettings from "../components/SectionSettings.vue";
import { whenFull as when } from "../format";
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import { api, type SoundRow } from "../api";
import { can } from "../session";

interface Msg { id: number; number: string; name: string; caller: string; caller_name: string; seconds: number; created_at: string; new: boolean; emailed: boolean; email_error: string | null }
interface Box { extension_id: number; number: string; name: string; enabled: boolean; email: string | null; attach: boolean; greeting_sound_id: number | null; greeting: string | null; messages: number; new: number }

const all = [
  { id: "messages", label: "Сообщения", perm: "voicemail.listen", tip: "Список сообщений с прослушиванием и удалением" },
  { id: "boxes", label: "Ящики", perm: "", tip: "У каких добавочных включена голосовая почта, почта пересылки, приветствие" },
];
const tabs = computed(() => all.filter((t) => !t.perm || can(t.perm)));
const tab = ref(can("voicemail.listen") ? "messages" : "boxes");
const canEdit = computed(() => can("extensions.edit"));
const msgs = ref<Msg[]>([]);
const boxes = ref<Box[]>([]);
const sounds = ref<SoundRow[]>([]);
const ext = ref("");
const onlyNew = ref(false);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const cur = ref<Box | null>(null);
const form = reactive({ enabled: true, email: "", attach: true, greeting_sound_id: null as number | null });
let timer: number | undefined;

async function loadMessages() {
  if (!can("voicemail.listen")) return;
  try {
    const q = new URLSearchParams({ ext: ext.value.trim(), only_new: String(onlyNew.value) });
    msgs.value = await api<Msg[]>("GET", `/api/voicemail/messages?${q}`);
    error.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
}
async function loadBoxes() {
  try {
    boxes.value = await api<Box[]>("GET", "/api/voicemail/boxes");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(async () => {
  await Promise.all([loadMessages(), loadBoxes()]);
  timer = window.setInterval(() => { if (tab.value === "messages") loadMessages(); }, 15000);
  if (canEdit.value) {
    try { sounds.value = await api<SoundRow[]>("GET", "/api/sounds"); } catch { /* список звуков не обязателен */ }
  }
});
onUnmounted(() => window.clearInterval(timer));

async function unread(m: Msg) {
  try { await api("POST", `/api/voicemail/messages/${m.id}/unread`); } catch (e) { error.value = (e as Error).message; }
  await loadMessages();
}
async function remove(m: Msg) {
  if (!confirm(`Удалить сообщение для ${m.number} от ${m.caller || "неизвестного"}?`)) return;
  try { await api("DELETE", `/api/voicemail/messages/${m.id}`); } catch (e) { error.value = (e as Error).message; }
  await Promise.all([loadMessages(), loadBoxes()]);
}
function openDlg(b: Box) {
  cur.value = b;
  Object.assign(form, { enabled: b.enabled || !b.email, email: b.email ?? "", attach: b.attach, greeting_sound_id: b.greeting_sound_id });
  dlgError.value = "";
  dlg.value?.showModal();
}
async function save() {
  if (!cur.value) return;
  try {
    await api("PUT", `/api/voicemail/boxes/${cur.value.extension_id}`, { ...form, email: form.email.trim() || null });
    dlg.value?.close();
    await loadBoxes();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
</script>

<style scoped>
.tabs { display: flex; flex-wrap: wrap; gap: 8px; }
.tab { border-radius: 22px; padding: 0 18px; background: var(--surface); }
.tab.on { background: var(--primary); border-color: var(--primary); color: var(--on-primary); font-weight: 600; }
tr.fresh td { font-weight: 600; }
audio { height: 32px; max-width: 240px; }
.check { display: inline-flex; gap: 6px; align-items: center; }
.bad { color: #c0392b; }
</style>
