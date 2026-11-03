<template>
  <section class="card pad" aria-label="Версии Asterisk">
    <h2>Версии Asterisk</h2>
    <p class="muted small">Новая версия собирается рядом с работающей (15–30 минут, на низком приоритете, не от root) и проверяется; сборка телефонию не затрагивает. Включение перезапускает Asterisk: если за 5 минут вы не подтвердите, что звонки работают, или проверки после запуска не пройдут, вернётся прежняя версия. Станция в паре узлов: версию меняют по порядку для пары (раздел «Пара узлов» ниже).</p>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="data && !data.helper" role="note" class="alert">Служба применения не установлена: обновите станцию (update.sh) один раз, дальше всё делается здесь.</div>
    <div v-if="data" class="bar">
      <span>Сейчас работает: <b class="mono">{{ data.running ?? "не определена" }}</b></span>
      <span class="muted">разговоров: {{ data.calls ?? "?" }} · телефонов зарегистрировано: {{ data.phones }}</span>
    </div>

    <div v-if="sw?.state === 'pending'" class="pending" role="status">
      <b>Включена версия {{ sw.active }}. Проверьте звонки и подтвердите: осталось {{ left }}, затем вернётся {{ sw.previous }}.</b>
      <div class="muted small">Asterisk отвечает как версия {{ data!.running ?? "?" }} · телефонов зарегистрировано {{ data!.phones }}<span v-if="data!.phones_before !== null"> (до переключения {{ data!.phones_before }})</span>. Сделайте пробный звонок между двумя телефонами и во внешнюю линию.</div>
      <div class="row">
        <button class="primary" title="Всё работает: оставить новую версию, автооткат отменяется" :disabled="busy" @click="decide('confirm')">Подтвердить, всё работает</button>
        <button title="Не ждать таймера: сразу вернуть прежнюю версию Asterisk" :disabled="busy" @click="decide('revert')">Откатить сейчас</button>
      </div>
    </div>
    <div v-else-if="sw?.state === 'confirmed' && sw.previous" class="row" role="status">
      <span>Версия {{ sw.active }} подтверждена. Прежняя: <b class="mono">{{ sw.previous }}</b> (хранится для отката).</span>
      <button :title="`Вернуть прежнюю версию ${sw.previous}: Asterisk перезапустится`" :disabled="busy" @click="askRevert">Откатить на {{ sw.previous }}</button>
    </div>
    <div v-else-if="sw?.state === 'rolled_back' || sw?.state === 'failed'" :role="sw.state === 'failed' ? 'alert' : 'status'" :class="sw.state === 'failed' ? 'alert' : 'muted'">{{ sw.message }}</div>

    <div v-if="data?.wait" class="pending" role="status">
      <b>Версия {{ data.wait.target }} включится, когда закончатся разговоры</b> (сейчас идёт: {{ data.calls ?? "?" }}). Ждать не дольше получаса от {{ when(new Date(data.wait.since * 1000).toISOString()) }}; потом переключение отменится.
      <div class="row"><button title="Отказаться от переключения: версия не включится сама" :disabled="busy" @click="cancelWait">Отменить ожидание</button></div>
    </div>

    <div v-if="target" class="pending" role="group" aria-label="Подтверждение переключения">
      <b>Включить версию {{ target }}?</b> Asterisk перезапустится, идущие разговоры прервутся.
      <label v-if="(data?.calls ?? 0) > 0" class="check"><input title="Разговоры идут сейчас; без этой отметки переключение не начнётся" v-model="force" type="checkbox" /> Прервать идущие разговоры ({{ data!.calls }})</label>
      <div class="row">
        <button class="primary" :title="`Перезапустить Asterisk на версии ${target}; подтвердить нужно в течение 5 минут`" :disabled="busy || ((data?.calls ?? 0) > 0 && !force)" @click="doSwitch(false)">Включить {{ target }}</button>
        <button v-if="(data?.calls ?? 0) > 0" title="Не прерывать разговоры: версия включится сама, когда они закончатся (ждать можно до получаса)" :disabled="busy || force" @click="doSwitch(true)">Дождаться окончания разговоров</button>
        <button title="Не переключать" :disabled="busy" @click="target = ''">Отмена</button>
      </div>
    </div>

    <div v-if="building" class="jobbox">
      <JobProgress title="Сборка Asterisk" :progress="{ percent: data!.job.percent ?? 0, stage: `${data!.job.version}: ${data!.job.stage}` }" />
    </div>
    <div v-else-if="data?.job.state === 'failed'" role="alert" class="alert"><b>Сборка {{ data.job.version }} не удалась.</b> {{ data.job.stage }}</div>
    <div v-else-if="data?.job.state === 'ok'" role="status" class="ok-note">{{ data.job.stage }}</div>

    <div v-if="data" class="scroll">
      <table aria-label="Собранные версии">
        <thead><tr><th>Версия</th><th>Состояние</th><th>Собрана</th><th>Проверки</th><th></th></tr></thead>
        <tbody>
          <tr v-for="i in data.installed" :key="i.version">
            <td class="mono">{{ i.version }}</td>
            <td>{{ i.current ? "в работе" : i.version === sw?.previous ? "прежняя, для отката" : i.ok === false ? "проверка не пройдена" : "собрана, не включена" }}</td>
            <td class="nowrap">{{ i.built_at ? when(i.built_at) : "—" }}</td>
            <td><span v-for="c in i.checks" :key="c.name" :class="c.ok ? 'ok' : 'bad'" :title="c.detail">{{ c.ok ? "✓" : "✗" }} {{ c.name }}; </span></td>
            <td class="acts">
              <button class="mini" :title="`Перезапустить Asterisk на версии ${i.version}`" :disabled="busy || i.current || building || i.ok === false || pendingSw" @click="ask(i.version)">Включить</button>
              <button class="mini" :title="`Удалить собранную версию ${i.version} с диска`" :disabled="busy || i.current || building || i.version === sw?.previous" @click="drop(i.version)">Удалить</button>
            </td>
          </tr>
          <tr v-if="!data.installed.length"><td colspan="5" class="muted">Собранных рядом версий пока нет: работает версия из установки</td></tr>
          <tr v-if="data.installed.some((i) => i.current)">
            <td class="mono">legacy</td><td>прежняя установка (/usr)</td><td>—</td><td class="muted">первая сборка станции</td>
            <td class="acts"><button class="mini" title="Вернуться на прежнюю установку Asterisk: он перезапустится" :disabled="busy || building || pendingSw" @click="ask('legacy')">Включить</button></td>
          </tr>
        </tbody>
      </table>
    </div>

    <h3>Скачать и собрать</h3>
    <div class="row">
      <label>Версия
        <select title="Версия из проверенного списка; другую можно ввести вручную справа" v-model="pick">
          <option value="">— выберите —</option>
          <option v-for="k in free" :key="k.version" :value="k.version">{{ k.version }} — {{ k.note }}</option>
        </select></label>
      <label>или номер вручную
        <input title="Номер версии ветки 22, например 22.10.1; заблокированные версии принять нельзя" v-model="manual" placeholder="22.10.1" maxlength="20" /></label>
      <button class="primary" title="Скачать архив этой версии с GitHub, проверить сумму sha256 из релиза и собрать рядом с работающей" :disabled="busy || building || !chosen || !data?.helper" @click="build">Скачать и собрать</button>
    </div>
    <p v-if="data?.blocked.length" class="muted small">Заблокировано: <span v-for="b in data.blocked" :key="b.version"><b>{{ b.version }}</b> — {{ b.reason }}. </span></p>

    <h3>Собрать из своего архива</h3>
    <p class="muted small">Для станции без интернета: скачайте asterisk-X.tar.gz с официальной страницы релизов, а сумму sha256 возьмите из файла asterisk-X.sha256 той же страницы. Сумма защищает от подмены архива, только если вы взяли её из надёжного источника.</p>
    <div class="row">
      <label>Версия
        <input title="Номер версии архива, например 22.10.1" v-model="upVersion" placeholder="22.10.1" maxlength="20" /></label>
      <label>Сумма sha256
        <input title="64 символа из файла .sha256 официального релиза" class="mono wide" v-model="upSha" maxlength="64" placeholder="64 символа 0-9 a-f" /></label>
      <label>Архив
        <input title="Файл asterisk-X.tar.gz; не больше предела загрузки портала" type="file" accept=".gz,.tgz" @change="onFile" /></label>
      <label v-if="data?.gpg?.configured">Подпись архива (.asc)
        <input title="Файл asterisk-X.tar.gz.asc с той же страницы релизов: без верной подписи архив не принимается" type="file" accept=".asc" @change="onSig" /></label>
      <button class="primary" title="Загрузить архив, сверить сумму sha256 и подпись (если задан ключ) и собрать рядом с работающей версией" :disabled="busy || building || !file || !upVersion || upSha.length !== 64 || !data?.helper || (data?.gpg?.configured && !sigFile)" @click="uploadBuild">Загрузить и собрать</button>
    </div>

    <h3>Подпись GPG</h3>
    <p v-if="data?.gpg?.configured" class="muted small" role="status">Ключ задан, отпечаток <span class="mono">{{ data.gpg.fingerprint }}</span>. Версия без верной подписи этим ключом не принимается (при скачивании подпись берётся с сайта Asterisk, при своём архиве её загружают рядом).</p>
    <p v-else class="muted small">Ключ не задан: архив проверяется только суммой sha256. Чтобы проверять ещё и подпись разработчиков, вставьте их открытый ключ и отпечаток, который вы взяли на официальном сайте Asterisk.</p>
    <div class="row">
      <label>Открытый ключ
        <textarea title="Открытый ключ GPG разработчиков Asterisk целиком, от -----BEGIN PGP PUBLIC KEY BLOCK----- до -----END PGP PUBLIC KEY BLOCK-----" class="mono wide" v-model="gpgKey" rows="4" placeholder="-----BEGIN PGP PUBLIC KEY BLOCK-----"></textarea></label>
      <label>Отпечаток ключа
        <input title="40 символов 0-9 A-F, можно с пробелами; берите с официального сайта, не из того же места, откуда скачан ключ" class="mono wide" v-model="gpgFpr" maxlength="80" placeholder="40 символов" /></label>
      <button class="primary" title="Запомнить ключ: дальше версии Asterisk без верной подписи не принимаются" :disabled="busy || !gpgKey.trim() || !gpgFpr.trim()" @click="saveGpg">Сохранить ключ</button>
      <button v-if="data?.gpg?.configured" title="Убрать ключ: версии снова проверяются только суммой sha256" :disabled="busy" @click="clearGpg">Убрать ключ</button>
    </div>

    <details v-if="data?.log" class="logd"><summary title="Последние строки журнала сборки">Журнал сборки</summary>
      <pre class="logbox mono" aria-label="Журнал сборки">{{ data.log }}</pre></details>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api, upload } from "../api";
