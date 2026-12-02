<template>
  <div class="bar">
    <input title="Фильтр списка по части номера или имени" v-model="q" type="search" placeholder="Поиск по номеру или имени" aria-label="Поиск" @input="load" />
    <select title="Показать только номера выбранного профиля прав" v-model.number="profileFilter" aria-label="Профиль" @change="load">
      <option :value="0">Все профили</option>
      <option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.name }}</option>
    </select>
    <button title="Загрузить добавочные из CSV-файла; существующие номера могут обновиться" @click="pickFile">Импорт CSV</button>
    <a title="Скачать все добавочные номера одним CSV-файлом" class="btn" href="/api/extensions-export.csv" download>Экспорт</a>
    <button title="Создать новый добавочный номер" class="primary" @click="openDlg(null)">Добавить номер</button>
    <input data-notip ref="file" type="file" accept=".csv,text/csv" hidden @change="importFile" />
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="note" class="ok-note" role="status">{{ note }}</div>

  <section class="card scroll">
    <table>
      <thead>
        <tr><th>Номер</th><th>Имя</th><th>Профиль прав</th><th>Группы</th><th>Состояние</th><th>Действия</th></tr>
      </thead>
      <tbody>
        <tr v-for="e in rows" :key="e.id">
          <td class="mono strong">{{ e.number }}</td>
          <td>{{ e.name }}</td>
          <td>
            <span v-if="e.profile" class="pill">{{ e.profile }}</span>
            <span v-else-if="e.inherited_profiles.length" class="muted">от группы: {{ e.inherited_profiles.join(", ") }}</span>
            <span v-else class="muted">не назначен</span>
          </td>
          <td class="small">{{ groupNames(e) }}</td>
          <td class="nowrap">
            <span class="dot" :style="{ background: e.status === 'active' ? 'var(--ok)' : 'var(--err)' }"></span>
            {{ e.status === "active" ? "Активен" : "Отключён" }}
          </td>
          <td class="actions">
            <button :title="`Изменить имя, профиль, группы и режимы защиты номера ${e.number}`" class="mini" @click="openDlg(e)">Изменить</button>
            <button :title="`Клавиши телефона номера ${e.number}: на аппарате и на панелях расширения, экспорт и импорт`" class="mini" @click="openKeys(e)">Клавиши</button>
            <a v-if="can('forwarding.edit')" :title="`Настроить переадресацию ${e.number}`" class="btn mini" :href="`#/forwarding?extension=${e.id}`">Переадресация</a>
            <button :title="`Показать SIP-пароль номера ${e.number}; просмотр записывается в журнал действий`" class="mini" @click="showSecret(e)">Пароль SIP</button>
            <button :title="`Удалить номер ${e.number}: телефон перестанет регистрироваться`" class="mini danger" @click="remove(e)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="6" class="muted">Добавочных нет</td></tr>
      </tbody>
    </table>
  </section>

  <KeysEditor ref="keysEd" @saved="note = 'Клавиши сохранены'" />
  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? `Добавочный ${form.number}` : "Новый добавочный" }}</h2>
      <label class="field">Номер
        <input title="Только цифры, до 32 знаков; после создания номер не меняется" v-model="form.number" class="mono" required inputmode="numeric" pattern="[0-9]{1,32}"
          :disabled="!!editId" />
      </label>
      <div v-if="!editId && freeHint" class="muted small">{{ freeHint }}</div>
      <label class="field">Имя
        <input title="Имя сотрудника или место установки, до 128 знаков" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Профиль прав набора
        <select title="Какие направления разрешены номеру; без профиля берутся права его групп" v-model.number="form.profile_id">
          <option :value="0">Не назначен (или от группы)</option>
          <option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.name }}</option>
        </select>
      </label>
      <fieldset v-if="groups.length" class="grp">
        <legend>Группы</legend>
        <label v-for="g in groups" :key="g.id" class="chkline">
          <input :title="`Включить номер в группу ${g.name}: он получит её права`" v-model="form.group_ids" type="checkbox" :value="g.id" /> {{ g.name }}
        </label>
      </fieldset>
      <label class="field">Одновременных регистраций (пусто — по умолчанию станции)
        <input title="Сколько телефонов могут зарегистрироваться на номер одновременно; пусто — значение станции" v-model.number="form.max_registrations" type="number" min="1" />
      </label>
      <label class="field">SRTP
        <select title="Шифрование голоса: обязательное отклонит телефоны без поддержки" v-model="form.srtp_mode">
          <option v-for="m in MODES" :key="m[0]" :value="m[0]">{{ m[1] }}</option>
        </select>
      </label>
      <label class="field">TLS
        <select title="Шифрование сигнализации: обязательное отклонит телефоны без поддержки" v-model="form.tls_mode">
          <option v-for="m in MODES" :key="m[0]" :value="m[0]">{{ m[1] }}</option>
        </select>
      </label>
      <label class="field">Телефон в браузере
        <select title="Включите, если на этом номере будут отвечать в веб-панели диспетчера (софтфон WebRTC); обычный IP-телефон на таком номере работать не будет" v-model="form.webrtc">
          <option :value="false">Нет, обычный телефон</option>
          <option :value="true">Да, софтфон WebRTC</option>
        </select>
      </label>
      <label class="field">Состояние
        <select title="Отключённый номер не регистрируется и не может звонить" v-model="form.status">
          <option value="active">Активен</option>
          <option value="disabled">Отключён</option>
        </select>
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить номер" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>

  <dialog ref="secretDlg" class="dlg">
    <div class="form">
      <h2>Пароль SIP {{ secretFor?.number }}</h2>
      <div v-if="secretError" role="alert" class="alert">{{ secretError }}</div>
      <code v-else class="mono secret">{{ secret }}</code>
      <div class="muted small">Просмотр и смена пароля записываются в журнал действий.</div>
      <div class="row">
        <button title="Создать новый SIP-пароль: телефон с прежним паролем перестанет регистрироваться" type="button" @click="regenerate">Выдать новый</button>
        <button title="Закрыть окно с паролем" class="primary" type="button" @click="secretDlg?.close()">Закрыть</button>
      </div>
    </div>
  </dialog>
