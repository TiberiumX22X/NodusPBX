<template>
  <section class="card pad" aria-label="Сертификат станции">
    <h2>Сертификат станции</h2>
    <p v-if="info?.portal_port" class="muted small">Портал и диспетчер: порт {{ info.portal_port }}. Автонастройка телефонов работает отдельно, только по HTTP на порту {{ info.provisioning_http_port }}.</p>
    <div v-if="info && can('settings.edit')" class="row">
      <label>Порт портала<input title="Порт интерфейса и диспетчера, 1024–65535; после сохранения примените сертификат для перезапуска" v-model.number="portalPort" type="number" min="1024" max="65535" /></label>
      <button title="Сохранить порт; затем примените сертификат, чтобы перезапустить портал" :disabled="busy || running" @click="savePort">Сохранить порт</button>
    </div>
    <p class="muted small">Один сертификат служит порталу (HTTPS) и SIP по TLS. Хранится в базе зашифрованным и есть на обоих узлах.</p>
    <div v-if="info && !info.helper" role="note" class="alert">Служба применения не установлена: обновите станцию (update.sh) один раз, дальше всё делается здесь.</div>
    <div v-if="reconnect" role="status" class="alert">
      Портал перезапускается. После перезапуска страница перейдёт на нужный адрес.
      <a :href="reconnect.url" title="Открыть портал по новому протоколу вручную">Открыть портал</a>.
      <span v-if="reconnect.enable">Для самоподписанного сертификата браузер может запросить подтверждение доверия.</span>
    </div>
    <div v-else-if="offline" role="status" class="alert">Портал временно недоступен, повторяем подключение…</div>
    <div v-if="running" role="status" class="alert"><b>{{ ACTION_TITLES['tls-apply'] }}…</b> Портал на несколько секунд перезапустится; при ошибке прежнее состояние вернётся само.</div>
    <div v-else-if="tlsJob && info!.job.state === 'ok'" role="status" class="note">
      <b>{{ info!.job.message }}.</b>
      <template v-if="info!.https_enabled"> Теперь портал открывается по адресу <a :href="httpsUrl" title="Открыть портал по HTTPS">{{ httpsUrl }}</a>
        (браузер предупредит о самоподписанном сертификате — это ожидаемо).</template>
    </div>
    <div v-else-if="tlsJob && info!.job.state === 'failed'" role="alert" class="alert"><b>Не удалось.</b> {{ info!.job.message }}</div>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="notice" role="status" class="note">{{ notice }}</div>

    <template v-if="info?.has_cert">
      <ul class="plain">
        <li>Владелец: <b class="mono">{{ info.subject }}</b></li>
        <li>Выдан: <span class="mono">{{ info.issuer }}</span> <span v-if="info.self_signed" class="muted">(самоподписанный)</span></li>
        <li>Имена и адреса: <span class="mono">{{ info.sans.join(", ") || "—" }}</span></li>
        <li>Действует до: <b :class="info.days_left! < 30 ? 'err' : ''">{{ new Date(info.not_after!).toLocaleDateString("ru-RU") }}</b>
          ({{ info.expired ? "истёк" : `осталось ${info.days_left} дн.` }})</li>
        <li>Отпечаток SHA-256: <span class="mono small">{{ info.fingerprint }}</span></li>
        <li>HTTPS портала: <b>{{ info.https_enabled ? "включён" : "выключен" }}</b></li>
      </ul>
      <div class="row">
        <button v-if="!info.https_enabled" title="Перезапустить портал с HTTPS; если он не поднимется, прежнее состояние вернётся само" class="primary" :disabled="!can2 || info.expired" @click="apply('enable', 'Включить HTTPS? Портал перезапустится и станет доступен по https.')">Включить HTTPS</button>
        <button v-else title="Перезапустить портал, чтобы он начал использовать заменённый сертификат" :disabled="!can2 || info.expired" @click="apply('enable', 'Перезапустить портал с текущим сертификатом?')">Применить сертификат (перезапуск)</button>
        <button v-if="info.https_enabled" title="Вернуть портал на обычный http; cookie «только по HTTPS» выключится" :disabled="!can2" @click="apply('disable', 'Выключить HTTPS? Портал откроется по http.')">Выключить HTTPS</button>
        <button v-if="info.https_enabled && !info.cookie_secure" title="Куки входа будут отправляться только по HTTPS: безопаснее для рабочей станции" class="mini" :disabled="busy" @click="secureCookie">Cookie только по HTTPS</button>
        <button v-if="!info.https_enabled" title="Удалить сертификат и ключ из базы" class="mini danger" :disabled="busy" @click="remove">Удалить сертификат</button>
      </div>
      <p class="muted small">SIP по TLS использует этот сертификат после «Применить сейчас» (Настройки → Сеть) и на втором узле после его запуска.</p>
    </template>
    <p v-else class="muted">Сертификата пока нет. Создайте самоподписанный (быстро, для закрытого сегмента) или получите настоящий в удостоверяющем центре.</p>
  </section>

  <section class="card pad" aria-label="Самоподписанный сертификат">
    <h2>Создать самоподписанный</h2>
    <p class="muted small">Подойдёт для закрытой сети: браузеры один раз предупредят. Чтобы предупреждений не было, добавьте сертификат в доверенные на рабочих местах или используйте сертификат УЦ.</p>
    <div class="grid">
      <label>Имя станции (CN)
        <input title="Имя, по которому открывают портал, например pbx.local" v-model="ss.cn" /></label>
      <label>Ещё имена и адреса
        <input title="Адреса и имена через запятую: IP узлов, общий адрес VIP, короткое имя" v-model="ss.sans" /></label>
      <label>Срок, суток
        <input title="Сколько суток сертификат действует; до 3650" v-model.number="ss.days" type="number" min="1" max="3650" /></label>
    </div>
    <button title="Создать ключ и самоподписанный сертификат; уже имеющийся будет заменён" class="primary" :disabled="busy || !ss.cn" @click="makeSelf">Создать сертификат</button>
  </section>

  <section class="card pad" aria-label="Запрос в удостоверяющий центр">
    <h2>Получить в удостоверяющем центре</h2>
    <p class="muted small">1) создайте запрос и передайте его в УЦ; 2) загрузите полученный сертификат. Закрытый ключ не покидает станцию.</p>
    <div class="grid">
      <label>Имя станции (CN)
        <input title="Имя, которое будет в сертификате" v-model="rq.cn" /></label>
      <label>Ещё имена и адреса
        <input title="Адреса и имена через запятую: IP узлов, общий адрес VIP" v-model="rq.sans" /></label>
      <label>Организация
        <input title="Название организации для сертификата (по желанию)" v-model="rq.org" /></label>
    </div>
    <button title="Создать ключ и запрос на подпись (CSR)" :disabled="busy || !rq.cn" @click="makeCsr">Создать запрос</button>
    <template v-if="csrText">
      <textarea title="Запрос на сертификат (CSR): передайте его в удостоверяющий центр" class="mono pem" readonly :value="csrText" aria-label="Запрос CSR"></textarea>
      <button title="Сохранить запрос в файл nodus.csr" class="mini" @click="saveCsr">Скачать запрос</button>
    </template>
    <template v-if="info?.pending_csr">
      <h3>Загрузить подписанный сертификат</h3>
      <label class="btn upl" title="Файл сертификата (.crt, .pem), полученный из УЦ">Файл сертификата
        <input title="Выбрать файл сертификата" type="file" accept=".crt,.pem,.cer" @change="e => readInto(e, signed, 'cert')" /></label>
      <textarea title="Или вставьте сертификат в формате PEM" class="mono pem" v-model="signed.cert" placeholder="-----BEGIN CERTIFICATE-----" aria-label="Подписанный сертификат"></textarea>
      <textarea title="Цепочка промежуточных сертификатов УЦ, если она отдельно (по желанию)" class="mono pem short" v-model="signed.chain" placeholder="Цепочка УЦ (по желанию)" aria-label="Цепочка"></textarea>
      <button title="Проверить, что сертификат подходит к запросу, и установить" class="primary" :disabled="busy || !signed.cert" @click="installSigned">Установить сертификат</button>
    </template>
  </section>

  <section class="card pad" aria-label="Свой сертификат и ключ">
    <h2>Загрузить свой сертификат и ключ</h2>
    <p class="muted small">PEM-файлы: сертификат (можно с цепочкой) и закрытый ключ без пароля.</p>
    <label class="btn upl" title="Файл сертификата в формате PEM">Сертификат
      <input title="Выбрать файл сертификата" type="file" accept=".crt,.pem,.cer" @change="e => readInto(e, own, 'cert')" /></label>
    <label class="btn upl" title="Файл закрытого ключа в формате PEM, без пароля">Закрытый ключ
      <input title="Выбрать файл закрытого ключа" type="file" accept=".key,.pem" @change="e => readInto(e, own, 'key')" /></label>
    <textarea title="Сертификат в формате PEM" class="mono pem short" v-model="own.cert" placeholder="-----BEGIN CERTIFICATE-----" aria-label="Сертификат PEM"></textarea>
    <textarea title="Закрытый ключ в формате PEM (после установки в портале не показывается)" class="mono pem short" v-model="own.key" placeholder="-----BEGIN PRIVATE KEY-----" aria-label="Ключ PEM"></textarea>
    <button title="Проверить, что ключ подходит к сертификату и срок не истёк, затем установить" class="primary" :disabled="busy || !own.cert || !own.key" @click="upload">Установить</button>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { api } from "../api";
