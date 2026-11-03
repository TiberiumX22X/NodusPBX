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
// второй шаг показываем, когда пароль уже принят и нужен код
const step = ref<"password" | "code">(session.status === "mfa_required" ? "code" : "password");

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
.who { color: var(--text); }
.code { min-height: 56px; font-size: 28px; letter-spacing: 10px; text-align: center; }
</style>
