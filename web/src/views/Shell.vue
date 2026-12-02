<template>
  <WallboardView v-if="page === 'wallboard' && can('reports.view')" />
  <div v-else class="layout">
    <aside :class="['side', { open: menuOpen }]">
      <div class="top">
        <Brand class="brand" :size="28" />
        <StationDot v-if="can('audit.view')" />
        <button class="burger" type="button" :aria-expanded="menuOpen" aria-controls="main-nav" title="Показать или скрыть меню разделов" @click="menuOpen = !menuOpen">{{ menuOpen ? "✕ Закрыть" : "☰ Меню" }}</button>
      </div>
      <SidebarNavigation :page="page" :open-events="openEvents" />
      <div class="me">
        <div class="who">{{ session.fullName || session.login }}</div>
        <div class="muted role">{{ roleLabel }}</div>
        <button title="Подключить или отключить второй фактор (аутентификатор) для вашей учётной записи" @click="totpOpen = !totpOpen">Второй фактор</button>
        <button title="Завершить сеанс и вернуться на страницу входа" @click="logout">Выйти</button>
      </div>
    </aside>
    <main class="main">
      <GlobalSearch />
      <IdleLogout />
      <TotpPanel v-if="totpOpen" class="card pad" />
      <NetChangeBar />
      <FirewallBar />
      <MonitorView v-if="page === 'monitor' && can('reports.view')" />
      <CallsView v-else-if="page === 'calls' && can('reports.view')" />
      <RecordingsView v-else-if="page === 'recordings' && can('recordings.listen')" />
      <ReportsView v-else-if="page === 'reports' && can('reports.view')" />
      <VoicemailView v-else-if="page === 'voicemail' && (can('voicemail.listen') || can('extensions.edit'))" />
      <QueueReportsView v-else-if="page === 'queuereports' && can('reports.view')" />
      <QualityView v-else-if="page === 'quality' && can('reports.view')" />
      <TranscriptsView v-else-if="page === 'transcripts' && can('recordings.listen')" />
      <AlertView v-else-if="page === 'alert' && (can('alert.send') || can('alert.manage'))" />
      <PagingView v-else-if="page === 'paging' && can('paging.send')" />
      <ExtensionsView :key="routeKey" v-else-if="page === 'extensions' && can('extensions.edit')" />
      <DispatchView v-else-if="page === 'dispatch' && can('dispatcher.use')" />
      <OutboundStatsView v-else-if="page === 'outstats' && can('reports.view')" />
      <ForwardingView :key="routeKey" v-else-if="page === 'forwarding' && can('forwarding.edit')" />
      <DirectoryView :key="routeKey" v-else-if="page === 'directory' && can('extensions.edit')" />
      <PhonesView v-else-if="PHONE_PAGES.includes(page) && can('devices.edit')" :tab="page" />
      <RoutingView v-else-if="page === 'routing' && can('routes.edit')" />
      <NetSecView v-else-if="page === 'netsec' && (can('nodes.manage') || can('antifraud.view') || can('settings.edit'))" />
      <AntifraudView v-else-if="page === 'antifraud' && can('antifraud.view')" />
      <SoundsView v-else-if="page === 'sounds' && can('routes.edit')" />
      <CallflowView v-else-if="page === 'callflow' && can('routes.edit')" />

      <ConferenceWorkspaceView v-else-if="(page === 'conferences' || page === 'confop') && (can('routes.edit') || can('conferences.operate'))" />
      <NumberingView v-else-if="page === 'numbering' && can('extensions.edit')" />
      <NodesView v-else-if="page === 'nodes' && can('nodes.manage')" />
      <BackupsView v-else-if="page === 'backups' && can('nodes.manage')" />
      <MaintenanceView v-else-if="page === 'maintenance' && can('nodes.manage')" />
      <EventsView v-else-if="page === 'events' && (can('audit.view') || can('settings.edit'))" />
      <SettingsView :key="routeKey" v-else-if="page === 'settings' && can('settings.edit')" />
      <UsersView :key="routeKey" v-else-if="page === 'users' && (can('users.manage') || can('settings.edit'))" />
      <ReadinessView v-else-if="page==='readiness' && can('nodes.manage')" />
      <SystemToolView v-else-if="page==='audit' && can('audit.view')" kind="audit" />
      <SystemToolView v-else-if="['certs','update','os','config'].includes(page) && can('nodes.manage')" :kind="page as 'certs'|'update'|'os'|'config'" />
      <section v-else role="alert" class="card pad"><h1>Раздел недоступен</h1><p>Адрес не найден или у вашей учётной записи нет доступа. Выберите доступный раздел в меню.</p></section>
    </main>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import GlobalSearch from "../components/GlobalSearch.vue";