import { when } from "../format";
import JobProgress from "./JobProgress.vue";

interface Inst { version: string; current: boolean; built_at: string | null; ok: boolean | null; checks: { name: string; ok: boolean; detail: string }[] }
interface Sw { state?: string; active?: string; previous?: string; message?: string; seconds_left?: number }
interface Data {
  running: string | null; switch: Sw; wait: { target: string; since: number; until: number } | null; calls: number | null; phones: number; phones_before: number | null; installed: Inst[]; helper: boolean; log: string;
  gpg: { configured: boolean; fingerprint: string };
  known: { version: string; note: string }[]; blocked: { version: string; reason: string }[];
  job: { state: string | null; percent: number | null; stage: string | null; version: string | null };
}
const data = ref<Data | null>(null);
const error = ref(""); const busy = ref(false);
const pick = ref(""); const manual = ref("");
const upVersion = ref(""); const upSha = ref(""); const file = ref<File | null>(null);
const sigFile = ref<File | null>(null); const gpgKey = ref(""); const gpgFpr = ref("");
let timer: number | undefined; let alive = true;

const target = ref(""); const force = ref(false);
const sw = computed(() => data.value?.switch);
const pendingSw = computed(() => sw.value?.state === "pending" || !!data.value?.wait);
const left = computed(() => { const n = sw.value?.seconds_left ?? 0; return `${Math.floor(n / 60)}:${String(n % 60).padStart(2, "0")}`; });
const building = computed(() => data.value?.job.state === "running");
const free = computed(() => (data.value?.known ?? []).filter((k) => !data.value!.installed.some((i) => i.version === k.version)));
const chosen = computed(() => (manual.value.trim() || pick.value));

