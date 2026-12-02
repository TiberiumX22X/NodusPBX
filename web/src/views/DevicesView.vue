<template>
  <header class="head">
    <div>
      <h1>Устройства</h1>
      <div class="muted sub">Телефоны и шлюзы · автонастройка по MAC</div>
    </div>
    <div class="bar">
      <input title="Фильтр по части MAC-адреса, номера или имени устройства" v-model="q" type="search" placeholder="MAC, номер или имя" aria-label="Поиск" @input="load" />
      <select title="Показать все устройства, только назначенные или ждущие назначения" v-model="stateFilter" aria-label="Состояние" @change="load">
        <option value="">Все</option>
        <option value="assigned">Назначены</option>
        <option value="pending">Ждут назначения</option>
      </select>
    </div>
    <div class="row end">
      <button title="Перезагрузить все телефоны пачками с паузой, чтобы не создавать большой поток; занятые разговором пропускаются" @click="rebootAll">Перезагрузить все</button>
      <button title="Перезагрузка телефонов по дням недели и времени, размер пачки и пауза между пачками" @click="sched?.open()">Расписание перезагрузки</button>
      <button title="Найти телефоны в сети станции и добавить их в реестр по MAC" @click="scan?.open()">Найти в сети</button>
      <button title="Загрузить список устройств из CSV: сначала проверка, затем запись" @click="importOpen">Импорт списка</button>
      <button title="Пошагово выбрать аппарат, сотрудника, номер и профиль, затем проверить регистрацию" class="primary" @click="connectWizard?.open()">Подключить телефон</button>
      <button title="Открыть таблицу назначения моделей, сотрудников, номеров и профилей по MAC" @click="assignments?.open()">Массовое назначение</button>
      <button title="Завести телефон или шлюз вручную по MAC-адресу" class="primary" @click="openDlg(null)">Добавить устройство</button>
    </div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="notice" class="alert ok" role="status">{{ notice }}</div>
  <div v-if="selected.length" class="bar">
    <span>Выбрано: {{ selected.length }}</span>
    <button title="Изменить назначения выбранных аппаратов через предпросмотр; до 100 строк" :disabled="selected.length > 100" @click="assignments?.open(rows.filter(d => selected.includes(d.id)))">Назначить номера и профили</button>
    <button v-for="c in bulkCommands" :key="c.id" :title="`${c.title}. Применится к выбранным телефонам`" @click="bulk(c)">{{ c.label }}</button>
    <button title="Отправить выбранным телефонам команду перезагрузки; занятые линии пропускаются" @click="reboot(false)">Перезагрузить</button>
    <button title="Перезагрузить сразу, прервав идущие разговоры на этих телефонах" class="danger" @click="reboot(true)">Перезагрузить, даже если разговаривают</button>
    <button title="Убрать отметки со всех выбранных устройств" @click="selected = []">Снять выбор</button>
  </div>
  <section class="card scroll">
    <table>
      <thead>
        <tr><th><input title="Отметить или снять отметку со всех устройств в списке" type="checkbox" aria-label="Выбрать все" :checked="allChecked" @change="toggleAll" /></th><th>MAC</th><th>Номер</th><th>Имя</th><th>Адрес</th><th>Модель</th><th>Состояние</th><th>Действия</th></tr>
      </thead>
      <tbody>
        <tr v-for="d in rows" :key="d.id">
          <td><input :title="`Отметить устройство ${d.mac} для массовой перезагрузки`" v-model="selected" type="checkbox" :value="d.id" :aria-label="`Выбрать ${d.mac}`" /></td>
          <td class="mono nowrap">{{ d.mac }}<div class="muted small" :title="'Когда телефон последний раз запрашивал настройку'">{{ d.last_fetch_at ? formatTime(d.last_fetch_at) : "настройку ещё не брал" }}</div></td>
          <td class="nowrap mono">{{ d.number ?? "—" }}<span v-if="d.number2 && d.number2 !== d.number"> + {{ d.number2 }}</span></td>
          <td>{{ d.name || "—" }}<div v-if="d.key_template" class="muted small">Кнопки: {{ d.key_template }}</div></td>
          <td class="small"><PhoneIp :value="d.last_ip" /></td>
          <td>{{ d.model }}<div v-if="d.firmware" class="muted small mono" title="Версия прошивки, о которой телефон сообщил при запросе настройки">{{ d.firmware }}</div></td>
          <td class="nowrap">
            <span class="dot" :style="{ background: d.state === 'assigned' ? 'var(--ok)' : 'var(--amber)' }"></span>
            {{ d.state === "assigned" ? "Назначен" : "Ждёт назначения" }}
          </td>
          <td class="actions">
            <button title="Открыть единую карточку: сотрудник, номер, профиль, клавиши, диагностика и замена" class="mini" @click="phoneCard?.open(d)">Карточка</button>
            <button :title="`Исправить MAC, изменить модель и номер устройства ${d.mac}`" class="mini" @click="openDlg(d)">Изменить</button>
            <button :title="`Управление телефоном ${d.mac}: обновить настройку, перезагрузить, завершить вызов, позвонить, сброс`" class="mini" @click="ctl?.open(d)">Управление</button>
            <button :title="`Перезагрузить телефон ${d.mac}; если на нём идёт разговор, станция спросит, прерывать ли его`" class="mini" @click="rebootOne(d)">Перезагрузить</button>
            <button :title="`Клавиши телефона ${d.mac}: на аппарате и на панелях расширения, экспорт и импорт`" class="mini" :disabled="!ownKeys(d)" @click="keysEd?.open(d, ownKeys(d))">Клавиши{{ d.keys.length ? ` (${d.keys.length})` : "" }}</button>
            <button title="Показать файл настройки, который получит телефон (содержит пароль SIP)" class="mini" :disabled="d.state !== 'assigned'" @click="showConfig(d)">Конфигурация</button>
            <button :title="`Удалить устройство ${d.mac}: телефон перестанет получать настройку`" class="mini danger" @click="remove(d)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="8" class="muted">Устройств нет. Нажмите «Добавить устройство», «Найти в сети» или «Импорт списка».</td></tr>
      </tbody>
    </table>
  </section>
  <div class="muted small">
    Назначение не означает регистрацию: откройте «Карточка», чтобы проверить получение настройки и состояние номера.
  </div>

  <PhoneConnect ref="connectWizard" @connected="connected" />
  <PhoneAssignment ref="assignments" @saved="assignmentSaved" />
  <PhoneCard ref="phoneCard" @changed="load" @edit="openDlg" @config="showConfig" />
  <ScanDialog ref="scan" :models="models" @added="(n) => { notice = `Добавлено устройств: ${n}`; load(); }" />

  <dialog ref="dlg" class="dlg wide" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Устройство" : "Новое устройство" }}</h2>
      <label class="field">MAC
        <input title="MAC-адрес телефона, 12 шестнадцатеричных цифр, например 00:15:65:AA:00:01; можно исправить ошибку без удаления устройства" v-model="form.mac" class="mono" required placeholder="00:15:65:AA:00:01" />
      </label>
      <p v-if="editId" class="muted small">При исправлении MAC номер, профиль и клавиши сохраняются. Прежний MAC перестанет получать настройку; адрес и сведения о получении настройки будут сброшены. Для замены физического аппарата используйте «Заменить аппарат» в карточке.</p>
      <label class="field">Модель
        <select title="Модель определяет шаблон настройки и число программируемых кнопок" v-model.number="form.model_id" required>
          <option :value="0" disabled>Выберите модель</option>
          <option v-for="m in models" :key="m.id" :value="m.id">{{ m.name }}</option>
        </select>
      </label>
      <label class="field">Добавочный
        <select title="Основной внутренний номер, под которым телефон регистрируется на АТС" v-model.number="form.extension_id">
          <option :value="0">Не назначен</option>
          <option v-for="e in extensions" :key="e.id" :value="e.id">{{ e.number }} · {{ e.name }}</option>
        </select>
      </label>
      <details class="more" :open="hasExtra">
        <summary title="Вторая линия и заметка">Дополнительно: вторая линия, заметка</summary>
      <label class="field">Линия 2 (номер)
        <select title="Второй внутренний номер на линии 2; доступен после выбора основного" v-model.number="form.extension2_id" :disabled="!form.extension_id">
          <option :value="0">Нет</option>
          <option v-for="e in extensions" :key="e.id" :value="e.id">{{ e.number }} · {{ e.name }}</option>
        </select>
      </label>
      <label v-if="form.key_template_id" class="field">Набор кнопок отдела (устаревший)
        <select title="Общий набор кнопок BLF отдела, который получит этот телефон" v-model.number="form.key_template_id">
          <option :value="0">Нет</option>
          <option v-for="k in templates" :key="k.id" :value="k.id">{{ k.name }}</option>
        </select>
      </label>
      <label class="field">Заметка (место установки)
        <input title="Свободная заметка, например кабинет или стойка, где стоит аппарат" v-model="form.note" />
      </label>
      <p class="muted small">Клавиши и панели расширения настраиваются в отдельном окне «Клавиши» (кнопка в строке устройства).</p>
      </details>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить устройство; телефон получит новую настройку при следующем запросе" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>

  <KeysEditor ref="keysEd" @saved="load" />
  <PhoneControl ref="ctl" />
  <RebootSchedule ref="sched" />
  <dialog ref="impDlg" class="dlg wide">
    <form class="form" @submit.prevent="runImport(false)">
      <h2>Импорт списка устройств</h2>
      <div class="muted small">
        Файл CSV (разделитель «;», «,» или табуляция) с заголовками: <code>MAC</code>, <code>Номер</code>,
        <code>Модель</code> (название из каталога моделей). Существующий MAC обновляется. Сначала проверка, потом запись.
      </div>
      <input title="Выберите файл CSV со списком; его текст появится в поле ниже" type="file" accept=".csv,.txt" aria-label="Файл CSV" @change="readFile" />
      <label class="field">Модель для строк без колонки «Модель»
        <select title="Модель, которая подставится строкам без указанной модели" v-model.number="imp.model_id">
          <option :value="0">Не задана</option>
          <option v-for="m in models" :key="m.id" :value="m.id">{{ m.name }}</option>
        </select>
      </label>
      <textarea title="Текст CSV; перед проверкой его можно поправить вручную" v-model="imp.text" class="mono tpl" rows="6" spellcheck="false" aria-label="Содержимое CSV"></textarea>
      <div v-if="impError" role="alert" class="alert">{{ impError }}</div>
      <div v-if="impResult" class="muted">
        {{ impResult.dry_run ? "Проверка" : "Записано" }}: добавится {{ impResult.created }}, обновится
        {{ impResult.updated }}, ошибок {{ impResult.errors }}.
      </div>
      <ul v-if="impResult" class="imp">
        <li v-for="r in impResult.rows.filter((x) => x.status !== 'ok')" :key="r.line">
          Строка {{ r.line }} {{ r.mac }}: {{ r.message }}
        </li>
      </ul>
      <div class="row">
        <button title="Закрыть окно импорта без записи" type="button" @click="impDlg?.close()">Закрыть</button>
        <button title="Проверить файл без записи: покажет, что добавится и какие есть ошибки" type="button" :disabled="!imp.text" @click="runImport(true)">Проверить</button>
        <button title="Записать проверенный список: новые MAC добавятся, существующие будут перезаписаны" class="primary" :disabled="!imp.text || !impResult || !impResult.dry_run || !impResult.rows.length">Записать</button>
      </div>
    </form>
  </dialog>

  <dialog ref="cfgDlg" class="dlg wide">
    <div class="form">
      <h2>Конфигурация {{ cfgName }}</h2>
      <div v-if="cfgError" role="alert" class="alert">{{ cfgError }}</div>
      <div v-if="needServer" class="form">
        <label class="field">Адрес SIP-сервера для телефонов
          <input title="IP-адрес или имя станции, которое телефоны будут использовать для регистрации; обычно адрес этой станции в сети телефонов" v-model="sipServer" class="mono" placeholder="например 192.168.2.150" />
        </label>
        <div class="row"><button title="Сохранить адрес в настройках станции и заново показать конфигурацию" class="primary" type="button" :disabled="!sipServer.trim()" @click="saveServer">Сохранить и показать</button></div>
        <div class="muted small">Адрес можно изменить позже: Телефоны → Автонастройка телефонов → Настройки.</div>
      </div>
      <pre v-else-if="!cfgError" class="out mono small">{{ cfgText }}</pre>
      <div class="muted small">В конфигурации есть пароль SIP; просмотр записан в журнал действий.</div>
      <div class="row"><button title="Закрыть просмотр конфигурации" class="primary" type="button" @click="cfgDlg?.close()">Закрыть</button></div>
    </div>
  </dialog>