import { can } from "../session";
import { ACTION_TITLES, type Job } from "../system";
import { portalNavigation, portalUrl } from "../portalNavigation";

interface Info {
  has_cert: boolean; subject: string | null; issuer: string | null; sans: string[]; not_after: string | null;
  days_left: number | null; fingerprint: string | null; source: string | null; https_enabled: boolean;
  pending_csr: boolean; self_signed: boolean; expired: boolean; helper: boolean; job: Job;
  suggest: { cn: string; sans: string[] }; cookie_secure: boolean;
  portal_port?: number; provisioning_http_port?: number;
}
const info = ref<Info | null>(null);
const offline = ref(false);
const error = ref(""); const notice = ref(""); const busy = ref(false);
const csrText = ref("");
const portalPort = ref(0);
const ss = reactive({ cn: "", sans: "", days: 825 });
const rq = reactive({ cn: "", sans: "", org: "" });
const signed = reactive({ cert: "", chain: "" });
const own = reactive({ cert: "", key: "" });
let timer: number | undefined; let alive = true; let seeded = false;
const reconnect = ref<{ url: string; enable: boolean; previousAt: string | null; started: number } | null>(null);
let redirectTimer: number | undefined;
let navigating = false;
const RECONNECT_DELAY = 10000;
function stopReconnect() {
  reconnect.value = null;
  window.clearTimeout(redirectTimer);
}
function navigateAfterRestart() {
  if (!alive || navigating || !reconnect.value || !offline.value) return;
  if (Date.now() - reconnect.value.started < RECONNECT_DELAY) return;
  navigating = true;
  portalNavigation.open(reconnect.value.url);
}

