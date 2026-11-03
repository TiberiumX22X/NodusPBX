<template>
  <AuthCard wide>
    <div v-if="!unlocked" class="form">
      <h2 class="title">Первоначальная настройка</h2>
      <p class="muted hint">
        Введите ключ установки. Он напечатан в конце установки; если потерялся, на сервере
        выполните <span class="mono">nodus-cli setup-code</span>.
      </p>
      <form class="form" @submit.prevent="unlock">
        <input title="Код из конца установки, 16 символов вида XXXX-XXXX-XXXX-XXXX; потерян — выполните nodus-cli setup-code" v-model="code" class="mono code" aria-label="Ключ установки" placeholder="XXXX-XXXX-XXXX-XXXX"
          autocomplete="off" autofocus />
        <div v-if="error" role="alert" class="alert">{{ error }}</div>
        <button title="Проверить ключ установки и открыть мастер настройки" class="primary" :disabled="busy || !code.trim()">Продолжить</button>
      </form>
    </div>

    <div v-else-if="finished" class="form">
      <h2 class="title">Станция настроена</h2>
      <p class="ok-note">Администратор «{{ login }}» создан. Войдите под ним: при первом входе
        нужно подключить приложение-аутентификатор (второй фактор).</p>
      <p v-if="applyState === 'requested'" class="ok-note">
        Сетевые настройки применяются автоматически (перезапуск Asterisk, около минуты).</p>
      <p v-else class="alert">
        Автоприменение недоступно на этом сервере: после входа нажмите «Применить» в
        Настройках → Сеть.</p>
      <button title="Закрыть мастер и открыть страницу входа администратора" class="primary" @click="emit('done')">Перейти ко входу</button>
    </div>

    <div v-else class="form">
      <ol class="steps" aria-label="Шаги">
        <li v-for="(s, i) in STEPS" :key="s" :class="{ on: i === step, done: i < step }">{{ s }}</li>
      </ol>

      <section v-if="step === 0" class="form">
        <h2>Станция</h2>
        <label class="field">Название станции
          <input title="Отображаемое имя станции, до 128 символов, например «Офис Москва»" v-model="f.name" maxlength="128" />
        </label>
        <label class="field">Часовой пояс
          <TimezonePicker v-model="f.timezone" label="Часовой пояс" title="Часовой пояс станции для журналов и расписаний: выберите город" />
        </label>
        <button title="Подставить часовой пояс, определённый операционной системой сервера" v-if="det.timezone && det.timezone !== f.timezone" type="button" class="mini"
          @click="f.timezone = det.timezone!">Взять из системы: {{ zoneLabel(det.timezone) }}</button>
      </section>

      <section v-else-if="step === 1" class="form">
        <h2>Сеть</h2>
        <label class="field">Адрес сервера для SIP
          <input title="IP-адрес сервера, на который телефоны будут регистрироваться по SIP, например 192.168.1.10" v-model="f.sipBind" list="addrs" class="mono" placeholder="192.168.1.10" />
          <datalist id="addrs"><option v-for="i in det.interfaces" :key="i.address" :value="i.address">{{ i.name }}</option></datalist>
        </label>
        <p class="muted small">Найдено: {{ det.interfaces.map((i) => `${i.name} ${i.address}`).join(", ") || "ничего (введите вручную)" }}.
          Телефоны будут регистрироваться на этот адрес.</p>
        <label class="field">Локальные сети (через запятую, CIDR)
          <input title="Сети телефонов через запятую в формате CIDR, например 192.168.0.0/16" v-model="f.localNets" class="mono" placeholder="192.168.0.0/16" />
        </label>
        <button title="Заполнить список локальных сетей по найденным сетевым интерфейсам сервера" v-if="det.interfaces.length" type="button" class="mini"
          @click="f.localNets = [...new Set(det.interfaces.map((i) => i.network))].join(', ')">
          Подставить сети интерфейсов</button>
        <label class="field">Внешний адрес для NAT (пусто — не нужен)
          <input title="Публичный IP для NAT, например 203.0.113.5; оставьте пустым, если NAT не используется" v-model="f.wan" class="mono" placeholder="203.0.113.5" />
        </label>
        <div class="grid3">
          <label class="field">Порт UDP<input title="Порт SIP по UDP, обычно 5060" v-model.number="f.udp" type="number" /></label>
          <label class="field">Порт TCP (0 — выключен)<input title="Порт SIP по TCP, обычно 5060; 0 отключает TCP" v-model.number="f.tcp" type="number" /></label>
          <label class="field">Порт TLS<input title="Порт SIP по TLS, обычно 5061" v-model.number="f.tls" type="number" /></label>
          <label class="field">RTP от<input title="Первый порт диапазона RTP (медиа-трафик), например 10000" v-model.number="f.rtpStart" type="number" /></label>
          <label class="field">RTP до<input title="Последний порт диапазона RTP, например 20000; на разговор нужно два порта" v-model.number="f.rtpEnd" type="number" /></label>
          <label class="field">Одновременных звонков<input title="Максимум одновременных звонков на станции, целое число" v-model.number="f.calls" type="number" /></label>
        </div>
        <p class="muted small">В диапазоне RTP нужно два порта на каждый разговор.</p>
      </section>

      <section v-else-if="step === 2" class="form">
        <h2>Нумерация</h2>
        <p class="muted small">Внесите диапазоны добавочных вручную: номера из диапазонов можно выдавать
          абонентам. Шаблонов нет, чтобы не ошибиться за вас. Сами добавочные и телефоны
          создаются после входа, в разделе «Добавочные».</p>
        <div v-if="ranges.length" class="scroll"><table>
          <thead><tr><th>Диапазон</th><th>Занято</th><th></th></tr></thead>
          <tbody><tr v-for="r in ranges" :key="r.id">
            <td class="mono">{{ r.range_start }}–{{ r.range_end }}</td>            <td>{{ r.used }} из {{ r.size }}</td>
            <td><button title="Убрать диапазон из списка; добавочные из него выдавать станет нельзя" type="button" class="mini danger" @click="dropRange(r.id)">Удалить</button></td>
          </tr></tbody></table></div>
        <p v-else class="muted">Диапазонов пока нет.</p>
        <form class="inline" @submit.prevent="addRange">
          <label class="field">С<input title="Первый номер диапазона добавочных, только цифры, например 100" v-model="rs" class="mono" inputmode="numeric" required /></label>
          <label class="field">По<input title="Последний номер диапазона добавочных, только цифры, например 199" v-model="re" class="mono" inputmode="numeric" required /></label>
          <button title="Сохранить диапазон; номера из него можно будет выдавать абонентам" class="primary">Добавить диапазон</button>
        </form>
      </section>

      <section v-else-if="step === 3" class="form">
        <h2>Записи и безопасность</h2>
        <p class="muted small">Свободно на разделе записей: {{ det.disk.free_gb ?? "?" }} ГБ из {{ det.disk.total_gb ?? "?" }}.</p>
        <label class="field">Папка записей<input title="Каталог на сервере для записей разговоров, например /var/spool/asterisk/monitor" v-model="f.recDir" class="mono" /></label>
        <label class="field">Хранить записи, дней<input title="Через сколько дней записи удаляются автоматически, целое число" v-model.number="f.recDays" type="number" /></label>
        <label class="field">Минимальная длина пароля<input title="Наименьшее число символов в пароле пользователя, например 12" v-model.number="f.pwLen" type="number" /></label>
        <label class="chk"><input title="Включите, если портал открывается по http без HTTPS; иначе войти не получится" v-model="f.http" type="checkbox" />
          Портал работает по http, без HTTPS (закрытый сегмент)</label>
        <p class="muted small">Включите, если открываете портал по адресу http://…: иначе войти не получится.
          Если перед порталом стоит HTTPS, флажок снимите.</p>
        <label class="field">Антифрод
          <select title="Режим защиты от мошеннических звонков: только наблюдение или блокировка нарушителей" v-model="f.fraud">
            <option value="observe">Наблюдение (ничего не блокирует)</option>
            <option value="enforce">Блокировка</option>
          </select>
        </label>
      </section>

      <section v-else class="form">
        <h2>Администратор</h2>
        <p class="muted small">Последний шаг: создаётся первый администратор, настройка закрывается.
          Второй фактор (аутентификатор) подключается при первом входе.</p>
        <label class="field">Логин<input title="Логин первого администратора, латиница без пробелов" v-model="a.login" class="mono" autocomplete="username" /></label>
        <label class="field">Имя<input title="Отображаемое имя администратора, например Иван Петров" v-model="a.name" /></label>
        <label class="field">Пароль (не короче {{ f.pwLen }})
          <input title="Пароль администратора не короче минимальной длины, заданной на предыдущем шаге" v-model="a.pw" type="password" autocomplete="new-password" /></label>
        <label class="field">Пароль ещё раз
          <input title="Повторите пароль, чтобы исключить опечатку" v-model="a.pw2" type="password" autocomplete="new-password" /></label>
      </section>

      <div v-if="error" role="alert" class="alert">{{ error }}</div>
      <div class="row between">
        <button title="Вернуться на предыдущий шаг; введённые данные сохраняются" type="button" :disabled="busy || step === 0" @click="step--; error = ''">Назад</button>
        <button title="Сохранить шаг и перейти к следующему" v-if="step < STEPS.length - 1" class="primary" :disabled="busy" @click="next">
          {{ step === 2 ? "Далее" : "Сохранить и далее" }}</button>
        <button title="Создать администратора и закрыть мастер настройки; повторно он не запускается" v-else class="primary" :disabled="busy || !a.login || !a.pw" @click="finish">Завершить настройку</button>
      </div>
    </div>
  </AuthCard>
