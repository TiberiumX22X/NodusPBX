<template>
  <p v-if="session.status === 'loading'" class="loading muted">Загрузка…</p>
  <SetupView v-else-if="session.status === 'anon' && setupOpen" @done="setupOpen = false" />
  <LoginView v-else-if="session.status === 'anon' || session.status === 'mfa_required'" />
  <EnrollView v-else-if="session.status === 'mfa_enroll_required'" />
  <ChangePasswordView v-else-if="session.passwordChangeRequired" />
  <Shell v-else />
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api } from "./api";
import ChangePasswordView from "./views/ChangePasswordView.vue";
import EnrollView from "./views/EnrollView.vue";
import LoginView from "./views/LoginView.vue";
import SetupView from "./views/SetupView.vue";
import Shell from "./views/Shell.vue";
import { refresh, session } from "./session";

const setupOpen = ref(false);
onMounted(async () => {
  await refresh();
  if (session.status === "anon") {
    // на свежей станции вместо входа открывается мастер первоначальной настройки
    try {
      setupOpen.value = (await api<{ open: boolean }>("GET", "/api/setup/status")).open;
    } catch {
      setupOpen.value = false;
    }
  }
});
</script>

<style scoped>
.loading { padding: 32px; }
</style>
