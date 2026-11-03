<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <SettingsForm v-if="can('settings.edit')" :fields="SIPGUARD_FIELDS" :lead="SIPGUARD_LEAD" save-title="Сохранить настройки защиты SIP" />
  <section v-if="can('antifraud.manage')" class="card panel">
    <form class="setting-line" @submit.prevent="add">
      <span class="lbl">Заблокировать адрес вручную<span class="muted hint">Один IP-адрес; срок 0 — навсегда</span></span>
      <input title="IP-адрес, который нужно закрыть, например 203.0.113.5" v-model="ip" class="mono" required aria-label="IP-адрес" />
      <input title="Срок блокировки в минутах; 0 — навсегда" v-model.number="minutes" type="number" min="0" class="num" aria-label="Срок, минут" />
      <button title="Добавить адрес в список блокировок" class="primary">Заблокировать</button>
    </form>
  </section>
  <section class="card scroll">
    <table>
      <thead><tr><th>Адрес</th><th>Причина</th><th>Откуда</th><th>Ошибок</th><th>Учётная запись</th><th>С</th><th>До</th><th></th></tr></thead>
      <tbody>
        <tr v-for="b in rows" :key="b.id">
          <td class="mono">{{ b.ip }}</td>
          <td>{{ b.reason }}</td>
          <td>{{ b.source === "auto" ? "Автоматически" : "Вручную" }}</td>
          <td class="mono">{{ b.failures || "—" }}</td>
          <td class="mono">{{ b.account || "—" }}</td>
          <td class="mono small nowrap">{{ when(b.created_at) }}</td>
          <td class="mono small nowrap">{{ b.until ? when(b.until) : "навсегда" }}</td>
          <td class="actions">
            <button v-if="can('antifraud.manage')" :title="`Снять блокировку с адреса ${b.ip}`" class="mini" @click="remove(b)">Снять</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="8" class="muted">Заблокированных адресов нет</td></tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { when } from "../format";
import { onMounted, ref } from "vue";
import { api } from "../api";
import { can } from "../session";
import SettingsForm from "../components/SettingsForm.vue";
import { SIPGUARD_FIELDS, SIPGUARD_LEAD } from "../settingsFields";

interface Ban { id: number; ip: string; reason: string; source: string; failures: number; account: string | null; created_at: string; until: string | null }
const rows = ref<Ban[]>([]);
const error = ref("");
const ip = ref("");
const minutes = ref(60);

async function load() {
  try {
    rows.value = await api<Ban[]>("GET", "/api/sipguard/bans");
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);
async function add() {
  error.value = "";
  try {
    await api("POST", "/api/sipguard/bans", { ip: ip.value, minutes: minutes.value });
    ip.value = "";
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
async function remove(b: Ban) {
  error.value = "";
  try {
    await api("DELETE", `/api/sipguard/bans/${b.id}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
</script>