</template>

<script setup lang="ts">
import { reactive, ref } from "vue";
import { api } from "../api";
import TimezonePicker from "../components/TimezonePicker.vue";
import { zoneLabel } from "../timezones";
import AuthCard from "../components/AuthCard.vue";

const emit = defineEmits<{ done: [] }>();
const STEPS = ["Станция", "Сеть", "Нумерация", "Записи", "Администратор"];

interface Iface { name: string; address: string; network: string }
interface Range { id: number; range_start: string; range_end: string; purpose: string | null; used: number; size: number }
interface State {
  detect: {
    hostname: string; interfaces: Iface[]; timezone: string | null; timezones: string[];
    disk: { free_gb: number | null; total_gb: number | null }; asterisk: string | null;
  };
  values: Record<string, unknown>;
  ranges: Range[];
}

const code = ref("");
const unlocked = ref(false);
const finished = ref(false);
const busy = ref(false);
const error = ref("");
const step = ref(0);
const login = ref("");
const applyState = ref("");
const det = ref<State["detect"]>({
  hostname: "", interfaces: [], timezone: null, timezones: [], disk: { free_gb: null, total_gb: null }, asterisk: null,
});
const ranges = ref<Range[]>([]);
const f = reactive({
  name: "", timezone: "", sipBind: "", localNets: "", wan: "", udp: 5060, tcp: 0, tls: 5061,
  rtpStart: 10000, rtpEnd: 20000, calls: 100, recDir: "", recDays: 365, pwLen: 12, fraud: "observe", http: false,
});
const rs = ref(""); const re = ref("");
const a = reactive({ login: "", name: "", pw: "", pw2: "" });

