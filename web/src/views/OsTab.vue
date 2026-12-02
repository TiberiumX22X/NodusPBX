<template>
  <section class="card pad" aria-label="Сеть узла">
    <h2>Сеть этого узла</h2>
    <p class="muted small">Адрес, шлюз и DNS меняются отсюда. Новая сеть включается с таймером: после применения откройте портал по новому адресу и нажмите «Всё работает». Не подтвердили за {{ data?.rollback_seconds ?? 120 }} с (или сервер перезагрузили) — прежние настройки вернутся сами.</p>
    <div v-if="data && !data.helper" role="note" class="alert">Служба применения не установлена: обновите станцию (update.sh) один раз, дальше всё делается здесь.</div>
    <div v-if="offline" role="status" class="alert">Портал недоступен: возможно, сеть переключается. Если адрес изменился, откройте портал по новому адресу и подтвердите.</div>
    <div v-if="running" role="status" class="alert"><b>{{ ACTION_TITLES[data!.job.action ?? ""] }}…</b></div>
    <div v-else-if="osJob && data!.job.state === 'ok'" role="status" class="note">{{ data!.job.message }}</div>
    <div v-else-if="osJob && data!.job.state === 'failed'" role="alert" class="alert"><b>Не удалось.</b> {{ data!.job.message }}</div>
    <div v-if="data?.change && data.change.state === 'rolled_back'" role="status" class="note">Прошлое изменение сети не подтверждено, настройки возвращены.</div>
    <div v-if="data?.ha" role="note" class="alert">Станция работает в паре: адрес узла записан в настройках пары, поэтому смена IP здесь отключена. Имя хоста, пояс и время менять можно.</div>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>

    <template v-if="data">
      <ul class="plain">
        <li v-for="i in data.interfaces" :key="i.name">Интерфейс <b class="mono">{{ i.name }}</b> ({{ i.state }}):
          <span class="mono">{{ i.addresses.map((a) => `${a.address}/${a.prefix}`).join(", ") || "без адреса" }}</span></li>
        <li>Шлюз: <b class="mono">{{ data.gateway?.address ?? "—" }}</b></li>
        <li>DNS: <span class="mono">{{ data.dns.join(", ") || "—" }}</span></li>
      </ul>
      <div v-if="data.sip_bind" class="muted small">Адрес SIP в настройках: <span class="mono">{{ data.sip_bind }}</span>. Если он совпадает с прежним адресом станции, после подтверждения он заменится на новый (останется нажать «Применить» в настройках сети).</div>
      <form class="grid" @submit.prevent="applyNet">
        <label class="field">Интерфейс
          <select v-model="net.interface" title="Сетевой интерфейс, настройки которого меняются" :disabled="!editable">
            <option v-for="i in data.interfaces" :key="i.name" :value="i.name">{{ i.name }}</option></select></label>
        <label class="field">IP-адрес
          <input v-model="net.address" title="Новый IPv4-адрес станции, например 192.168.1.10" inputmode="decimal" :disabled="!editable" /></label>
        <label class="field">Маска, бит
          <input v-model.number="net.prefix" title="Длина маски: 24 — это 255.255.255.0" type="number" min="8" max="30" :disabled="!editable" /></label>
        <label class="field">Шлюз
          <input v-model="net.gateway" title="Адрес шлюза, он должен быть в той же сети, что и адрес станции" :disabled="!editable" /></label>
        <label class="field">DNS-серверы
          <input v-model="net.dns" title="До трёх адресов через запятую; можно оставить пустым" :disabled="!editable" /></label>
        <div class="row"><button class="primary" type="submit" title="Применить сеть с таймером автоотката" :disabled="busy || !editable">Применить сеть</button></div>
      </form>
    </template>
  </section>

  <SingleVip v-if="data" :state="data.vip" :interfaces="data.interfaces" :ha="data.ha" :sip-bind="data.sip_bind" :disabled="busy || running || !data.helper || data.change?.state === 'pending'" @refresh="load" />

  <section class="card pad" aria-label="Имя, время и часовой пояс">
    <h2>Имя, часовой пояс и время</h2>
    <p v-if="data" class="muted small">Сейчас: имя <b class="mono">{{ data.hostname }}</b>, пояс <b>{{ zoneLabel(data.time.timezone) }}</b>,
      время {{ data.time.synchronized ? "синхронизировано" : "не синхронизировано" }}. Серверы времени: <span class="mono">{{ data.ntp_servers.join(", ") || "по умолчанию" }}</span>.</p>
    <form v-if="data" class="grid" @submit.prevent="applySys">
      <label class="field">Имя хоста
        <input v-model="sys.hostname" title="Сетевое имя станции: строчные латинские буквы, цифры и дефис" /></label>
      <label class="field">Часовой пояс
        <TimezonePicker v-model="sys.timezone" label="Часовой пояс" title="Часовой пояс станции: выберите город; он же становится поясом журналов и расписаний" />
      </label>
      <label class="field">Серверы времени (NTP)
        <input v-model="sys.ntp" title="До четырёх имён или адресов через запятую; пусто — серверы по умолчанию" /></label>
      <div class="row"><button class="primary" type="submit" title="Записать имя, пояс и серверы времени в систему" :disabled="busy || !data.helper">Применить</button></div>
    </form>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { api } from "../api";
