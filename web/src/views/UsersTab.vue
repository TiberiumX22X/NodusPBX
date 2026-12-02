<template>
  <div class="bar">
    <button title="Создаёт учётную запись: логин, роль и временный пароль" class="primary" @click="openAdd">Добавить пользователя</button>
  </div>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section v-if="recovery" class="card pad" aria-label="Код восстановления">
    <h2>Восстановление доступа: {{ recovery.login }}</h2>
    <p>Передайте код пользователю лично. Он действует до {{ formatTime(recovery.expires_at) }}, используется один раз и заменяет прежний код. Пароль и второй фактор пока не изменены.</p>
    <label class="field">Одноразовый код<input title="Одноразовый код: передайте пользователю лично" class="mono" :value="recovery.code" readonly autocomplete="off" /></label>
    <p>На экране входа пользователь нажимает «Забыли пароль?» и сам задаёт новый пароль.</p>
    <button title="Скрыть код восстановления с экрана" @click="recovery = null">Скрыть код</button>
  </section>
  <section class="card scroll">
    <table>
      <thead>
        <tr>
          <th>Логин</th><th>Имя</th><th>Роль</th><th>Двухфакторный вход</th>
          <th>Последний вход</th><th>Состояние</th><th>Действия</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="u in users" :key="u.id">
          <td class="mono strong">{{ u.login }}</td>
          <td>{{ u.full_name || "—" }}</td>
          <td><span class="pill">{{ roleLabel(u.role) }}</span></td>
          <td class="nowrap">
            <span class="dot" :style="{ background: u.has_totp ? 'var(--ok)' : 'var(--amber)' }"></span>
            {{ u.has_totp ? "Включён" : "Выключен" }}
          </td>
          <td class="mono small">{{ formatTime(u.last_login) }}</td>
          <td class="nowrap">
            <span class="dot" :style="{ background: state(u).color }"></span>{{ state(u).text }}
          </td>
          <td class="actions">
            <button title="Снимает блокировку входа после неудачных попыток; пользователь сможет войти снова" v-if="u.locked" @click="act(u, 'unlock')">Разблокировать</button>
            <button title="Задаёт временный пароль; все сессии пользователя будут завершены" @click="openReset(u)">Новый пароль</button>
            <button v-if="u.is_active" :disabled="issuing" title="Выдать одноразовый код на 15 минут; пользователь сам выберет новый пароль" @click="issueRecovery(u)">Код восстановления</button>
            <button title="Удаляет второй фактор; при следующем входе пользователю придётся настроить его заново" v-if="u.has_totp" @click="resetTotp(u)">Сбросить 2FA</button>
            <button title="Запрещает пользователю вход в систему; учётная запись останется, её можно включить снова" v-if="u.is_active && u.id !== myId" class="danger" @click="setActive(u, false)">Отключить</button>
            <button title="Возвращает пользователю возможность входить в систему" v-else-if="!u.is_active" @click="setActive(u, true)">Включить</button>
            <button title="Удаляет учётную запись: вход закрывается, логин освобождается; записи в журнале действий остаются" v-if="u.id !== myId" class="danger" @click="removeUser(u)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!users.length"><td colspan="7" class="muted">Пользователей пока нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="addDlg" class="dlg" @close="addError = ''">
    <form class="form" @submit.prevent="create">
      <h2>Новый пользователь</h2>
      <label class="field">Логин
        <input v-model="form.login" class="mono" required pattern="[A-Za-z0-9._\-]{3,64}"
          title="3–64 символа: латиница, цифры, точка, дефис, подчёркивание" />
      </label>
      <label class="field">Имя
        <input title="Полное имя для списков и журналов, например Иванов Иван" v-model="form.full_name" />
      </label>
      <label class="field">Роль
        <select title="Роль определяет, какие разделы и действия доступны пользователю" v-model.number="form.role_id" required>
          <option :value="0" disabled>Выберите роль</option>
          <option v-for="r in roles" :key="r.id" :value="r.id">{{ roleLabel(r.name) }}</option>
        </select>
      </label>
      <label class="field">Пароль на первый вход
        <input title="Временный пароль; пользователь сменит его при первом входе" v-model="form.password" type="password" autocomplete="new-password" required />
      </label>
      <div class="muted small">Пользователь сменит пароль при первом входе.</div>
      <div v-if="addError" role="alert" class="alert">{{ addError }}</div>
      <div class="row">
        <button title="Закрыть окно без создания пользователя" type="button" @click="addDlg?.close()">Отмена</button>
        <button title="Создаёт учётную запись с указанными логином, ролью и паролем" class="primary">Создать</button>
      </div>
    </form>
  </dialog>

  <dialog ref="resetDlg" class="dlg" @close="resetError = ''">
    <form class="form" @submit.prevent="doReset">
      <h2>Новый пароль для {{ resetUser?.login }}</h2>
      <label class="field">Пароль
        <input title="Новый пароль; все сессии пользователя будут завершены" v-model="resetPassword" type="password" autocomplete="new-password" required />
      </label>
      <div class="muted small">Все сессии пользователя будут завершены, при входе он сменит пароль.</div>
      <div v-if="resetError" role="alert" class="alert">{{ resetError }}</div>
      <div class="row">
        <button title="Закрыть окно, не меняя пароль" type="button" @click="resetDlg?.close()">Отмена</button>
        <button title="Сохраняет новый пароль и завершает все сессии пользователя" class="primary">Задать пароль</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api, type RoleRow, type UserRow } from "../api";