const H = () => ({ "X-Setup-Token": code.value });
const call = <T,>(m: string, u: string, body?: unknown) => api<T>(m, "/api/setup" + u, body, H());

function load(s: State) {
  det.value = s.detect;
  ranges.value = s.ranges;
  const v = s.values;
  f.name = v["station.name"] as string;
  f.timezone = (v["station.timezone"] as string) || s.detect.timezone || "";
  f.sipBind = (v["network.sip_bind"] as string) || s.detect.interfaces[0]?.address || "";
  f.localNets = ((v["network.local_nets"] as string[]) ?? []).join(", ");
  f.wan = v["network.wan_address"] as string;
  f.udp = v["sip.udp_port"] as number; f.tcp = v["sip.tcp_port"] as number; f.tls = v["sip.tls_port"] as number;
  f.rtpStart = v["network.rtp_start"] as number; f.rtpEnd = v["network.rtp_end"] as number;
  f.calls = v["calls.max_concurrent"] as number;
  f.recDir = v["recordings.dir"] as string; f.recDays = v["recordings.retention_days"] as number;
  f.pwLen = v["auth.password_min_length"] as number; f.fraud = v["antifraud.mode"] as string;
  f.http = !(v["auth.cookie_secure"] as boolean) || window.location.protocol === "http:";
  if (!f.localNets && s.detect.interfaces.length) f.localNets = s.detect.interfaces.map((i) => i.network).join(", ");
}

