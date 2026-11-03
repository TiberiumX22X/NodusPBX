<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead>
        <tr>
          <th>Право</th>
          <th v-for="r in roles" :key="r.id" class="c">{{ roleLabel(r.name) }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in perms" :key="p.code">
          <td>{{ PERMISSION_LABELS[p.code] ?? p.description ?? p.code }}</td>
          <td v-for="r in roles" :key="r.id" class="c">
            <button :title="`Включает или отключает это право для роли «${roleLabel(r.name)}»; действует сразу`" role="switch" :aria-checked="has(r, p.code)"
              :aria-label="`${PERMISSION_LABELS[p.code] ?? p.code}: ${roleLabel(r.name)}`"
              :disabled="r.name === 'administrator' || saving"
              :class="['sw', { on: has(r, p.code) }]" @click="toggle(r, p.code)">
              <span class="dot"></span>{{ has(r, p.code) ? "Да" : "Нет" }}
            </button>
          </td>
        </tr>
      </tbody>
    </table>
  </section>
  <div class="muted note">Роль «Администратор» всегда имеет все права; изменения действуют сразу.</div>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, type PermissionRow, type RoleRow } from "../api";
import { PERMISSION_LABELS, roleLabel } from "../labels";

const roles = ref<RoleRow[]>([]);
const perms = ref<PermissionRow[]>([]);
const error = ref("");
const saving = ref(false);

async function load() {
  try {
    [roles.value, perms.value] = await Promise.all([
      api<RoleRow[]>("GET", "/api/roles"),
      api<PermissionRow[]>("GET", "/api/permissions"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

const has = (r: RoleRow, code: string) => r.permissions.includes(code);

async function toggle(r: RoleRow, code: string) {
  const codes = has(r, code) ? r.permissions.filter((c) => c !== code) : [...r.permissions, code];
  saving.value = true;
  error.value = "";
  try {
    await api("PUT", `/api/roles/${r.id}/permissions`, { codes });
    r.permissions = codes;
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    saving.value = false;
  }
}
</script>

<style scoped>
.c { text-align: center; }
.sw { min-width: 76px; min-height: 44px; border-radius: 22px; padding: 0 10px; font-size: 13px;
  font-weight: 600; display: inline-flex; align-items: center; justify-content: center; gap: 6px;
  background: var(--bg); color: var(--muted); }
.sw.on { background: var(--soft); color: var(--primary); border-color: var(--primary); }
.sw .dot { background: currentColor; margin: 0; }
.note { font-size: 13px; }
</style>