import { formatTime, session } from "../session";
import { roleLabel } from "../labels";

const users = ref<UserRow[]>([]);
const roles = ref<RoleRow[]>([]);
const error = ref("");
const myId = ref<number | null>(null);

const addDlg = ref<HTMLDialogElement | null>(null);
const addError = ref("");
const form = reactive({ login: "", full_name: "", role_id: 0, password: "" });

const resetDlg = ref<HTMLDialogElement | null>(null);
const resetUser = ref<UserRow | null>(null);
const resetPassword = ref("");
const resetError = ref("");

function state(u: UserRow) {
  if (!u.is_active) return { text: "Отключён", color: "var(--err)" };
  if (u.locked) return { text: "Заблокирован", color: "var(--err)" };
  return { text: "Активен", color: "var(--ok)" };
}

const recovery = ref<{ login: string; code: string; expires_at: string } | null>(null);
const issuing = ref(false);
async function issueRecovery(u: UserRow) {
  if (!confirm(`Выдать код восстановления для ${u.login}? Прежний код перестанет действовать.`)) return;
  error.value = ""; recovery.value = null; issuing.value = true;
  try { recovery.value = await api("POST", `/api/users/${u.id}/recovery-code`); }
  catch (e) { error.value = (e as Error).message; }
  finally { issuing.value = false; }
}

async function load() {
  error.value = "";
  try {
    [users.value, roles.value] = await Promise.all([
      api<UserRow[]>("GET", "/api/users"),
      api<RoleRow[]>("GET", "/api/roles"),
    ]);
    myId.value = users.value.find((u) => u.login === session.login)?.id ?? null;
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openAdd() {
  // роль не подставляем: случайно выданные права администратора опаснее лишнего клика
  Object.assign(form, { login: "", full_name: "", password: "", role_id: 0 });
  addDlg.value?.showModal();
}
async function create() {
  addError.value = "";
  if (!form.role_id) {
    addError.value = "Выберите роль";
    return;
  }
  try {
    await api("POST", "/api/users", { ...form, full_name: form.full_name || null });
    addDlg.value?.close();
    await load();
  } catch (e) {
    addError.value = (e as Error).message;
  }
}

function openReset(u: UserRow) {
  resetUser.value = u;
  resetPassword.value = "";
  resetDlg.value?.showModal();
}
async function doReset() {
  resetError.value = "";
  try {
    await api("POST", `/api/users/${resetUser.value!.id}/reset-password`, { password: resetPassword.value });
    resetDlg.value?.close();
    await load();
  } catch (e) {
    resetError.value = (e as Error).message;
  }
}

async function act(u: UserRow, what: "unlock") {
  await run(() => api("POST", `/api/users/${u.id}/${what}`));
}
async function resetTotp(u: UserRow) {
  if (confirm(`Сбросить второй фактор у ${u.login}? При следующем входе он настроит его заново.`))
    await run(() => api("POST", `/api/users/${u.id}/reset-totp`));
}
async function removeUser(u: UserRow) {
  if (confirm(`Удалить пользователя ${u.login}? Вход будет закрыт, учётную запись вернуть нельзя. Записи о его действиях в журнале сохранятся.`))
    await run(() => api("DELETE", `/api/users/${u.id}`));
}
async function setActive(u: UserRow, value: boolean) {
  await run(() => api("PATCH", `/api/users/${u.id}`, { is_active: value }));
}
async function run(fn: () => Promise<unknown>) {
  error.value = "";
  try {
    await fn();
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
</script>

<style scoped>
.bar { display: flex; justify-content: flex-end; }
.strong { font-weight: 500; }
.small { font-size: 13px; }
.nowrap { white-space: nowrap; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.actions button { min-height: 36px; padding: 0 12px; font-size: 13px; }
.dlg { border: 1px solid var(--border); border-radius: 12px; background: var(--surface);
  color: var(--text); padding: 24px; width: min(420px, 92vw); }
.dlg::backdrop { background: rgba(0, 0, 0, 0.45); }
.form { display: flex; flex-direction: column; gap: 16px; }
.row { display: flex; gap: 8px; justify-content: flex-end; }
</style>
