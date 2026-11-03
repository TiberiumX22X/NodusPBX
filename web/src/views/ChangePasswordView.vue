<template>
  <AuthCard>
    <form class="form" @submit.prevent="submit">
      <h2 class="title">Смените пароль</h2>
      <p class="muted hint">Пароль выдан администратором или у него истёк срок.</p>
      <label class="field">Текущий пароль
        <input title="Пароль, под которым вы входите сейчас" v-model="oldPassword" type="password" autocomplete="current-password" required />
      </label>
      <label class="field">Новый пароль
        <input title="Новый пароль не короче минимальной длины, заданной на станции" v-model="newPassword" type="password" autocomplete="new-password" required />
      </label>
      <label class="field">Новый пароль ещё раз
        <input title="Повторите новый пароль, чтобы исключить опечатку" v-model="repeat" type="password" autocomplete="new-password" required />
      </label>
      <div v-if="error" role="alert" class="alert">{{ error }}</div>
      <button title="Сохранить новый пароль и продолжить работу" class="primary" :disabled="busy">Сменить пароль</button>
      <button title="Выйти без смены пароля; войти получится только со старым" type="button" @click="logout">Выйти</button>
    </form>
  </AuthCard>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { api } from "../api";
import AuthCard from "../components/AuthCard.vue";
import { logout, refresh } from "../session";

const oldPassword = ref("");
const newPassword = ref("");
const repeat = ref("");
const error = ref("");
const busy = ref(false);

async function submit() {
  error.value = "";
  if (newPassword.value !== repeat.value) {
    error.value = "Новые пароли не совпадают";
    return;
  }
  busy.value = true;
  try {
    await api("POST", "/api/auth/change-password", {
      old_password: oldPassword.value, new_password: newPassword.value,
    });
    await refresh();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
</script>

<style scoped>
.form { display: flex; flex-direction: column; gap: 16px; }
.title { text-align: center; }
.hint { margin: 0; text-align: center; font-size: 14px; }
</style>
