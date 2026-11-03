<template>
  <header class="head">
    <div>
      <h1>Пользователи и безопасность</h1>
      <div class="muted sub">Учётные записи, права ролей, пароли и журнал действий</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button :title="{users:'Учётные записи: создание, пароли, блокировка и сброс 2FA',roles:'Матрица прав по ролям',policy:'Требования к паролям и входу',tokens:'Токены для внешних систем: выпуск и отзыв',audit:'Журнал действий пользователей'}[t.id]" v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.label }}</button>
  </div>
  <UsersTab v-if="tab === 'users'" />
  <RolesTab v-else-if="tab === 'roles'" />
  <PolicyTab v-else-if="tab === 'policy'" />
  <ApiTokensTab v-else-if="tab === 'tokens'" />
  <AuditTab v-else-if="tab === 'audit'" />
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { can } from "../session";
import ApiTokensTab from "./ApiTokensTab.vue";
import AuditTab from "./AuditTab.vue";
import PolicyTab from "./PolicyTab.vue";
import RolesTab from "./RolesTab.vue";
import UsersTab from "./UsersTab.vue";

const all = [
  { id: "users", label: "Пользователи", perm: "users.manage" },
  { id: "roles", label: "Роли и права", perm: "users.manage" },
  { id: "policy", label: "Политика паролей", perm: "settings.edit" },
  { id: "tokens", label: "Токены API", perm: "users.manage" },
  { id: "audit", label: "Аудит", perm: "audit.view" },
];
const tabs = computed(() => all.filter((t) => can(t.perm)));
const tab = ref("users");
</script>

<style scoped>
.head { display: flex; flex-wrap: wrap; gap: 16px; align-items: center; justify-content: space-between; }
.sub { font-size: 14px; margin-top: 4px; }
.tabs { display: flex; flex-wrap: wrap; gap: 8px; }
.tab { border-radius: 22px; padding: 0 18px; background: var(--surface); }
.tab.on { background: var(--primary); border-color: var(--primary); color: var(--on-primary); font-weight: 600; }
</style>
