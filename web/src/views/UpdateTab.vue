<template>
  <section class="card pad" aria-label="Версия станции">
    <h2>Установленная версия</h2>
    <p v-if="info">
      <b class="mono">{{ info.version }}</b>
      <span v-if="info.build" class="muted"> · сборка <span class="mono">{{ info.build }}</span></span>
      <span class="muted"> · схема базы <span class="mono">{{ info.migration }}</span></span>
    </p>
    <div v-if="offline" role="status" class="alert">Портал сейчас недоступен: идёт перезапуск при обновлении. Страница подключится сама.</div>
    <div v-if="info && !info.helper" role="note" class="alert">
      Служба применения не установлена. Один раз обновите станцию из консоли (update.sh): после этого обновления, откат и восстановление делаются здесь.
    </div>
    <div v-if="info && info.job.state === 'running'" class="alert runbox">
      <JobProgress :title="`${title(info.job.action)}…`" :progress="info.job.progress ?? null" :offline="offline" />
      <div class="small">Не закрывайте страницу и не перезагружайте сервер: при ошибке всё вернётся автоматически.</div>
    </div>
    <div v-else-if="info && info.job.state === 'ok' && info.job.action && info.job.action !== 'list' && info.job.action !== 'apply-network'" role="status" class="ok-note">
      {{ title(info.job.action) }} выполнено ({{ when(info.job.at) }}).
      <button title="Перезагрузить страницу, чтобы загрузился новый интерфейс" class="mini" @click="reload">Обновить страницу</button>
    </div>
    <div v-else-if="info && info.job.state === 'failed' && info.job.action !== 'apply-network'" role="status" class="alert">
      <b>{{ title(info.job.action) }} не выполнено</b> ({{ when(info.job.at) }}): {{ info.job.message }}
    </div>
    <button v-if="info && info.job.state !== 'none'" class="mini" title="Показать подробный журнал последней операции помощника" @click="toggleLog">
      {{ showLog ? "Скрыть журнал" : "Показать журнал последней операции" }}</button>
    <pre v-if="showLog" class="logbox mono" aria-label="Журнал операции">{{ logText || "Журнал пуст" }}</pre>
  </section>

  <section class="card pad" aria-label="Загрузка обновления">
    <h2>Обновление</h2>
    <p class="muted small">Загрузите архив <span class="mono">NodusPBX.tar.gz</span>. Перед установкой станция сама сохранит копию программы и базы; если после обновления портал не заработает, всё вернётся назад автоматически. Звонки на время перезапуска прервутся.</p>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <label class="field">Файл обновления
      <input title="Архив NodusPBX.tar.gz, полученный от разработчика; проверяется до установки" type="file" accept=".gz,.tgz,application/gzip" :disabled="busy || !canUse" @change="onArchive" />
    </label>
    <div v-if="info?.staged_update" class="staged" aria-label="Загруженное обновление">
      <p>Загружено: версия <b class="mono">{{ info.staged_update.version ?? "?" }}</b>
        <span v-if="info.staged_update.build"> · сборка <span class="mono">{{ info.staged_update.build }}</span></span>
        · схема <span class="mono">{{ info.staged_update.migration }}</span> · {{ size(info.staged_update.size) }}</p>
      <p class="muted small">SHA-256: <span class="mono">{{ info.staged_update.sha256 }}</span></p>
      <p v-if="info.staged_update.same_build" class="alert">Эта сборка уже установлена: повторная установка ничего не изменит.</p>
      <label v-if="info.signature_required" class="field">Файл подписи (.sig)
        <input title="Подпись обновления от разработчика; без неё обновление не принимается" type="file" accept=".sig" :disabled="busy" @change="onSignature" />
      </label>
      <p v-if="info.signature_required" :class="info.staged_update.has_signature ? 'muted small' : 'alert'">
        {{ info.staged_update.has_signature ? "Подпись загружена, её проверит служба применения." : "Нужна подпись: на этой станции принимаются только подписанные обновления." }}</p>
      <div class="row">
        <button title="Убрать загруженный файл, ничего не устанавливая" :disabled="busy" @click="discard">Отменить</button>
        <button title="Сохранить копию, установить обновление и перезапустить службы; при сбое откат сам" class="primary"
          :disabled="busy || !canStart" @click="start">Установить обновление</button>
      </div>
    </div>
    <p v-if="info" class="muted small">Самый большой принимаемый файл: {{ info.max_upload_mb }} МБ (настройка «update.max_upload_mb»).</p>
  </section>

  <section v-if="info?.kept_update" class="card pad" aria-label="Архив для второго узла">
    <h2>Архив для второго узла</h2>
    <p class="muted small">Последнее установленное обновление: версия <b class="mono">{{ info.kept_update.version ?? "?" }}</b>
      <span v-if="info.kept_update.build"> · сборка <span class="mono">{{ info.kept_update.build }}</span></span>
      · {{ size(info.kept_update.size) }}. Скачайте файл и загрузите его в портале второго узла в блоке «Обновление», чтобы на обоих узлах стояла одна сборка.</p>
    <p class="muted small">SHA-256: <span class="mono">{{ info.kept_update.sha256 }}</span></p>
    <div class="row">
      <a class="btn" title="Скачать архив последнего установленного обновления для второго узла" href="/api/system/update/kept/archive" download>Скачать архив</a>
      <a v-if="info.kept_update.has_signature" class="btn" title="Скачать подпись этого архива; без неё второй узел его не примет" href="/api/system/update/kept/signature" download>Скачать подпись</a>
    </div>
  </section>

  <section class="card pad" aria-label="Откат">
    <div class="head">
      <h2>Откат к прежней версии</h2>
      <button title="Заново прочитать список сохранённых версий" class="mini" :disabled="busy || !canUse" @click="refreshVersions">Обновить список</button>
    </div>
    <div class="scroll">
      <table v-if="info?.versions.length">
        <thead><tr><th>Копия от</th><th>Версия</th><th>Сборка</th><th></th></tr></thead>
        <tbody>
          <tr v-for="v in [...info.versions].reverse()" :key="v.stamp">
            <td class="nowrap mono">{{ stampText(v.stamp) }}</td>
            <td class="mono">{{ v.version ?? "—" }}</td>
            <td class="mono small">{{ v.build ?? "—" }}</td>
            <td><button :title="`Вернуть программу и базу к состоянию на ${stampText(v.stamp)}; всё, что изменено позже, будет потеряно`"
              class="mini danger" :disabled="busy || !canUse || !v.complete" @click="rollback(v.stamp)">Откатить</button></td>
          </tr>
        </tbody>
      </table>
      <p v-else class="muted">Сохранённых версий пока нет: копия создаётся перед каждым обновлением.</p>
    </div>
    <details v-if="info?.history.length"><summary>История обновлений</summary>
      <pre class="logbox mono">{{ info.history.join("\n") }}</pre></details>
  </section>
