<template>
  <div class="bar spread">
    <span class="muted small">Внешние линии: провайдеры и другие станции.</span>
    <button title="Подключить нового провайдера или другую станцию" class="primary" @click="openDlg(null)">Добавить транк</button>
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead>
        <tr><th>Название</th><th>Адрес</th><th>Каналов</th><th>Кодеки</th><th>Связь</th><th>Действия</th></tr>
      </thead>
      <tbody>
        <tr v-for="t in rows" :key="t.id">
          <td class="strong">{{ t.name }}<span v-if="!t.enabled" class="muted"> · выключен</span></td>
          <td class="mono">{{ t.host }}:{{ t.port }} {{ t.transport }}</td>
          <td>{{ t.max_channels }}</td>
          <td class="mono small">{{ t.codecs.join(", ") || "—" }}</td>
          <td>
            <span v-if="t.last_check_at" :class="t.last_check_ok ? 'okc' : 'badc'">
              {{ t.last_check_ok ? "Отвечает" : "Не отвечает" }}</span>
            <span v-else class="muted">Не проверялся</span>
            <div v-if="t.last_check_note" class="muted small">{{ t.last_check_note }}</div>
          </td>
          <td class="actions">
            <button :title="`Проверить, отвечает ли транк ${t.name} на запросы`" class="mini" @click="check(t)">Проверить связь</button>
            <button :title="`Изменить адрес, кодеки, число каналов и учётные данные транка ${t.name}`" class="mini" @click="openDlg(t)">Изменить</button>
            <button :title="`Удалить транк ${t.name}: маршруты через него перестанут работать`" class="mini danger" @click="remove(t)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="6" class="muted">Транков нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Транк" : "Новый транк" }}</h2>
      <label class="field">Название
        <input title="Понятное имя транка, до 128 знаков, например «Провайдер 1»" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Адрес провайдера
        <input title="Имя или IP-адрес SIP-сервера провайдера" v-model="form.host" required class="mono" />
      </label>
      <label class="field">Порт
        <input title="SIP-порт провайдера от 1 до 65535, обычно 5060 или 5061" v-model.number="form.port" type="number" min="1" max="65535" />
      </label>
      <label class="field">Транспорт
        <select title="Протокол связи с провайдером; TLS шифрует сигнализацию" v-model="form.transport">
          <option value="udp">UDP</option><option value="tcp">TCP</option><option value="tls">TLS</option>
        </select>
      </label>
      <label class="field">Кодеки через запятую
        <input title="Кодеки в порядке предпочтения через запятую, например alaw, ulaw" v-model="codecs" class="mono" placeholder="alaw, ulaw" />
      </label>
      <label class="field">Число каналов
        <input title="Сколько вызовов одновременно допускается через транк, от 1 до 10000" v-model.number="form.max_channels" type="number" min="1" max="10000" />
      </label>
      <label class="field">Логин
        <input title="Логин для входа к провайдеру; пусто — вход по адресу" v-model="form.auth_user" autocomplete="off" />
      </label>
      <label class="field">Пароль
        <input title="Пароль от провайдера; пустое поле оставляет сохранённый пароль без изменений" v-model="password" type="password" autocomplete="new-password"
          :placeholder="hasPassword ? 'Задан; оставьте пустым, чтобы не менять' : ''" />
      </label>
      <label v-if="hasPassword" class="chk"><input title="При сохранении сохранённый пароль будет стёрт без возможности восстановления" v-model="clearPassword" type="checkbox" /> Убрать пароль</label>
      <label class="chk"><input title="Станция сама регистрируется у провайдера; нужно, если он так требует" v-model="form.register" type="checkbox" /> Регистрироваться на стороне провайдера</label>
      <label class="chk"><input title="Выключенный транк сохраняется, но звонки через него не идут" v-model="form.enabled" type="checkbox" /> Включён</label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить транк" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api, type TrunkRow } from "../api";

const rows = ref<TrunkRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const codecs = ref("");
const password = ref("");
const hasPassword = ref(false);
const clearPassword = ref(false);
const form = reactive({
  name: "", host: "", port: 5060, transport: "udp", max_channels: 30, auth_user: "",
  register: false, enabled: true,
});

async function load() {
  try {
    rows.value = await api<TrunkRow[]>("GET", "/api/trunks");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(t: TrunkRow | null) {
  editId.value = t?.id ?? null;
  Object.assign(form, {
    name: t?.name ?? "", host: t?.host ?? "", port: t?.port ?? 5060, transport: t?.transport ?? "udp",
    max_channels: t?.max_channels ?? 30, auth_user: t?.auth_user ?? "", register: t?.register ?? false,
    enabled: t?.enabled ?? true,
  });
  codecs.value = (t?.codecs ?? ["alaw", "ulaw"]).join(", ");
  password.value = "";
  clearPassword.value = false;
  hasPassword.value = t?.has_password ?? false;
  dlg.value?.showModal();
}
async function save() {
  dlgError.value = "";
  const body: Record<string, unknown> = {
    ...form, auth_user: form.auth_user || null,
    codecs: codecs.value.split(",").map((x) => x.trim()).filter(Boolean),
  };
  if (clearPassword.value) body.auth_password = "";
  else if (password.value) body.auth_password = password.value;
  try {
    if (editId.value) await api("PUT", `/api/trunks/${editId.value}`, body);
    else await api("POST", "/api/trunks", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function run(fn: () => Promise<unknown>) {
  error.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
const check = (t: TrunkRow) => run(() => api("POST", `/api/trunks/${t.id}/check`));
async function remove(t: TrunkRow) {
  if (confirm(`Удалить транк «${t.name}»?`)) await run(() => api("DELETE", `/api/trunks/${t.id}`));
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.okc { color: var(--ok, #1a7f37); font-weight: 500; }
.badc { color: var(--danger, #b42318); font-weight: 500; }
.chk { display: flex; gap: 8px; align-items: center; }
.chk input { min-height: 0; width: 18px; height: 18px; }
</style>