import IdleLogout from "../components/IdleLogout.vue";
import TotpPanel from "../components/TotpPanel.vue";
import NetChangeBar from "../components/NetChangeBar.vue";
import FirewallBar from "../components/FirewallBar.vue";
import Brand from "../components/Brand.vue";
import { api, type EventSummary } from "../api";
import { can, logout, session } from "../session";
import CallsView from "./CallsView.vue";
import RecordingsView from "./RecordingsView.vue";
import MonitorView from "./MonitorView.vue";
import StationDot from "../components/StationDot.vue";
import { refreshOverview } from "../stationStatus";
import EventsView from "./EventsView.vue";
import BackupsView from "./BackupsView.vue";
import SidebarNavigation from "../components/SidebarNavigation.vue";
import MaintenanceView from "./MaintenanceView.vue";
import NodesView from "./NodesView.vue";
import ReportsView from "./ReportsView.vue";
import PagingView from "./PagingView.vue";
import AlertView from "./AlertView.vue";
import QualityView from "./QualityView.vue";
import TranscriptsView from "./TranscriptsView.vue";
import QueueReportsView from "./QueueReportsView.vue";
import VoicemailView from "./VoicemailView.vue";
import WallboardView from "./WallboardView.vue";
import PhonesView from "./PhonesView.vue";
import DirectoryView from "./DirectoryView.vue";
import SoundsView from "./SoundsView.vue";
import OutboundStatsView from "./OutboundStatsView.vue";
import DispatchView from "./DispatchView.vue";
import ExtensionsView from "./ExtensionsView.vue";
import ForwardingView from "./ForwardingView.vue";
import NumberingView from "./NumberingView.vue";
import AntifraudView from "./AntifraudView.vue";
import CallflowView from "./CallflowView.vue";
import ConferenceWorkspaceView from "./ConferenceWorkspaceView.vue";
import RoutingView from "./RoutingView.vue";
import SettingsView from "./SettingsView.vue";
import ReadinessView from "./ReadinessView.vue";
import SystemToolView from "./SystemToolView.vue";
import UsersView from "./UsersView.vue";
import NetSecView from "./NetSecView.vue";

const page = ref("");
const routeKey = ref("");
const PHONE_PAGES = ["devices", "models", "firmware", "phoneprofiles", "keytemplates"];
const menuOpen = ref(false); // на узком экране меню свёрнуто и раскрывается кнопкой
const totpOpen = ref(false);

watch(page, () => { totpOpen.value = false; }); // панель закрывается при переходе на другую страницу
const ROLES: Record<string, string> = {
  administrator: "Администратор", operator: "Оператор", dispatcher: "Диспетчер", auditor: "Аудитор",
  conference_operator: "Оператор конференций",
};
const roleLabel = computed(() => ROLES[session.role] ?? session.role);

function readHash() {
  menuOpen.value = false;
  let wanted = location.hash.replace(/^#\//, "").split("?")[0] ?? "";
  const params = new URLSearchParams(location.hash.split("?")[1]);
  if(wanted==="maintenance"&&["certs","update","os","config"].includes(params.get("tab")??"")){wanted=params.get("tab")!;history.replaceState(null,"",`#/${wanted}`);}
  if(wanted==="users"&&params.get("tab")==="audit"){wanted="audit";history.replaceState(null,"","#/audit");}
  if (wanted === "numbering" && params.get("tab") === "ranges") {
    window.history.replaceState(null, "", `#/extensions?${params}`);
    wanted = "extensions";
  }
  if(wanted === "extensions" && params.get("tab") === "forwarding") {
    params.delete("tab"); wanted = "forwarding";
    history.replaceState(null,"",`#/forwarding${params.size ? "?"+params : ""}`);
  }
  routeKey.value = location.hash;
  if (wanted === "lists") wanted = "antifraud"; // списки теперь вкладка антифрода
  page.value = wanted || (can("extensions.edit") ? "extensions"
    : can("conferences.operate") ? "confop" : can("reports.view") ? "calls"
    : can("dispatcher.use") ? "dispatch" : can("settings.edit") ? "settings"
    : can("users.manage") ? "users" : can("audit.view") ? "audit"
    : can("nodes.manage") ? "nodes" : can("forwarding.edit") ? "forwarding" : "users");
}
const openEvents = ref(0);
let timer: number | undefined;
async function pollEvents() {
  if (!can("audit.view")) return;
  refreshOverview();
  try { openEvents.value = (await api<EventSummary>("GET", "/api/events/summary")).open; } catch { /* не мешаем работе */ }
}
onMounted(() => {
  readHash(); window.addEventListener("hashchange", readHash);
  pollEvents(); timer = window.setInterval(pollEvents, 30000);
});
onUnmounted(() => { window.removeEventListener("hashchange", readHash); window.clearInterval(timer); });
</script>

<style scoped>
.layout { display: flex; flex-wrap: wrap; min-height: 100vh; }
.side { flex: 0 0 248px; background: var(--surface); border-right: 1px solid var(--border);
  padding: 20px 16px; display: flex; flex-direction: column; gap: 24px; }
.brand :deep(.name) { font-size: 20px; }
.who { font-weight: 600; }
.role { font-size: 13px; }
.main { flex: 999 1 560px; min-width: 0; padding: 24px 32px; display: flex; flex-direction: column; gap: 20px; }
.top { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.burger { display: none; }
@media (max-width: 720px) {
  .side { flex-basis: 100%; border-right: 0; border-bottom: 1px solid var(--border); padding: 10px 16px;
    gap: 12px; position: sticky; top: 0; z-index: 5; max-height: 100vh; overflow-y: auto; }
  .burger { display: inline-flex; align-items: center; min-width: 44px; }
  .side nav, .side .me { display: none; }
  .side.open nav, .side.open .me { display: flex; }
  nav a { min-height: 44px; }
  .main { padding: 16px; }
}
</style>
