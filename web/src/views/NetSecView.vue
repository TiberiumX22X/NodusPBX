<template>
  <header class="head">
    <div>
      <h1>Защита сети</h1>
      <div class="muted sub">Кто может обращаться к станции по сети и как она защищается от подбора паролей</div>
    </div>
  </header>

  <div class="tabs" role="tablist">
    <button v-for="t in tabs" :key="t.id" :title="t.tip" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="select(t.id)">{{ t.title }}</button>
  </div>

  <FirewallTab v-if="tab === 'rules'" />
  <SipGuardTab v-else-if="tab === 'sip'" />
  <SettingsForm v-else-if="tab === 'phones'" @dirty="dirty=$event" :fields="PHONENETS_FIELDS" :lead="PHONENETS_LEAD" save-title="Сохранить сети, которым выдаются настройки телефонов" />
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import {confirmDiscard} from "../unsavedChanges";
import { can } from "../session";
import SettingsForm from "../components/SettingsForm.vue";
import { PHONENETS_FIELDS, PHONENETS_LEAD } from "../settingsFields";
import FirewallTab from "./FirewallTab.vue";
import SipGuardTab from "./SipGuardTab.vue";

const all = [
  { id: "rules", title: "Сети и правила", perm: "nodes.manage", tip: "Список сетей, правила доступа к порталу, SSH, SIP и голосу, применение с автооткатом" },
  { id: "sip", title: "Защита SIP", perm: "antifraud.view", tip: "Адреса, закрытые за подбор пароля SIP, и настройки защиты" },
  { id: "phones", title: "Сети телефонов", perm: "settings.edit", tip: "Из каких сетей телефоны могут получать свои настройки по HTTP" },
];
const tabs = computed(() => all.filter((t) => can(t.perm)));
const dirty=ref(false);
function select(id:string){if(id===tab.value||dirty.value&&!confirmDiscard())return;dirty.value=false;tab.value=id;}
const tab = ref(all.find((t) => can(t.perm))?.id ?? "rules");
</script>