</template>

<script setup lang="ts">
import PhoneConnect from "../components/PhoneConnect.vue";
import PhoneAssignment from "../components/PhoneAssignment.vue";
import PhoneCard from "../components/PhoneCard.vue";
import { queryParam } from "../phoneWorkspace";
import PhoneIp from "../components/PhoneIp.vue";
import KeysEditor from "../components/KeysEditor.vue";
import PhoneControl from "../components/PhoneControl.vue";
import RebootSchedule from "../components/RebootSchedule.vue";
import { PHONE_COMMANDS, type PhoneCommand } from "../phoneCommands";
import { computed, onMounted, onUnmounted, reactive, ref } from "vue";
import {
  api, type DeviceRow, type ExtensionRow, type ImportResult, type KeyTemplateRow, type PhoneModelRow,
  type CommandResult,
  type RebootResult,
} from "../api";
import { formatTime } from "../session";
import ScanDialog from "../components/ScanDialog.vue";

const connectWizard = ref<InstanceType<typeof PhoneConnect>>();
const assignments = ref<InstanceType<typeof PhoneAssignment>>();
const phoneCard = ref<InstanceType<typeof PhoneCard>>();
async function connected(d: DeviceRow) { await load(); await phoneCard.value?.open(d); }
async function assignmentSaved() { selected.value = []; await load(); }
function openFromHash() { const id = Number(queryParam("device")); if (id > 0) void phoneCard.value?.open(id); }
const scan = ref<InstanceType<typeof ScanDialog> | null>(null);
const rows = ref<DeviceRow[]>([]);
const all = ref<DeviceRow[]>([]);
const models = ref<PhoneModelRow[]>([]);
const extensions = ref<ExtensionRow[]>([]);
const q = ref("");
const stateFilter = ref("");
const error = ref("");

