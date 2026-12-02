<template>
  <AuthCard>
    <form v-if="step === 'password'" class="form" @submit.prevent="submitPassword">
      <h2 class="title">Вход в систему</h2>
      <label class="field">Логин
        <input title="Логин учётной записи администратора, выданный при создании" v-model="loginName" class="mono" autocomplete="username" required autofocus />
      </label>
      <label class="field">Пароль
        <input title="Пароль учётной записи; регистр букв учитывается" v-model="password" type="password" autocomplete="current-password" required />
      </label>
      <div v-if="error" role="alert" class="alert">{{ error }}</div>
      <button title="Проверить логин и пароль и перейти к вводу кода" class="primary" :disabled="busy">Войти</button>
      <button title="Восстановить доступ по одноразовому коду администратора" type="button" :disabled="busy" @click="openRecovery">Забыли пароль?</button>
      <p v-if="notice" role="status" class="hint">{{ notice }}</p>
    </form>

    <form v-else-if="step === 'recovery'" class="form" @submit.prevent="recoverPassword">
      <h2 class="title">Восстановление пароля</h2>
      <p class="muted hint">Получите у администратора одноразовый код. Он действует 15 минут. Затем задайте новый пароль.</p>
      <label class="field">Логин<input title="Логин пользователя, которому выдан код" v-model="loginName" autocomplete="username" required maxlength="64" /></label>
      <label class="field">Код восстановления<input title="Одноразовый код восстановления от администратора" v-model="recoveryCode" autocomplete="off" required type="password" maxlength="200" /></label>
      <label class="field">Новый пароль<input title="Новый пароль для входа в портал" v-model="newPassword" autocomplete="new-password" required type="password" maxlength="1024" /></label>
      <label class="field">Повторите новый пароль<input title="Повторите новый пароль для проверки" v-model="repeatPassword" autocomplete="new-password" required type="password" maxlength="1024" /></label>
      <div v-if="error" role="alert" class="alert">{{ error }}</div>
      <button class="primary" :disabled="busy" title="Установить новый пароль по одноразовому коду">Восстановить пароль</button>
      <button title="Вернуться к форме входа без восстановления пароля" type="button" :disabled="busy" @click="cancelRecovery">Вернуться ко входу</button>
      <details class="help muted">
        <summary>Где получить код?</summary>
        <p>Администратор выдаёт его в разделе «Пользователи» кнопкой «Код восстановления». Если доступ потерян у единственного администратора, владелец станции может выдать код через SSH: <code>nodus-cli password-recovery ЛОГИН</code>.</p>
      </details>
    </form>

    <form v-else class="form" @submit.prevent="submitCode">
      <h2 class="title">Двухфакторный вход</h2>
      <p class="muted hint">
        Введите 6 цифр из приложения-аутентификатора для пользователя
        <b class="mono who">{{ loginName }}</b>
      </p>
      <input title="Одноразовый код из 6 цифр, который показывает приложение-аутентификатор" v-model="code" class="mono code" inputmode="numeric" maxlength="6"
        aria-label="Код из 6 цифр" placeholder="000000" autocomplete="one-time-code" autofocus />
      <div v-if="error" role="alert" class="alert">{{ error }}</div>
      <button title="Проверить код и войти в систему" class="primary" :disabled="busy || code.length !== 6">Подтвердить</button>
      <button title="Вернуться к вводу логина и пароля" type="button" @click="back">Назад</button>
    </form>
  </AuthCard>
</template>

<script setup lang="ts">
import { ref, watch } from "vue";
import { api } from "../api";
import AuthCard from "../components/AuthCard.vue";
import { refresh, session } from "../session";

const loginName = ref("");
const password = ref("");
const code = ref("");
const error = ref("");
const busy = ref(false);
const recoveryCode = ref("");
const newPassword = ref("");
const repeatPassword = ref("");
const notice = ref("");
// второй шаг показываем, когда пароль уже принят и нужен код
const step = ref<"password" | "code" | "recovery">(session.status === "mfa_required" ? "code" : "password");

function clearRecovery() {
  recoveryCode.value = newPassword.value = repeatPassword.value = "";
}
function openRecovery() {
  password.value = code.value = error.value = notice.value = "";
  clearRecovery(); step.value = "recovery";
}
function cancelRecovery() {
  clearRecovery(); error.value = ""; step.value = "password";
}
async function recoverPassword() {
  error.value = "";
  if (newPassword.value !== repeatPassword.value) { error.value = "Пароли не совпадают"; return; }
  busy.value = true;
  try {
    await api("POST", "/api/auth/recover-password", { login: loginName.value.trim(), code: recoveryCode.value.trim(), new_password: newPassword.value });
    clearRecovery(); password.value = ""; step.value = "password";
    notice.value = "Пароль изменён. Войдите с новым паролем. Второй фактор сохранён.";
  } catch (e) { error.value = (e as Error).message; }
  finally { busy.value = false; }
}

watch(code, (v) => { code.value = v.replace(/\D/g, "").slice(0, 6); });

async function submitPassword() {
  busy.value = true;
  error.value = "";
  try {
    await api("POST", "/api/auth/login", { login: loginName.value.trim(), password: password.value });
    password.value = "";
    await refresh();
    if (session.status === "mfa_required") step.value = "code";
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

async function submitCode() {
  busy.value = true;
  error.value = "";
  try {
    await api("POST", "/api/auth/totp/verify", { code: code.value });
    await refresh();
  } catch (e) {
    error.value = (e as Error).message;
    code.value = "";
    await refresh(); // сессию могли сбросить после блокировки
    if (session.status === "anon") step.value = "password";
  } finally {
    busy.value = false;
  }
}

async function back() {
  await api("POST", "/api/auth/logout").catch(() => undefined);
  await refresh();
  code.value = "";
  step.value = "password";
}
</script>

<style scoped>
.form { display: flex; flex-direction: column; gap: 16px; }
.title { text-align: center; }
.hint { margin: 0; text-align: center; font-size: 14px; line-height: 1.45; }
.help { font-size: 14px; line-height: 1.45; }
.help summary { cursor: pointer; }
.help code { overflow-wrap: anywhere; }
.who { color: var(--text); }
.code { min-height: 56px; font-size: 28px; letter-spacing: 10px; text-align: center; }
</style>
