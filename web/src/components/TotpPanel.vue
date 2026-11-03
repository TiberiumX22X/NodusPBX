<template>
  <section class="panel" aria-label="Второй фактор">
    <h2>Второй фактор (аутентификатор)</h2>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <p v-if="!st" class="muted">Загрузка…</p>
    <template v-else-if="!st.applies">
      <p class="muted">Для вашей роли второй фактор не используется.</p>
    </template>
    <template v-else-if="st.enabled">
      <p class="ok-note">Второй фактор включён: при входе нужен код из приложения.</p>
      <template v-if="st.can_disable">
        <label class="field">Пароль для отключения
          <input title="Ваш текущий пароль: нужен, чтобы отключить второй фактор" v-model="pw" type="password" autocomplete="current-password" /></label>
        <button title="Отключить второй фактор для вашей учётной записи" class="danger" :disabled="busy || !pw" @click="disable">Отключить</button>
      </template>
      <p v-else class="muted">Администратор станции запретил отключать второй фактор.</p>
    </template>
    <template v-else>
      <p class="muted">Второй фактор не подключён. Подключите приложение-аутентификатор (Google Authenticator, Aegis и т. п.).</p>
      <template v-if="secret">
        <img :src="qr" alt="QR-код для приложения-аутентификатора" class="qr" />
        <div class="muted small">Если сканировать нельзя, введите ключ вручную: <code class="mono">{{ secret }}</code></div>
        <label class="field">Код из 6 цифр
          <input title="Одноразовый код из 6 цифр, который показывает приложение" v-model="code" class="mono" inputmode="numeric" maxlength="6" placeholder="000000" /></label>
        <button title="Проверить код и включить второй фактор" class="primary" :disabled="busy || code.length !== 6" @click="confirm">Подтвердить</button>
      </template>
      <button v-else title="Показать QR-код для приложения-аутентификатора" class="primary" :disabled="busy" @click="start">Подключить</button>
    </template>
  </section>
</template>

<script setup lang="ts">
import QRCode from "qrcode";
import { onMounted, ref, watch } from "vue";
import { api } from "../api";

interface St { applies: boolean; enabled: boolean; can_disable: boolean }
const st = ref<St | null>(null);
const error = ref("");
const busy = ref(false);
const secret = ref("");
const qr = ref("");
const code = ref("");
const pw = ref("");

watch(code, (v) => { code.value = v.replace(/\D/g, "").slice(0, 6); });

async function load() {
  try { st.value = await api<St>("GET", "/api/auth/totp/status"); } catch (e) { error.value = (e as Error).message; }
}
async function run(fn: () => Promise<void>) {
  busy.value = true; error.value = "";
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const start = () => run(async () => {
  const r = await api<{ secret: string; uri: string }>("POST", "/api/auth/totp/enroll");
  secret.value = r.secret;
  qr.value = await QRCode.toDataURL(r.uri, { margin: 1, width: 200 });
});
const confirm = () => run(async () => {
  await api("POST", "/api/auth/totp/confirm", { code: code.value });
  secret.value = ""; code.value = "";
  await load();
});
const disable = () => run(async () => {
  await api("POST", "/api/auth/totp/disable", { password: pw.value });
  pw.value = "";
  await load();
});
onMounted(load);
</script>

<style scoped>
.panel { display: flex; flex-direction: column; gap: 12px; }
.qr { width: 200px; height: 200px; background: #fff; border-radius: 8px; }
.small { font-size: 13px; word-break: break-all; }
</style>
