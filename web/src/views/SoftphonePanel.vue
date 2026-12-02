<template>
  <section class="card pad">
    <h2>Телефон в браузере</h2>
    <div v-if="!secure" class="alert" role="alert">Микрофон в браузере работает только по HTTPS. Включите HTTPS портала (Безопасность → Сертификаты HTTPS) и откройте портал по https://.</div>
    <div v-else-if="!options.length" class="muted">Нет номеров для телефона в браузере. Включите «Телефон в браузере» в карточке нужного добавочного (Сотрудники и номера → Добавочные).</div>
    <template v-else>
      <div class="setting-line">
        <label for="sp-ext">Номер</label>
        <select id="sp-ext" class="setting-inp" title="Добавочный, на котором вы будете отвечать в браузере" v-model="ext" :disabled="state !== 'off'">
          <option value="">— выберите —</option>
          <option v-for="o in options" :key="o.number" :value="o.number">{{ o.number }} {{ o.name }}</option>
        </select>
      </div>
      <div class="bar left">
        <button v-if="state === 'off'" title="Подключить телефон в браузере: браузер попросит доступ к микрофону" class="primary" :disabled="!ext || busy" @click="connect">Подключить</button>
        <button v-else title="Отключить телефон в браузере: звонки на этот номер перестанут приходить в портал" :disabled="busy" @click="disconnect">Отключить</button>
        <span class="muted">{{ STATE_TITLES[state] }}</span>
      </div>
      <div v-if="error" role="alert" class="alert">{{ error }}</div>

      <div v-if="incoming" class="confirm">
        Входящий: <b>{{ incomingFrom }}</b>
        <button title="Ответить на входящий звонок" class="primary" @click="answer">Ответить</button>
        <button title="Отклонить входящий звонок" @click="hangup">Отклонить</button>
      </div>

      <div v-if="state === 'call'" class="confirm">
        {{ peer }} · {{ clock(seconds) }}
        <button :title="muted ? 'Включить микрофон' : 'Выключить микрофон, собеседник вас не слышит'" @click="toggleMute">{{ muted ? "Включить микрофон" : "Без звука" }}</button>
        <button title="Завершить разговор" @click="hangup">Завершить</button>
      </div>

      <div v-if="state === 'ready'" class="setting-line">
        <label for="sp-dial">Набрать</label>
        <span class="dial">
          <input id="sp-dial" class="setting-inp" title="Номер для звонка с этого телефона: добавочный или городской" v-model="dial" placeholder="номер" @keyup.enter="call" />
          <button title="Позвонить на введённый номер" class="primary" :disabled="!cleanNumber(dial)" @click="call">Позвонить</button>
        </span>
      </div>
    </template>
    <audio ref="audio" autoplay></audio>
  </section>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from "vue";
import { Inviter, Invitation, Registerer, SessionState, UserAgent, Web, type Session } from "sip.js";
import { api } from "../api";
import { cleanNumber, clock, sipUri, wsUrl } from "../softphone";

type St = "off" | "connecting" | "ready" | "ringing" | "call";
const STATE_TITLES: Record<St, string> = {
  off: "Отключён", connecting: "Подключение…", ready: "Готов к звонкам", ringing: "Звонит", call: "Разговор",
};
const emit = defineEmits<{ (e: "registered", number: string): void; (e: "released"): void }>();
const KEY = "nodus.softphone.ext";
const secure = window.isSecureContext;
const options = ref<{ number: string; name: string }[]>([]);
const ext = ref("");
const state = ref<St>("off");
const error = ref("");
const busy = ref(false);
const dial = ref("");
const peer = ref("");
const incoming = ref(false);
const incomingFrom = ref("");
const muted = ref(false);
const seconds = ref(0);
const audio = ref<HTMLAudioElement | null>(null);

let ua: UserAgent | null = null;
let reg: Registerer | null = null;
let session: Session | null = null;
let tick: number | undefined;
let ring: number | undefined;
let actx: AudioContext | null = null;

function beep() {
  try {
    actx = actx ?? new AudioContext();
    const o = actx.createOscillator();
    const g = actx.createGain();
    o.frequency.value = 425;
    g.gain.value = 0.08;
    o.connect(g).connect(actx.destination);
    o.start();
    o.stop(actx.currentTime + 0.4);
  } catch { /* без звука звонка */ }
}
function startRing() { beep(); ring = window.setInterval(beep, 2000); }
function stopRing() { window.clearInterval(ring); ring = undefined; }

function endCall() {
  stopRing();
  window.clearInterval(tick);
  session = null;
  incoming.value = false;
  muted.value = false;
  seconds.value = 0;
  if (audio.value) audio.value.srcObject = null;
  if (state.value !== "off") state.value = "ready";
}
function attach(s: Session, who: string) {
  session = s;
  peer.value = who;
  s.stateChange.addListener((st) => {
    if (st === SessionState.Established) {
      stopRing();
      incoming.value = false;
      state.value = "call";
      const sdh = s.sessionDescriptionHandler as Web.SessionDescriptionHandler | undefined;
      if (sdh && audio.value) {
        audio.value.srcObject = sdh.remoteMediaStream;
        audio.value.play().catch(() => { /* ждём жеста пользователя */ });
      }
      seconds.value = 0;
      tick = window.setInterval(() => { seconds.value += 1; }, 1000);
    } else if (st === SessionState.Terminated) {
      endCall();
    }
  });
}

