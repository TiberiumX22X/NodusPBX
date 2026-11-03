<template>
  <AuthCard>
    <form class="form" @submit.prevent="confirm">
      <h2 class="title">Настройка второго фактора</h2>
      <p class="muted hint">
        Отсканируйте код в приложении-аутентификаторе (Google Authenticator, Aegis и т. п.),
        затем введите 6 цифр из приложения.
      </p>
      <img v-if="qr" :src="qr" alt="QR-код для приложения-аутентификатора" class="qr" />
      <div v-if="secret" class="manual">
        <span class="muted">Если сканировать нельзя, введите ключ вручную:</span>
        <code class="mono secret">{{ secret }}</code>
      </div>
      <input title="Одноразовый код из 6 цифр, который показывает приложение-аутентификатор" v-model="code" class="mono code" inputmode="numeric" maxlength="6"
        aria-label="Код из 6 цифр" placeholder="000000" autocomplete="one-time-code" />
      <div v-if="error" role="alert" class="alert">{{ error }}</div>
      <button title="Проверить код и включить второй фактор для вашей учётной записи" class="primary" :disabled="busy || code.length !== 6">Подтвердить</button>
      <button v-if="session.canSkip" title="Войти без второго фактора; подключить его можно позже в меню «Второй фактор»" type="button" :disabled="busy" @click="skip">Пропустить</button>
      <button title="Выйти без настройки второго фактора" type="button" @click="cancel">Выйти</button>
    </form>
  </AuthCard>
</template>

<script setup lang="ts">
import QRCode from "qrcode";
import { onMounted, ref, watch } from "vue";
import { api } from "../api";
import AuthCard from "../components/AuthCard.vue";
import { logout, refresh, session } from "../session";

const qr = ref("");
const secret = ref("");
const code = ref("");
const error = ref("");
const busy = ref(false);

watch(code, (v) => { code.value = v.replace(/\D/g, "").slice(0, 6); });

onMounted(async () => {
  try {
    const r = await api<{ secret: string; uri: string }>("POST", "/api/auth/totp/enroll");
    secret.value = r.secret;
    qr.value = await QRCode.toDataURL(r.uri, { margin: 1, width: 220 });
  } catch (e) {
    error.value = (e as Error).message;
  }
});

async function confirm() {
  busy.value = true;
  error.value = "";
  try {
    await api("POST", "/api/auth/totp/confirm", { code: code.value });
    await refresh();
  } catch (e) {
    error.value = (e as Error).message;
    code.value = "";
  } finally {
    busy.value = false;
  }
}

async function skip() {
  busy.value = true;
  error.value = "";
  try {
    await api("POST", "/api/auth/totp/skip");
    await refresh();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}

async function cancel() {
  await logout();
}
</script>

<style scoped>
.form { display: flex; flex-direction: column; gap: 16px; }
.title { text-align: center; }
.hint { margin: 0; font-size: 14px; line-height: 1.45; text-align: center; }
.qr { align-self: center; width: 220px; height: 220px; background: #fff; border-radius: 8px; }
.manual { display: flex; flex-direction: column; gap: 4px; font-size: 13px; text-align: center; }
.secret { word-break: break-all; color: var(--text); font-size: 14px; }
.code { min-height: 56px; font-size: 28px; letter-spacing: 10px; text-align: center; }
</style>