</template>

<script setup lang="ts">
import {can} from "../session";
import { onMounted, reactive, ref } from "vue";
import KeysEditor from "../components/KeysEditor.vue";
import { api, type DeviceRow, type ExtensionRow, type PhoneModelRow, type GroupRow, type ProfileRow, type RangeRow } from "../api";

const MODES: [string, string][] = [["off", "Выключен"], ["optional", "По возможности"], ["required", "Обязателен"]];

const rows = ref<ExtensionRow[]>([]);
const profiles = ref<ProfileRow[]>([]);
const groups = ref<GroupRow[]>([]);
const ranges = ref<RangeRow[]>([]);
const keysEd = ref<InstanceType<typeof KeysEditor> | null>(null);
async function openKeys(e: ExtensionRow) {
  error.value = note.value = "";
  try {
    const [devs, models] = await Promise.all([
      api<DeviceRow[]>("GET", `/api/devices?q=${encodeURIComponent(e.number)}`),
      api<PhoneModelRow[]>("GET", "/api/phone-models"),
    ]);
    const d = devs.find((x) => x.number === e.number || x.number2 === e.number);
    if (!d) {
      error.value = `У номера ${e.number} нет телефона в реестре устройств: добавьте его в «Телефоны → Устройства».`;
      return;
    }
    const own = models.find((m) => m.id === d.model_id)?.key_count ?? 0;
    if (!own) {
      error.value = `Для модели ${d.model ?? ""} не задано число клавиш: укажите его в «Телефоны → Модели».`;
      return;
    }
    keysEd.value?.open(d, own);
  } catch (err) {
    error.value = (err as Error).message;
  }
}
const q = ref(new URLSearchParams(location.hash.split("?")[1] ?? "").get("q") ?? "");
const profileFilter = ref(0);
const error = ref("");
const note = ref("");
const file = ref<HTMLInputElement | null>(null);

const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const form = reactive({
  number: "", name: "", profile_id: 0, group_ids: [] as number[],
  max_registrations: null as number | null, srtp_mode: "off", tls_mode: "off", webrtc: false, status: "active",
});
const freeHint = ref("");

const secretDlg = ref<HTMLDialogElement | null>(null);
const secretFor = ref<ExtensionRow | null>(null);
const secret = ref("");
const secretError = ref("");

