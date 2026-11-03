<template>
  <section v-if="info" class="card pad" aria-label="Управление парой узлов">
    <h2>Управление парой узлов</h2>
    <div v-if="!info.helper" role="note" class="alert">Служба применения не установлена: обновите станцию установщиком (update.sh) один раз, дальше всё делается из портала.</div>
    <div v-if="offline" role="status" class="alert">Портал перезапускается, подождите…</div>
    <div v-if="job.state === 'running' && isHa" role="status" class="alert"><b>{{ ACTION_TITLES[job.action ?? ''] }}…</b> Это может занять несколько минут; портал на время перезапустится.</div>
    <div v-else-if="job.state === 'ok' && isHa" role="status" class="note"><b>{{ ACTION_TITLES[job.action ?? ''] }}: выполнено.</b> {{ job.message }}</div>
    <div v-else-if="job.state === 'failed' && isHa" role="alert" class="alert"><b>{{ ACTION_TITLES[job.action ?? ''] }}: не удалось.</b> {{ job.message }}</div>
    <div v-if="info.services_down?.length" role="alert" class="alert" title="Узел главный, но службы станции не запущены">Этот узел главный, но не работают службы: {{ info.services_down.join(", ") }}. Станция не принимает звонки; посмотрите журналы в «Обслуживании».</div>
    <div v-if="info.sip_bind_warning" role="alert" class="alert">{{ info.sip_bind_warning }}</div>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="notice" role="status" class="note">{{ notice }}</div>

    <template v-if="!info.configured || redo">
      <div v-if="info.configured" class="row"><button title="Вернуться к управлению парой, ничего не меняя" @click="redo = false">Отмена</button></div>
      <h3>Этот узел — главный: создать пару</h3>
      <p class="muted">Укажите адреса. После настройки скачайте пакет подключения и загрузите его в портале второго сервера (установленного обычным install.sh).</p>
      <div class="grid">
        <label>Имя этого узла
          <input title="Имя узла латиницей, например pbx1" v-model="c.node_name" /></label>
        <label>Адрес этого узла
          <input title="Постоянный адрес этого сервера в сети" v-model="c.self_address" /></label>
        <label>Адрес второго узла
          <input title="Постоянный адрес второго сервера" v-model="c.peer_address" /></label>
        <label>Общий адрес (VIP)
          <input title="Свободный адрес в той же сети: на него ходят телефоны; его держит главный узел" v-model="c.vip" /></label>
        <label>Сетевой интерфейс
          <select title="Интерфейс этого сервера, на котором будет общий адрес" v-model="c.interface">
            <option v-for="i in info.interfaces" :key="i.name + i.address" :value="i.name">{{ i.name }} — {{ i.address }}</option>
          </select></label>
        <label>Маска (число бит)
          <input title="Длина маски сети общего адреса, обычно 24" v-model.number="c.vip_prefix" type="number" min="1" max="32" /></label>
        <label>Контрольные адреса
          <input title="Шлюз и NAS через запятую: узел проверяет их ping-ом и только предупреждает, на роли они не влияют" v-model="c.watch" placeholder="10.0.0.254,10.0.0.50" /></label>
      </div>
      <button title="Настроить репликацию базы и общий адрес на этом узле; PostgreSQL будет перезапущен" class="primary" :disabled="busy || !canRun" @click="create">Настроить пару</button>

      <details class="second" :open="!!pkgName">
      <summary><h3>Этот узел — второй: подключить как резервный</h3></summary>
      <p class="alert">База этого узла будет <b>стёрта</b> и заменена копией с главного. Узел должен быть свежеустановленным.</p>
      <div class="grid">
        <label title="Файл nodus-join.pkg, скачанный в портале главного узла">Пакет подключения
          <input title="Выбрать файл пакета подключения на компьютере" type="file" accept=".pkg" @change="onPackage" /></label>
        <label>Фраза пакета
          <input title="Фраза, которую вы задали при скачивании пакета" v-model="j.passphrase" type="password" autocomplete="off" /></label>
        <label>Имя этого узла
          <input title="Имя второго узла латиницей, например pbx2; не должно совпадать с именем главного" v-model="j.node_name" /></label>
        <label>Адрес этого узла
          <input title="Постоянный адрес этого сервера в сети" v-model="j.self_address" /></label>
        <label>Сетевой интерфейс
          <select title="Интерфейс этого сервера, в сети которого находится общий адрес" v-model="j.interface">
            <option v-for="i in info.interfaces" :key="i.name + i.address" :value="i.name">{{ i.name }} — {{ i.address }}</option>
          </select></label>
      </div>
      <p v-if="pkgName" class="muted">Загружен пакет: {{ pkgName }}</p>
      <button title="Стереть базу этого узла, получить копию с главного и включить резервирование" class="primary danger" :disabled="busy || !canRun || !pkgName || !j.passphrase" @click="join">Подключить как резервный</button>
      </details>
    </template>

    <template v-else>
      <p>Пара настроена: узел <b>{{ info.conf?.node_name }}</b> ({{ info.conf?.self_address }}), сосед {{ info.conf?.peer_address }},
        общий адрес {{ info.conf?.vip }}/{{ info.conf?.vip_prefix }} на {{ info.conf?.interface }}.</p>
      <div class="row">
        <button title="Включить keepalived: этот узел начнёт держать или принимать общий адрес" :disabled="busy || !canRun" @click="run('start', startQuestion)">Включить общий адрес</button>
        <button title="Главный узел передаёт работу резервному без потери данных; службы на минуту остановятся" :disabled="busy || !canRun || !canSwitch" @click="run('switchover', 'Передать работу резервному узлу? Звонки на минуту прервутся.')">Плановое переключение</button>
        <button title="После переключения: этот бывший главный начинает получать базу от нового главного" :disabled="busy || !canRun || !canFollow" @click="run('follow', 'Перевести этот узел в резерв за новым главным?')">Следовать за новым главным</button>
        <button title="После аварии: стереть базу этого узла и взять свежую копию с главного" class="danger" :disabled="busy || !canRun || !canFollow" @click="rejoin">Вернуть в резерв (стереть базу)</button>
      </div>
      <div v-if="canFollowPeer" class="row">
        <button title="Сосед остановлен после переключения: попросить его по защищённому каналу пары стать резервным за этим узлом (его база проверяется, лишнего не стирается)" :disabled="busy || !canRun" @click="run('follow-peer', 'Попросить соседний узел стать резервным за этим? Если его база разошлась с этой, он откажется.')">Вернуть соседа в резерв</button>
        <span class="muted">Сосед остановлен; канал управления соседом должен быть включён (Обслуживание → Asterisk).</span>
      </div>
      <div v-if="info.peer !== 'standby' && info.peer !== 'primary'" class="row">
        <button title="Если настройка пары не завершилась или адреса указаны неверно: ввести параметры пары заново (пока второй узел не подключён)" :disabled="busy || !canRun" @click="redo = true">Настроить пару заново</button>
      </div>
      <p v-if="!canSwitch" class="muted">Переключение доступно на главном узле, когда резервный подключён и реплицируется.</p>

      <h3>Пакет подключения второго узла</h3>
      <p class="muted">Содержит ключи шифрования и пароли этого узла, зашифрован фразой (не короче {{ info.package_min_phrase }} символов). Фразу передайте отдельно от файла.</p>
      <div class="row">
        <input title="Придумайте фразу для шифрования пакета; она понадобится на втором узле" v-model="phrase" type="password" autocomplete="off" placeholder="Фраза пакета" />
        <button title="Скачать зашифрованный файл nodus-join.pkg для второго узла" :disabled="busy || phrase.length < info.package_min_phrase" @click="download">Скачать пакет</button>
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from "vue";
import { api, upload } from "../api";
import { ACTION_TITLES, type Job } from "../system";