import TimezonePicker from "../components/TimezonePicker.vue";
import SingleVip, { type VipState } from "../components/SingleVip.vue";
import { zoneLabel } from "../timezones";
import { ACTION_TITLES, type Job } from "../system";

interface Iface { name: string; state: string; addresses: { address: string; prefix: number }[] }
interface Data {
  hostname: string; interfaces: Iface[]; gateway: { address: string } | null; dns: string[];
  time: { timezone: string; synchronized: boolean }; ntp_servers: string[];
  change: { state: string } | null; helper: boolean; job: Job; ha: boolean; rollback_seconds: number; sip_bind: string;
  vip?: VipState;
}
const data = ref<Data | null>(null);
const offline = ref(false); const error = ref(""); const busy = ref(false);
const net = reactive({ interface: "", address: "", prefix: 24, gateway: "", dns: "" });
const sys = reactive({ hostname: "", timezone: "", ntp: "" });
let timer: number | undefined; let alive = true; let filled = false;
const osJob = computed(() => /^(os|vip)-/.test(data.value?.job.action ?? ""));
const running = computed(() => data.value?.job.state === "running" && osJob.value);
const editable = computed(() => !!data.value && data.value.helper && !data.value.ha && data.value.change?.state !== "pending" && !data.value.vip?.active && data.value.vip?.change?.state !== "pending");

function fill(d: Data) {
  const i = d.interfaces.find((x) => x.addresses.some(a => a.address !== d.vip?.active?.address)) ?? d.interfaces[0];
  if (!i) return;
  const primary = i.addresses.find(a => a.address !== d.vip?.active?.address);
  net.interface = i.name; net.address = primary?.address ?? ""; net.prefix = primary?.prefix ?? 24;
  net.gateway = d.gateway?.address ?? ""; net.dns = d.dns.join(", ");
  sys.hostname = d.hostname; sys.timezone = d.time.timezone; sys.ntp = d.ntp_servers.join(", ");
}
async function load() {
  window.clearTimeout(timer);
  try {
    data.value = await api<Data>("GET", "/api/os"); offline.value = false;
    if (!filled) { fill(data.value); filled = true; }
  } catch (e) {
    const st = (e as { status?: number }).status;
    if (st === undefined || st >= 502) offline.value = true; else error.value = (e as Error).message;
  }
  if (alive) timer = window.setTimeout(load, offline.value || running.value || data.value?.vip?.change?.state === 'pending' ? 2000 : 10000);
}
const list = (s: string) => s.split(/[,\s]+/).filter(Boolean);
async function applyNet() {
  const cur = data.value?.interfaces.find((i) => i.name === net.interface)?.addresses.map((a) => a.address) ?? [];
  const changes = !cur.includes(net.address);
  const ask = changes
    ? `Сменить адрес на ${net.address}? Связь с порталом по старому адресу пропадёт. Откройте портал по новому адресу и нажмите «Всё работает» в течение ${data.value?.rollback_seconds ?? 120} с, иначе настройки вернутся.`
    : "Применить сетевые настройки? Если связь пропадёт, они вернутся сами.";
  if (!confirm(ask)) return;
  busy.value = true; error.value = "";
  try { await api("POST", "/api/os/network", { ...net, dns: list(net.dns), confirm: true }); await load(); }
  catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
async function applySys() {
  busy.value = true; error.value = "";
  try {
    await api("POST", "/api/os/system", { hostname: sys.hostname || null, timezone: sys.timezone || null, ntp_servers: list(sys.ntp) });
    await load();
  } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
onMounted(() => { void load(); });
onBeforeUnmount(() => { alive = false; window.clearTimeout(timer); });
</script>

<style scoped>
.small { font-size: 0.85rem; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; align-items: end; margin-top: 12px; }
.grid .row { grid-column: 1 / -1; }
</style>