async function load() {
  error.value = "";
  try {
    const params = new URLSearchParams();
    if (q.value.trim()) params.set("q", q.value.trim());
    if (profileFilter.value) params.set("profile_id", String(profileFilter.value));
    [rows.value, profiles.value, groups.value, ranges.value] = await Promise.all([
      api<ExtensionRow[]>("GET", `/api/extensions?${params}`),
      api<ProfileRow[]>("GET", "/api/profiles"),
      api<GroupRow[]>("GET", "/api/groups"),
      api<RangeRow[]>("GET", "/api/ranges"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

const groupNames = (e: ExtensionRow) =>
  e.group_ids.map((id) => groups.value.find((g) => g.id === id)?.name).filter(Boolean).join(", ") || "—";

function openDlg(e: ExtensionRow | null) {
  editId.value = e?.id ?? null;
  Object.assign(form, {
    number: e?.number ?? "", name: e?.name ?? "", profile_id: e?.profile_id ?? 0,
    group_ids: [...(e?.group_ids ?? [])], max_registrations: e?.max_registrations ?? null,
    srtp_mode: e?.srtp_mode ?? "off", tls_mode: e?.tls_mode ?? "off", webrtc: e?.webrtc ?? false, status: e?.status ?? "active",
  });
  const free = ranges.value.filter((r) => r.next_free).map((r) => r.next_free);
  freeHint.value = free.length ? `Свободные номера в диапазонах начинаются с: ${free.join(", ")}` : "Сначала добавьте диапазон номеров";
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body = { ...form, profile_id: form.profile_id || null, max_registrations: form.max_registrations || null };
  try {
    if (editId.value) {
      await api("PUT", `/api/extensions/${editId.value}`, body);
    } else {
      const created = await api<ExtensionRow>("POST", "/api/extensions", body);
      secretFor.value = created;
      secret.value = created.sip_password ?? "";
      secretError.value = "";
      dlg.value?.close();
      await load();
      secretDlg.value?.showModal();
      return;
    }
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}

async function remove(e: ExtensionRow) {
  if (!confirm(`Удалить добавочный ${e.number}?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/extensions/${e.id}`);
    await load();
  } catch (err) {
    error.value = (err as Error).message;
  }
}

async function showSecret(e: ExtensionRow) {
  secretFor.value = e;
  secret.value = "";
  secretError.value = "";
  try {
    secret.value = (await api<{ sip_password: string }>("GET", `/api/extensions/${e.id}/secret`)).sip_password;
  } catch (err) {
    secretError.value = (err as Error).message;
  }
  secretDlg.value?.showModal();
}
async function regenerate() {
  if (!secretFor.value || !confirm("Выдать новый пароль? Телефон с прежним паролем перестанет регистрироваться.")) return;
  try {
    secret.value = (await api<{ sip_password: string }>("POST", `/api/extensions/${secretFor.value.id}/secret`)).sip_password;
    secretError.value = "";
  } catch (err) {
    secretError.value = (err as Error).message;
  }
}

function pickFile() {
  file.value?.click();
}
async function importFile(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  if (!f) return;
  error.value = "";
  note.value = "";
  try {
    const r = await api<{ created: string[]; errors: { line: number; error: string }[] }>(
      "POST", "/api/extensions-import", { csv: await f.text() });
    note.value = `Создано: ${r.created.length}. Ошибок: ${r.errors.length}` +
      (r.errors.length ? ` — ${r.errors.slice(0, 5).map((x) => `строка ${x.line}: ${x.error}`).join("; ")}` : "");
    await load();
  } catch (err) {
    error.value = (err as Error).message;
  } finally {
    input.value = "";
  }
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.btn { display: inline-flex; align-items: center; min-height: 44px; padding: 0 18px; border-radius: 8px;
  border: 1px solid var(--border); background: var(--surface); color: var(--text); text-decoration: none; }
.grp { border: 1px solid var(--border); border-radius: 8px; display: flex; flex-direction: column; gap: 8px; }
.chkline { display: flex; align-items: center; gap: 8px; font-size: 14px; }
.chkline input { min-height: 0; width: 18px; height: 18px; }
.secret { font-size: 18px; padding: 12px; background: var(--soft); border-radius: 8px; word-break: break-all; }
</style>