interface Setup {
  helper: boolean; job: Job; configured: boolean; local: string | null; peer: string | null; services_down?: string[]; sip_bind_warning?: string | null;
  conf: { node_name: string; self_address: string; peer_address: string; vip: string; interface: string; vip_prefix: number } | null;
  interfaces: { name: string; address: string }[];
  suggest: { node_name: string; interface: string; self_address: string };
  package_min_phrase: number;
}
const info = ref<Setup | null>(null);
const offline = ref(false);
const error = ref("");
const notice = ref("");
const busy = ref(false);
const redo = ref(false);
const phrase = ref("");
const pkgName = ref("");
const c = reactive({ node_name: "", self_address: "", peer_address: "", vip: "", interface: "", vip_prefix: 24, watch: "" });
const j = reactive({ passphrase: "", node_name: "", self_address: "", interface: "" });
let timer: number | undefined;
let alive = true;
let seeded = false;

const job = computed<Job>(() => info.value?.job ?? { state: "none", action: null, at: null, message: null });
const isHa = computed(() => (job.value.action ?? "").startsWith("ha-"));
const canRun = computed(() => !!info.value?.helper && job.value.state !== "running");
const startQuestion = computed(() =>
  info.value?.services_down?.length
    ? `Не работают службы: ${info.value.services_down.join(", ")}. Общий адрес перейдёт к узлу, который не принимает звонки. Включить всё равно?`
    : "Включить общий адрес на этом узле?");