async function connect() {
  error.value = "";
  busy.value = true;
  state.value = "connecting";
  try {
    const cfg = await api<{ number: string; name: string; password: string }>("GET", `/api/softphone/config?ext=${encodeURIComponent(ext.value)}`);
    await navigator.mediaDevices.getUserMedia({ audio: true }).then((s) => s.getTracks().forEach((t) => t.stop()));
    const host = location.hostname;
    ua = new UserAgent({
      uri: UserAgent.makeURI(sipUri(cfg.number, host)),
      transportOptions: { server: wsUrl(location), traceSip: false },
      authorizationUsername: cfg.number,
      authorizationPassword: cfg.password,
      displayName: cfg.name,
      sessionDescriptionHandlerFactoryOptions: { peerConnectionConfiguration: { iceServers: [] } },
      delegate: {
        onInvite: (inv: Invitation) => {
          if (session) { inv.reject(); return; }
          incomingFrom.value = inv.remoteIdentity.displayName ? `${inv.remoteIdentity.displayName} (${inv.remoteIdentity.uri.user})` : String(inv.remoteIdentity.uri.user);
          attach(inv, incomingFrom.value);
          incoming.value = true;
          state.value = "ringing";
          startRing();
        },
        onDisconnect: () => {
          if (state.value !== "off") { error.value = "Связь с АТС потеряна"; teardown(); }
        },
      },
    });
    await ua.start();
    reg = new Registerer(ua);
    reg.stateChange.addListener((st) => {
      if (st === "Unregistered" && state.value === "connecting") { error.value = "АТС не приняла регистрацию"; teardown(); }
    });
    await reg.register();
    state.value = "ready";
    try { localStorage.setItem(KEY, ext.value); } catch { /* без запоминания */ }
    emit("registered", cfg.number);
  } catch (e) {
    error.value = (e as Error).name === "NotAllowedError" ? "Нет доступа к микрофону: разрешите его в настройках браузера" : (e as Error).message;
    await teardown();
  } finally {
    busy.value = false;
  }
}
async function teardown() {
  stopRing();
  window.clearInterval(tick);
  const u = ua;
  ua = null; reg = null; session = null;
  state.value = "off";
  incoming.value = false;
  if (u) { try { await u.stop(); } catch { /* уже закрыт */ } }
  emit("released");
}
async function disconnect() {
  busy.value = true;
  try { await reg?.unregister(); } catch { /* всё равно отключаем */ }
  await teardown();
  busy.value = false;
}
function answer() {
  if (session instanceof Invitation) {
    session.accept({ sessionDescriptionHandlerOptions: { constraints: { audio: true, video: false } } }).catch((e: Error) => { error.value = e.message; });
  }
}
function hangup() {
  const s = session;
  if (!s) return;
  if (s instanceof Invitation && s.state === SessionState.Initial) s.reject().catch(() => undefined);
  else if (s.state === SessionState.Established) s.bye().catch(() => undefined);
  else if (s instanceof Inviter) s.cancel().catch(() => undefined);
}
async function call() {
  const n = cleanNumber(dial.value);
  if (!ua || !n) return;
  error.value = "";
  const target = UserAgent.makeURI(sipUri(n, location.hostname));
  if (!target) { error.value = "Неверный номер"; return; }
  const inv = new Inviter(ua, target, { sessionDescriptionHandlerOptions: { constraints: { audio: true, video: false } } });
  attach(inv, n);
  inv.invite().catch((e: Error) => { error.value = e.message; endCall(); });
  dial.value = "";
}
function toggleMute() {
  const sdh = session?.sessionDescriptionHandler as Web.SessionDescriptionHandler | undefined;
  muted.value = !muted.value;
  sdh?.peerConnection?.getSenders().forEach((s) => { if (s.track) s.track.enabled = !muted.value; });
}

onMounted(async () => {
  try { ext.value = localStorage.getItem(KEY) ?? ""; } catch { /* без хранилища */ }
  if (!secure) return;
  try { options.value = await api<{ number: string; name: string }[]>("GET", "/api/softphone/extensions"); } catch (e) { error.value = (e as Error).message; }
  if (!options.value.some((o) => o.number === ext.value)) ext.value = "";
});
onUnmounted(() => { void teardown(); });
</script>

<style scoped>
.confirm { margin: 10px 0; padding: 10px; background: var(--warn-bg); color: var(--warn-fg); border-radius: 6px; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.dial { display: flex; gap: 8px; flex-wrap: wrap; }
</style>
