<template>
  <section v-if="data?.configured" class="card pad" aria-label="Пара узлов: версия Asterisk">
    <h2>Пара узлов: версия Asterisk</h2>
    <p class="muted small">Порядок для пары: собрать новую версию на резервном узле → подготовить её там (без перезапуска) → выполнить плановое переключение узлов (раздел «Узлы») → на новом главном проверить звонки и подтвердить → собрать и подготовить версию на бывшем главном. Резервным узлом управляют отсюда по защищённому каналу: только из закрытого списка действий, отдельным ключом.</p>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="note" role="status" class="ok-note">{{ note }}</div>

    <div class="bar">
      <span>Этот узел: <b>{{ roleName(data.role) }}</b></span>
      <span>Канал управления соседом: <b>{{ data.enabled ? "включён" : "выключен" }}</b></span>
      <button v-if="!data.enabled" class="mini primary" title="Создать ключ пары и разрешить главному узлу управлять сборкой версий Asterisk на соседнем; включается на главном узле" :disabled="busy || data.role !== 'primary'" @click="channel(true)">Включить канал</button>
      <button v-else class="mini" title="Удалить ключ пары: сосед перестанет принимать команды отсюда" :disabled="busy" @click="channel(false)">Выключить канал</button>
    </div>
    <p v-if="!data.enabled && data.role !== 'primary'" class="muted small">Канал включается на главном узле.</p>
    <p v-if="data.enabled" class="muted small">Канал заработает в течение минуты после включения. Если сосед не отвечает, обновите его станцию (update.sh) один раз — в нём должен быть код канала.</p>

    <div v-if="data.enabled" class="scroll">
      <table aria-label="Состояние двух узлов">
        <thead><tr><th>Узел</th><th>Работает</th><th>Собранные версии</th><th>Переключение</th><th>Сборка</th></tr></thead>
        <tbody>
          <tr>
            <td>Этот ({{ roleName(data.role) }})</td>
            <td class="mono">{{ local.running ?? "—" }}</td>
            <td class="mono">{{ versions(local.installed) }}</td>
            <td>{{ swText(data.switch) }}</td>
            <td>{{ jobText(local.build) }}</td>
          </tr>
          <tr>
            <td>Сосед</td>
            <template v-if="peerOk">
              <td class="mono">{{ peer!.running ?? "—" }}</td>
              <td class="mono">{{ versions(peer!.installed) }}</td>
              <td>{{ swText(peer!.switch) }}</td>
              <td>{{ jobText(peer!.build) }}</td>
            </template>
            <td v-else colspan="4" class="muted" role="status">Не отвечает{{ data.peer?.error ? `: ${data.peer.error}` : "" }}</td>
          </tr>
        </tbody>
      </table>
    </div>

    <template v-if="peerOk">
      <h3>Сосед</h3>
      <div class="row">
        <label>Версия
          <input title="Номер версии ветки 22, например 22.10.1" v-model="ver" placeholder="22.10.1" maxlength="20" /></label>
        <button class="primary" title="Скачать архив версии на соседнем узле, проверить сумму sha256 и собрать рядом с работающей; телефонию не затрагивает" :disabled="busy || !validVer || peerBusy" @click="send('build')">Собрать на соседнем</button>
        <button title="Записать выбранную собранную версию на соседнем узле без перезапуска Asterisk; вступит в силу при переключении узлов" :disabled="busy || !validVer || peerBusy || !peerHas" @click="send('prepare')">Подготовить на соседнем</button>
        <button title="Удалить собранную версию с диска соседнего узла" :disabled="busy || !validVer || peerBusy || !peerHas" @click="send('drop')">Удалить на соседнем</button>
      </div>
      <p v-if="peerBusy" class="muted small" role="status">Сосед занят: идёт сборка или предыдущая команда.</p>
    </template>

    <div v-if="data.switch?.state === 'prepared'" class="pending" role="group" aria-label="Подготовленная версия">
      <template v-if="data.role === 'standby'">
        <b>Версия {{ data.switch.active }} подготовлена на этом узле.</b> Выполните плановое переключение узлов (раздел «Узлы»): после него этот узел станет главным и здесь можно будет проверить и подтвердить версию.
        <div class="row"><button title="Вернуть прежнюю версию на этом узле без перезапуска" :disabled="busy" @click="decide('revert')">Отменить подготовку</button></div>
      </template>
      <template v-else>
        <b>Версия {{ data.switch.active }} подготовлена; Asterisk на этом узле {{ running === data.switch.active ? "работает на ней" : "работает на версии " + (running ?? "?") }}.</b> Сделайте пробные звонки: между телефонами и во внешнюю линию, затем подтвердите.
        <div class="row">
          <button class="primary" title="Проверить версию (ответ Asterisk, модули, база) и закрепить её на этом узле" :disabled="busy" @click="decide('confirm')">Проверить и подтвердить</button>
          <button title="Вернуть прежнюю версию на этом узле; Asterisk перезапустится" :disabled="busy" @click="decide('revert')">Откатить</button>
        </div>
      </template>
    </div>
    <p v-if="data.switch?.state === 'prepared'" class="muted small">Подтверждение или откат подготовленной версии на соседнем узле выполняйте на нём самом после переключения.</p>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "../api";