async function reload() { load(await call<State>("GET", "/state")); }

async function guarded(fn: () => Promise<void>) {
  busy.value = true; error.value = "";
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}

const unlock = () => guarded(async () => {
  await call("POST", "/check");
  await reload();
  unlocked.value = true;
});

function stepValues(): Record<string, unknown> | null {
  if (step.value === 0) return { "station.name": f.name.trim(), "station.timezone": f.timezone.trim() };
  if (step.value === 1) {
    return {
      "network.sip_bind": f.sipBind.trim(), "network.wan_address": f.wan.trim(),
      "network.local_nets": f.localNets.split(",").map((x) => x.trim()).filter(Boolean),
      "sip.udp_port": f.udp, "sip.tcp_port": f.tcp, "sip.tls_port": f.tls,
      "network.rtp_start": f.rtpStart, "network.rtp_end": f.rtpEnd, "calls.max_concurrent": f.calls,
    };
  }
  if (step.value === 3) {
    return {
      "recordings.dir": f.recDir.trim(), "recordings.retention_days": f.recDays,
      "auth.password_min_length": f.pwLen, "antifraud.mode": f.fraud,
      "auth.cookie_secure": !f.http,
    };
  }
  return null;
}

const next = () => guarded(async () => {
  if (step.value === 2) {
    if (rs.value.trim() || re.value.trim()) {
      // диапазон введён, но не добавлен кнопкой: добавляем сами, чтобы он не потерялся
      await call("POST", "/ranges", { range_start: rs.value.trim(), range_end: re.value.trim(), purpose: null });
      rs.value = ""; re.value = "";
      await reload();
    }
    if (!ranges.value.length) throw new Error("Добавьте хотя бы один диапазон добавочных, например 100–199");
  }
  const v = stepValues();
  if (v) {
    await call("PUT", "/settings", { values: v });
  }
  step.value++;
});

const addRange = () => guarded(async () => {
  await call("POST", "/ranges", { range_start: rs.value, range_end: re.value, purpose: null });
  rs.value = ""; re.value = "";
  await reload();
});
const dropRange = (id: number) => guarded(async () => { await call("DELETE", `/ranges/${id}`); await reload(); });

const finish = () => guarded(async () => {
  if (a.pw !== a.pw2) throw new Error("Пароли не совпадают");
  const r = await call<{ apply: string }>("POST", "/finish", { login: a.login.trim(), full_name: a.name.trim() || null, password: a.pw });
  applyState.value = r.apply;
  login.value = a.login.trim();
  a.pw = ""; a.pw2 = "";
  finished.value = true;
});

</script>

<style scoped>
.title { text-align: center; }
.hint { margin: 0; text-align: center; font-size: 14px; line-height: 1.45; }
.code { min-height: 56px; font-size: 22px; letter-spacing: 3px; text-align: center; }
.steps { display: flex; flex-wrap: wrap; gap: 6px; list-style: none; margin: 0; padding: 0; font-size: 13px; }
.steps li { padding: 4px 12px; border-radius: 16px; background: var(--bg); color: var(--muted); }
.steps li.on { background: var(--primary); color: var(--on-primary); font-weight: 600; }
.steps li.done { color: var(--primary); }
.grid3 { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; }
.inline { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 12px; align-items: end; }
.chk { display: flex; gap: 8px; align-items: center; font-size: 14px; }
.between { justify-content: space-between; }
</style>
