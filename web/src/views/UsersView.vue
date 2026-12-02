<template>
  <header class="head">
    <div>
      <h1>Пользователи и доступ</h1>
      <div class="muted sub">Учётные записи, роли и параметры входа</div>
    </div>
  </header>
  <div class="tabs" role="tablist">
    <button :title="{users:'Учётные записи: создание, пароли, блокировка и сброс 2FA',roles:'Матрица прав по ролям',policy:'Требования к паролям и входу',tokens:'Токены для внешних систем: выпуск и отзыв',login:'Автовыход и второй фактор'}[t.id]" v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="select(t.id)">{{ t.label }}</button>
  </div>
  <UsersTab v-if="tab === 'users' && can('users.manage')" />
  <RolesTab v-else-if="tab === 'roles' && can('users.manage')" />
  <PolicyTab v-else-if="tab === 'policy' && can('settings.edit')" @dirty="dirty=$event" />
  <ApiTokensTab v-else-if="tab === 'tokens' && can('users.manage')" />
  <SettingsView v-else-if="tab === 'login' && can('settings.edit')" section="login" embedded @dirty="dirty=$event" />
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { can } from "../session";
import ApiTokensTab from "./ApiTokensTab.vue";
import SettingsView from "./SettingsView.vue";
import {confirmDiscard} from "../unsavedChanges";
import PolicyTab from "./PolicyTab.vue";
import RolesTab from "./RolesTab.vue";
import UsersTab from "./UsersTab.vue";

const all = [
  { id: "users", label: "Пользователи", perm: "users.manage" },
  { id: "roles", label: "Роли и доступ", perm: "users.manage" },
  { id: "policy", label: "Политика паролей", perm: "settings.edit" },
  { id: "tokens", label: "Токены API", perm: "users.manage" },
  { id: "login", label: "Вход в портал", perm: "settings.edit" },
];
const tabs = computed(() => all.filter((t) => can(t.perm)));
const requested=new URLSearchParams(location.hash.split("?")[1]).get("tab");
const tab = ref(tabs.value.find(t=>t.id===requested)?.id??tabs.value[0]?.id??"");
const dirty=ref(false);
function select(id:string){if(id===tab.value||dirty.value&&!confirmDiscard())return;dirty.value=false;tab.value=id;history.replaceState(null,"",`#/users?tab=${id}`);}
</script>

<style scoped>
.head { display: flex; flex-wrap: wrap; gap: 16px; align-items: center; justify-content: space-between; }
.sub { font-size: 14px; margin-top: 4px; }
.tabs { display: flex; flex-wrap: wrap; gap: 8px; }
.tab { border-radius: 22px; padding: 0 18px; background: var(--surface); }
.tab.on { background: var(--primary); border-color: var(--primary); color: var(--on-primary); font-weight: 600; }
</style>