import { ROLE_NAMES, pairJobText, pairSwitchText, pairVersions } from "../pairAsterisk";
import type { PairStatus } from "../pairAsterisk";

interface Data {
  configured: boolean; role: string | null; peer_address: string | null; enabled: boolean;
  peer: { ok?: boolean; error?: string; age_seconds?: number; data?: PairStatus } | null;
  switch: { state?: string; active?: string; previous?: string; message?: string } | null;
}
const data = ref<Data | null>(null);
const local = ref<PairStatus>({});
const running = ref<string | null>(null);
const error = ref(""); const note = ref(""); const busy = ref(false);
const ver = ref("");
let timer: number | undefined; let alive = true;

const peer = computed(() => data.value?.peer?.data);
const peerOk = computed(() => !!data.value?.peer?.ok && (data.value.peer.age_seconds ?? 999) <= 60 && !!peer.value);
const validVer = computed(() => /^22\.\d{1,3}\.\d{1,3}$/.test(ver.value.trim()));
const peerHas = computed(() => (peer.value?.installed ?? []).some((i) => i.version === ver.value.trim()));
const peerBusy = computed(() => peer.value?.build?.state === "running" || peer.value?.job?.state === "running");
const roleName = (r: string | null) => ROLE_NAMES[r ?? ""] ?? "не определён";
const versions = pairVersions; const swText = pairSwitchText; const jobText = pairJobText;

async function load() {
  window.clearTimeout(timer);
  try {
    data.value = await api<Data>("GET", "/api/maintenance/asterisk/pair");
    const v = await api<{ running: string | null; installed: PairStatus["installed"]; job: PairStatus["build"] }>("GET", "/api/maintenance/asterisk/versions");
    running.value = v.running;
    local.value = { running: v.running, installed: v.installed, build: v.job };
  } catch (e) { error.value = (e as Error).message; }
  if (alive) timer = window.setTimeout(load, 5000);
}
async function guard(fn: () => Promise<unknown>, done = "") {
  busy.value = true; error.value = ""; note.value = "";
  try { await fn(); note.value = done; await load(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const channel = (enabled: boolean) => guard(async () => { data.value = await api<Data>("POST", "/api/maintenance/asterisk/pair/channel", { enabled }); });
const send = (command: string) => guard(() => api("POST", "/api/maintenance/asterisk/pair/peer", { command, version: ver.value.trim() }), "Команда отправлена соседу, состояние обновится через несколько секунд.");
const decide = (what: "confirm" | "revert") => guard(() => api("POST", `/api/maintenance/asterisk/versions/${what}`));
onMounted(() => { void load(); });
onBeforeUnmount(() => { alive = false; window.clearTimeout(timer); });
</script>

<style scoped>
.small { font-size: 0.85rem; }
.bar { margin: 8px 0; display: flex; gap: 16px; flex-wrap: wrap; align-items: baseline; }
.row { display: flex; gap: 10px; flex-wrap: wrap; align-items: flex-end; margin: 8px 0; }
.row label { display: flex; flex-direction: column; gap: 4px; }
.pending { margin: 12px 0; padding: 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--soft); }
h3 { margin: 18px 0 4px; font-size: 1rem; }
</style>