const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const originalMac = ref("");
const form = reactive({
  profile_id: null as number | null, params: {} as Record<string, unknown>,
  mac: "", model_id: 0, extension_id: 0, extension2_id: 0, key_template_id: 0, note: "", modules: 0,
  keys: [] as { position: number; number: string; label: string; mode: "blf" | "line" }[],
});
const templates = ref<KeyTemplateRow[]>([]);
const hasExtra = computed(() => !!(form.extension2_id || form.note || form.key_template_id));
const selected = ref<number[]>([]);
const notice = ref("");
const allChecked = computed(() => rows.value.length > 0 && selected.value.length === rows.value.length);
function toggleAll() {
  selected.value = allChecked.value ? [] : rows.value.map((d) => d.id);
}

const impDlg = ref<HTMLDialogElement | null>(null);
const imp = reactive({ text: "", model_id: 0 });
const impResult = ref<ImportResult | null>(null);
const impError = ref("");
function importOpen() {
  imp.text = "";
  impResult.value = null;
  impError.value = "";
  impDlg.value?.showModal();
}
async function readFile(ev: Event) {
  const f = (ev.target as HTMLInputElement).files?.[0];
  if (f) {
    imp.text = await f.text();
    impResult.value = null;
  }
}
async function runImport(dry: boolean) {
  impError.value = "";
  try {
    impResult.value = await api<ImportResult>("POST", "/api/devices/import", {
      text: imp.text, model_id: imp.model_id || null, dry_run: dry,
    });
    if (!dry) await load();
  } catch (e) {
    impError.value = (e as Error).message;
  }
}
const REASONS: Record<string, string> = {
  unsupported_vendor: "удалённая перезагрузка этой модели пока не подтверждена",
  no_ip: "ещё не получал настройку (нет адреса)", no_password: "не задан пароль администратора модели",
  busy: "сейчас разговаривает",
};
async function sendReboot(body: { ids?: number[]; all?: boolean; force: boolean }): Promise<RebootResult | null> {
  error.value = "";
  notice.value = "";
  try {
    const r = await api<RebootResult>("POST", "/api/devices/reboot", body);
    const skipped = r.skipped.map((s) => `${s.mac}: ${REASONS[s.reason] ?? s.reason}`).join("; ");
    const plan = r.queued > r.batch ? ` пачками по ${r.batch} с паузой ${r.pause} с, примерно ${r.seconds} с` : "";
    notice.value = `В очереди ${r.queued}${plan}.` + (skipped ? ` Пропущены: ${skipped}.` : "");
    selected.value = [];
    return r;
  } catch (e) {
    error.value = (e as Error).message;
    return null;
  }
}
async function reboot(force: boolean) {
  const warn = force ? "Перезагрузить выбранные аппараты, даже занятые разговором?" : "Перезагрузить выбранные аппараты?";
  if (confirm(warn)) await sendReboot({ ids: selected.value, force });
}
async function rebootAll() {
  if (confirm("Перезагрузить все телефоны? Они получат команду пачками с паузой; занятые разговором будут пропущены.")) {
    await sendReboot({ all: true, force: false });
  }
}
async function rebootOne(d: DeviceRow) {
  if (!confirm(`Перезагрузить телефон ${d.mac}${d.number ? ` (${d.number})` : ""}?`)) return;
  const r = await sendReboot({ ids: [d.id], force: false });
  if (r?.skipped[0]?.reason === "busy" && confirm("На телефоне идёт разговор. Перезагрузить всё равно? Разговор прервётся.")) {
    await sendReboot({ ids: [d.id], force: true });
  }
}