async function load() {
  window.clearTimeout(timer);
  try { data.value = await api<Data>("GET", "/api/maintenance/asterisk/versions"); } catch (e) { error.value = (e as Error).message; }
  if (alive) timer = window.setTimeout(load, building.value || pendingSw.value ? 3000 : 20000);
}
async function guard(fn: () => Promise<unknown>) {
  busy.value = true; error.value = "";
  try { await fn(); await load(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const build = () => guard(() => api("POST", "/api/maintenance/asterisk/versions/build", { version: chosen.value }));
const drop = (v: string) => guard(() => api("DELETE", `/api/maintenance/asterisk/versions/${encodeURIComponent(v)}`));
const ask = (v: string) => { target.value = v; force.value = false; };
const doSwitch = (idle: boolean) => guard(async () => {
  await api("POST", "/api/maintenance/asterisk/versions/switch", { version: target.value, force: force.value, when_idle: idle });
  target.value = "";
});
const cancelWait = () => guard(() => api("DELETE", "/api/maintenance/asterisk/versions/switch/wait"));
const askRevert = () => { if (window.confirm(`Вернуть прежнюю версию ${sw.value?.previous}? Asterisk перезапустится, разговоры прервутся.`)) void decide("revert"); };
const decide = (what: "confirm" | "revert") => guard(() => api("POST", `/api/maintenance/asterisk/versions/${what}`));
const onFile = (ev: Event) => { file.value = (ev.target as HTMLInputElement).files?.[0] ?? null; };
const onSig = (ev: Event) => { sigFile.value = (ev.target as HTMLInputElement).files?.[0] ?? null; };
const saveGpg = () => guard(async () => {
  await api("PUT", "/api/maintenance/asterisk/gpg", { key: gpgKey.value, fingerprint: gpgFpr.value });
  gpgKey.value = ""; gpgFpr.value = "";
});
const clearGpg = () => { if (window.confirm("Убрать ключ подписи? Версии Asterisk будут проверяться только суммой sha256.")) void guard(() => api("DELETE", "/api/maintenance/asterisk/gpg")); };
const uploadBuild = () => guard(async () => {
  if (data.value?.gpg.configured && sigFile.value) await upload("/api/maintenance/asterisk/versions/signature", sigFile.value);
  const q = new URLSearchParams({ version: upVersion.value.trim(), sha256: upSha.value.trim().toLowerCase() });
  await upload(`/api/maintenance/asterisk/versions/archive?${q}`, file.value!);
});
onMounted(() => { void load(); });
onBeforeUnmount(() => { alive = false; window.clearTimeout(timer); });
</script>

<style scoped>
.small { font-size: 0.85rem; }
.bar { margin: 8px 0; display: flex; gap: 16px; flex-wrap: wrap; align-items: baseline; }
.row { display: flex; gap: 10px; flex-wrap: wrap; align-items: flex-end; margin: 8px 0; }
.row label { display: flex; flex-direction: column; gap: 4px; }
.row select { max-width: 28rem; }
.wide { min-width: 30rem; max-width: 100%; }
.jobbox { margin: 12px 0; }
.pending { margin: 12px 0; padding: 12px; border: 1px solid var(--border); border-radius: 8px; background: var(--soft); }
.acts { display: flex; gap: 6px; }
.check { display: flex; gap: 6px; align-items: center; margin: 8px 0; }
.ok { color: var(--ok); }
.bad { color: var(--danger, #c0392b); }
.logd { margin-top: 12px; }
.logbox { max-height: 18rem; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }
h3 { margin: 18px 0 4px; font-size: 1rem; }
</style>