const canSwitch = computed(() => info.value?.local === "primary" && info.value.peer === "standby");
const canFollowPeer = computed(() => info.value?.local === "primary" && info.value.peer !== "standby" && info.value.peer !== "primary");
const canFollow = computed(() => info.value?.peer === "primary" && info.value.local !== "primary");

async function load() {
  window.clearTimeout(timer);
  try {
    info.value = await api<Setup>("GET", "/api/nodes/ha/setup");
    offline.value = false;
    if (!seeded) {
      seeded = true;
      for (const o of [c, j]) {
        o.node_name = info.value.suggest.node_name; o.self_address = info.value.suggest.self_address; o.interface = info.value.suggest.interface;
      }
      j.node_name = "";
    }
  } catch (e) {
    const status = (e as { status?: number }).status;
    if (status === undefined || status >= 502) offline.value = true;
    else error.value = (e as Error).message;
  }
  if (alive) timer = window.setTimeout(load, offline.value || job.value.state === "running" ? 3000 : 10000);
}

async function guard(fn: () => Promise<void>) {
  busy.value = true; error.value = ""; notice.value = "";
  try { await fn(); await load(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const create = () => guard(async () => {
  if (!confirm("Настроить пару на этом узле? PostgreSQL будет перезапущен.")) return;
  await api("POST", "/api/nodes/ha/create", { ...c });
  redo.value = false;
});
const onPackage = (ev: Event) => guard(async () => {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  if (!f) return;
  await upload("/api/nodes/ha/package", f);
  pkgName.value = f.name;
  input.value = "";
});
const join = () => guard(async () => {
  if (!confirm("База этого узла будет стёрта и заменена копией с главного. Продолжить?")) return;
  await api("POST", "/api/nodes/ha/join", { ...j });
  redo.value = false;
  j.passphrase = "";
});
const run = (what: string, question: string) => guard(async () => {
  if (!confirm(question)) return;
  await api("POST", `/api/nodes/ha/${what}`);
});
const rejoin = () => guard(async () => {
  if (!confirm("База ЭТОГО узла будет стёрта и заменена копией с главного узла. Продолжить?")) return;
  await api("POST", "/api/nodes/ha/rejoin", { wipe: true });
});
const download = () => guard(async () => {
  const res = await fetch("/api/nodes/ha/package", {
    method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ passphrase: phrase.value }),
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? `Ошибка ${res.status}`);
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url; a.download = "nodus-join.pkg"; a.click();
  URL.revokeObjectURL(url);
  phrase.value = "";
  notice.value = "Пакет скачан. Фразу передайте отдельно от файла.";
});
onMounted(() => { void load(); });
onBeforeUnmount(() => { alive = false; window.clearTimeout(timer); });
</script>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 10px 16px; margin: 10px 0; }
.grid label { display: flex; flex-direction: column; gap: 4px; }
.row { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin: 8px 0; }
h3 { margin: 16px 0 6px; font-size: 1rem; }
.second > summary { cursor: pointer; }
.second > summary h3 { display: inline; }
</style>