const cfgDlg = ref<HTMLDialogElement | null>(null);
const cfgName = ref("");
const cfgText = ref("");
const cfgError = ref("");
const sipServer = ref(window.location.hostname);
const needServer = computed(() => cfgError.value.includes("адрес SIP-сервера"));
let cfgDevice: DeviceRow | null = null;

const stats = computed(() => [
  { label: "Всего устройств", value: all.value.length, color: "var(--head)" },
  { label: "Назначены", value: all.value.filter((d) => d.state === "assigned").length, color: "var(--ok)" },
  { label: "Ждут назначения", value: all.value.filter((d) => d.state === "pending").length, color: "var(--amber)" },
  { label: "Не получали настройку", value: all.value.filter((d) => !d.last_fetch_at).length, color: "var(--muted)" },
]);
const keysEd = ref<InstanceType<typeof KeysEditor> | null>(null);
const ctl = ref<InstanceType<typeof PhoneControl> | null>(null);
const sched = ref<InstanceType<typeof RebootSchedule> | null>(null);
const bulkCommands = PHONE_COMMANDS.filter((c) => c.bulk);
async function bulk(c: PhoneCommand) {
  error.value = "";
  notice.value = "";
  if (c.confirm && !confirm(c.confirm)) return;
  try {
    const r = await api<CommandResult>("POST", "/api/devices/command", { ids: selected.value, command: c.id, confirm: !!c.confirm });
    const bad = r.results.filter((x) => !x.ok).map((x) => `${x.mac}: ${x.error}`);
    notice.value = `${c.label}: выполнено ${r.results.length - bad.length} из ${r.results.length}.` + (bad.length ? ` Не удалось: ${bad.join("; ")}` : "");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
const ownKeys = (d: DeviceRow) => models.value.find((m) => m.id === d.model_id)?.key_count ?? 0;

async function load() {
  error.value = "";
  try {
    const params = new URLSearchParams();
    if (q.value.trim()) params.set("q", q.value.trim());
    if (stateFilter.value) params.set("state", stateFilter.value);
    [rows.value, all.value, models.value, templates.value] = await Promise.all([
      api<DeviceRow[]>("GET", `/api/devices?${params}`),
      api<DeviceRow[]>("GET", "/api/devices"),
      api<PhoneModelRow[]>("GET", "/api/phone-models"),
      api<KeyTemplateRow[]>("GET", "/api/key-templates"),
    ]);
    try {
      extensions.value = await api<ExtensionRow[]>("GET", "/api/extensions");
    } catch {
      extensions.value = []; // нет права на добавочные: назначение недоступно
    }
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(async () => { await load(); openFromHash(); window.addEventListener("hashchange", openFromHash); });
onUnmounted(() => window.removeEventListener("hashchange", openFromHash));

function openDlg(d: DeviceRow | null) {
  editId.value = d?.id ?? null;
  originalMac.value = d?.mac ?? "";
  Object.assign(form, {
    profile_id: d?.profile_id ?? null, params: { ...d?.params },
    mac: d?.mac ?? "", model_id: d?.model_id ?? 0, extension_id: d?.extension_id ?? 0,
    extension2_id: d?.extension2_id ?? 0, key_template_id: d?.key_template_id ?? 0, note: d?.note ?? "", modules: d?.modules ?? 0,
    keys: (d?.keys ?? []).map((k) => ({ position: k.position, number: k.number, label: k.label ?? "", mode: k.mode })),
  });
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  if (!form.model_id) {
    dlgError.value = "Выберите модель";
    return;
  }
  const body = {
    ...(editId.value ? { expected_mac: originalMac.value } : {}),
    profile_id: form.profile_id, params: form.params,
    mac: form.mac, model_id: form.model_id, extension_id: form.extension_id || null,
    extension2_id: form.extension_id ? form.extension2_id || null : null,
    key_template_id: form.key_template_id || null,
    note: form.note || null, modules: form.modules,
    keys: form.keys.filter((k) => k.number.trim()).map((k) => ({ ...k, label: k.label || null })),
  };
  const macKey = (s: string) => s.replace(/[^0-9a-f]/gi, "").toLowerCase();
  if (editId.value && macKey(form.mac) !== macKey(originalMac.value)
    && !confirm(`Исправить MAC ${originalMac.value} на ${form.mac}? Прежний MAC перестанет получать настройку, номер и клавиши сохранятся.`)) return;
  try {
    if (editId.value) await api("PUT", `/api/devices/${editId.value}`, body);
    else await api("POST", "/api/devices", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(d: DeviceRow) {
  if (!confirm(`Удалить устройство ${d.mac}?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/devices/${d.id}`);
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
async function saveServer() {
  try {
    await api("PUT", "/api/settings", { values: { "provisioning.sip_server": sipServer.value.trim() } });
    if (cfgDevice) await showConfig(cfgDevice);
  } catch (e) {
    cfgError.value = (e as Error).message;
  }
}
async function showConfig(d: DeviceRow) {
  cfgDevice = d;
  cfgName.value = d.mac;
  cfgText.value = "";
  cfgError.value = "";
  try {
    const r = await api<{ file_name: string; text: string }>("GET", `/api/devices/${d.id}/config`);
    cfgName.value = `${d.mac} · ${r.file_name}`;
    cfgText.value = r.text;
  } catch (e) {
    cfgError.value = (e as Error).message;
  }
  if (!cfgDlg.value?.open) cfgDlg.value?.showModal();
}
</script>

<style scoped>
.more { border: 1px solid var(--border); border-radius: 8px; padding: 10px 14px; display: flex; flex-direction: column; gap: 12px; }
.more > summary { cursor: pointer; font-weight: 500; }
.stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
.stat { padding: 14px 16px; }
.num { font-size: 26px; font-weight: 600; margin-top: 4px; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.wide { width: min(720px, 94vw); max-height: 92vh; overflow-y: auto; }
.tpl { width: 100%; box-sizing: border-box; padding: 10px 12px; border: 1px solid var(--border); border-radius: 8px;
  background: var(--surface); color: var(--text); resize: vertical; font-size: 13px; }
.imp { margin: 0; padding-left: 18px; max-height: 180px; overflow-y: auto; }
.out { margin: 0; padding: 12px; background: var(--soft); border-radius: 8px; overflow-x: auto; white-space: pre-wrap; }
</style>