const tlsJob = computed(() => info.value?.job.action === "tls-apply");
const running = computed(() => !!reconnect.value || (info.value?.job.state === "running" && tlsJob.value));
const can2 = computed(() => can("nodes.manage") && !!info.value?.helper && !running.value && !busy.value);
const httpsUrl = computed(() => portalUrl(true, window.location.href, info.value?.portal_port));
const list = (s: string) => s.split(/[,\s]+/).map((x) => x.trim()).filter(Boolean);

async function load() {
  window.clearTimeout(timer);
  try {
    info.value = await api<Info>("GET", "/api/tls");
    offline.value = false;
    error.value = "";
    const pending = reconnect.value;
    if (pending && tlsJob.value && info.value.job.at !== pending.previousAt) {
      if (info.value.job.state === "failed") stopReconnect();
      else if (info.value.job.state === "ok" && info.value.https_enabled === pending.enable) {
        if (new URL(pending.url).origin !== window.location.origin) {
          navigating = true;
          portalNavigation.open(pending.url);
        }
        stopReconnect();
      }
    }
    if (!seeded) { seeded = true; portalPort.value = info.value.portal_port ?? Number(window.location.port); ss.cn = rq.cn = info.value.suggest.cn; ss.sans = rq.sans = info.value.suggest.sans.join(", "); }
  } catch (e) {
    const st = (e as { status?: number }).status;
    if (st === undefined || st >= 502) offline.value = true; else error.value = (e as Error).message;
    navigateAfterRestart();
  }
  if (alive && !navigating && (offline.value || running.value)) timer = window.setTimeout(load, 3000);
}
async function guard(fn: () => Promise<void>) {
  busy.value = true; error.value = ""; notice.value = "";
  try { await fn(); await load(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const makeSelf = () => guard(async () => {
  await api("POST", "/api/tls/selfsigned", { cn: ss.cn, sans: list(ss.sans), days: ss.days });
  notice.value = "Сертификат создан. Чтобы портал начал его использовать, включите HTTPS (или примените сертификат).";
});
const makeCsr = () => guard(async () => {
  const r = await api<{ csr: string }>("POST", "/api/tls/csr", { cn: rq.cn, sans: list(rq.sans), org: rq.org });
  csrText.value = r.csr;
});
const saveCsr = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csrText.value], { type: "text/plain" }));
  a.download = "nodus.csr"; a.click(); URL.revokeObjectURL(a.href);
};
const installSigned = () => guard(async () => {
  await api("POST", "/api/tls/signed", { cert_pem: signed.cert, chain_pem: signed.chain });
  signed.cert = signed.chain = ""; csrText.value = ""; notice.value = "Сертификат установлен.";
});
const upload = () => guard(async () => {
  await api("POST", "/api/tls/upload", { cert_pem: own.cert, key_pem: own.key });
  own.cert = own.key = ""; notice.value = "Сертификат и ключ установлены.";
});
const remove = () => guard(async () => {
  if (!confirm("Удалить сертификат и ключ из базы?")) return;
  await api("DELETE", "/api/tls");
});
const apply = (what: "enable" | "disable", q: string) => guard(async () => {
  if (!confirm(q)) return;
  await api("POST", `/api/tls/${what}`);
  const enable = what === "enable";
  reconnect.value = { url: portalUrl(enable, window.location.href, info.value?.portal_port), enable, previousAt: info.value?.job.at ?? null, started: Date.now() };
  navigating = false;
  redirectTimer = window.setTimeout(navigateAfterRestart, RECONNECT_DELAY);
});
const secureCookie = () => guard(async () => {
  await api("PUT", "/api/settings", { values: { "auth.cookie_secure": true } });
  notice.value = "Теперь куки входа отправляются только по HTTPS.";
});
const savePort = () => guard(async () => {
  await api("PUT", "/api/settings", { values: { "portal.port": portalPort.value } });
  notice.value = "Порт сохранён. Примените сертификат (перезапуск портала).";
});
async function readInto(ev: Event, target: Record<string, string>, field: string) {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  if (!f) return;
  target[field] = await f.text();
  input.value = "";
}
onMounted(() => { void load(); });
onBeforeUnmount(() => { alive = false; window.clearTimeout(timer); window.clearTimeout(redirectTimer); });
</script>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px 16px; margin: 10px 0; }
.grid label { display: flex; flex-direction: column; gap: 4px; }
.row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 8px 0; }
.pem { width: 100%; min-height: 8rem; margin: 8px 0; }
.pem.short { min-height: 4.5rem; }
.small { font-size: 0.85rem; }
h3 { margin: 14px 0 6px; font-size: 1rem; }
.err { color: #a01818; }
</style>