</template>

<script setup lang="ts">
import { whenFull as when } from "../format";
import { computed, onMounted, ref } from "vue";
import { api, upload } from "../api";
import JobProgress from "../components/JobProgress.vue";
import { ACTION_TITLES, type Staged, useSystem } from "../system";

const { info, offline, error: loadError, load } = useSystem();
const error = ref("");
const busy = ref(false);
const showLog = ref(false);
const logText = ref("");

const canUse = computed(() => !!info.value?.helper && info.value.job.state !== "running");
const canStart = computed(() => {
  const s = info.value?.staged_update;
  return canUse.value && !!s && (!info.value!.signature_required || !!s.has_signature);
});
const title = (a: string | null) => ACTION_TITLES[a ?? ""] ?? "Операция";
const size = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} МБ` : `${Math.max(1, Math.round(n / 1024))} КБ`);
const stampText = (s: string) => `${s.slice(6, 8)}.${s.slice(4, 6)}.${s.slice(0, 4)} ${s.slice(9, 11)}:${s.slice(11, 13)}`;
const reload = () => window.location.reload();

async function guard(fn: () => Promise<void>) {
  busy.value = true; error.value = "";
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const onArchive = (ev: Event) => guard(async () => {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  if (!f) return;
  await upload<Staged>("/api/system/update/archive", f);
  input.value = "";
  await load();
});
const onSignature = (ev: Event) => guard(async () => {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  if (!f) return;
  await upload("/api/system/update/signature", f);
  input.value = "";
  await load();
});
const discard = () => guard(async () => { await api("DELETE", "/api/system/update/staged"); await load(); });
const start = () => guard(async () => {
  const s = info.value!.staged_update!;
  if (!confirm(`Установить версию ${s.version ?? "?"}? Станция перезапустится, звонки на это время прервутся.`)) return;
  await api("POST", "/api/system/update/start", { sha256: s.sha256 });
  await load();
});
const refreshVersions = () => guard(async () => { await api("POST", "/api/system/versions/refresh"); setTimeout(load, 1500); });
const rollback = (stamp: string) => guard(async () => {
  if (!confirm(`Откатить станцию к копии от ${stampText(stamp)}? Программа и база вернутся к тому состоянию, всё изменённое после него пропадёт. Звонки прервутся.`)) return;
  await api("POST", "/api/system/rollback", { stamp });
  await load();
});
async function toggleLog() {
  showLog.value = !showLog.value;
  if (showLog.value) logText.value = (await api<{ log: string }>("GET", "/api/system/log")).log;
}
onMounted(async () => { await load(); error.value = loadError.value; });
</script>

<style scoped>
.staged { display: flex; flex-direction: column; gap: 8px; padding: 12px; border: 1px solid var(--border); border-radius: 8px; }
.logbox { max-height: 320px; overflow: auto; white-space: pre-wrap; font-size: 12px; padding: 12px;
  background: var(--bg); border: 1px solid var(--border); border-radius: 8px; }
.runbox { display: flex; flex-direction: column; gap: 10px; }
.card + .card { margin-top: 12px; }
.card { display: flex; flex-direction: column; gap: 12px; }
</style>
