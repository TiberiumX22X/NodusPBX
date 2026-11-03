<template>
  <header class="head">
    <div>
      <h1>Резервные копии</h1>
      <div class="muted sub">База, настройки и ключ шифрования одним архивом · хранятся на самом узле, главный узел отдаёт их и резервному</div>
    </div>
    <div class="bar"><label class="mini btn upl" title="Выбрать архив копии на компьютере, чтобы восстановить из него станцию (например, на новом сервере)">Загрузить копию с компьютера
        <input data-notip type="file" accept=".gz,.tgz,application/gzip" hidden :disabled="busy || !canUse" @change="onUpload" /></label>
      <button title="Создать архив базы, настроек и ключа шифрования на этом узле" class="primary" :disabled="busy" @click="create">Сделать копию сейчас</button></div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="notice" role="status" class="ok">{{ notice }}</div>

  <section class="card pad">
    <p v-if="list">
      Автоматическая копия: <b>{{ list.enabled ? "включена" : "выключена" }}</b> (расписание и срок хранения — ниже, в «Расписании копий»).
      Папка на узле: <span class="mono">{{ list.dir }}</span>.
    </p>
    <p class="muted small">В архиве лежит ключ шифрования (nodus.env): храните файл только в надёжном месте. Восстановить станцию из копии можно кнопкой «Восстановить» в строке архива или загрузив архив с компьютера.</p>
    <div v-if="offline" role="status" class="alert">Портал сейчас недоступен: идёт перезапуск при восстановлении. Страница подключится сама.</div>
    <div v-if="sys && !sys.helper" role="note" class="alert">Служба применения не установлена: один раз обновите станцию из консоли (update.sh), затем восстановление работает из портала.</div>
    <div v-if="sys && sys.job.state === 'running' && sys.job.action === 'restore'" role="status" class="alert"><b>Идёт восстановление…</b> Не закрывайте страницу.</div>
    <div v-else-if="sys && sys.job.action === 'restore' && sys.job.state === 'ok'" role="status" class="ok-note">Восстановление выполнено. Войдите заново.
      <button title="Перезагрузить страницу и войти снова" class="mini" @click="reload">Обновить страницу</button></div>
    <div v-else-if="sys && sys.job.action === 'restore' && sys.job.state === 'failed'" role="status" class="alert"><b>Восстановление не выполнено:</b> {{ sys.job.message }}</div>
  </section>

  <section v-if="sys?.staged_restore" class="card pad" aria-label="Восстановление из копии">
    <h2>Восстановление из копии</h2>
    <p>Копия: <b class="mono">{{ sys.staged_restore.name }}</b> · версия {{ sys.staged_restore.version ?? "?" }}
      · схема {{ sys.staged_restore.migration ?? "?" }} · от {{ sys.staged_restore.created_at ? new Date(sys.staged_restore.created_at).toLocaleString("ru-RU") : "?" }}</p>
    <p class="alert">База станции будет заменена содержимым копии. Прежняя база перед этим сохраняется на сервере (pre-restore-*.dump). Портал и звонки на время восстановления остановятся.</p>
    <div v-if="sys.staged_restore.check.blockers.length" role="alert" class="alert err">
      <p v-for="b in sys.staged_restore.check.blockers" :key="b"><b>Здесь восстановить нельзя.</b> {{ b }}</p>
    </div>
    <div class="alert" aria-label="Сверка копии с этой станцией">
      <p v-if="!sys.staged_restore.check.known"><b>Паспорта станции в копии нет</b> — она сделана прежней версией, откуда она снята, определить нельзя.</p>
      <template v-else>
        <p><b>Копия снята:</b> узел {{ sys.staged_restore.check.copy?.source_node ?? "—" }}
          ({{ sys.staged_restore.check.copy?.source_role ?? "без резервирования" }}), узлы:
          {{ sys.staged_restore.check.copy?.nodes.map(n => `${n.name} ${n.address}`).join(", ") || "—" }}.</p>
        <ul class="plain">
          <li>Станция: <b>{{ sys.staged_restore.check.same_station ? "та же" : "ДРУГАЯ" }}</b></li>
          <li>Состав узлов: <b>{{ sys.staged_restore.check.same_nodes ? "совпадает" : "отличается" }}</b></li>
          <li>Сеть и порты SIP: <b>{{ sys.staged_restore.check.same_network ? "совпадают" : "отличаются" }}</b></li>
        </ul>
      </template>
      <p v-for="w in sys.staged_restore.check.warnings" :key="w" class="err">⚠ {{ w }}</p>
    </div>
    <label class="chk">
      <input title="Рекомендуется: после восстановления узлы, адреса, роли, сеть, порты SIP и идентификатор станции остаются такими, как были здесь, — копия с другой станции не перепишет настройки узлов" v-model="keepStation" type="checkbox" />
      Оставить узлы, сеть и порты SIP этой станции (рекомендуется)</label>
    <label v-if="needConfirm" class="chk">
      <input title="Копия не совпадает с этой станцией: подтвердите, что понимаете, что именно восстанавливаете" v-model="confirmOther" type="checkbox" />
      Я понимаю, что копия не совпадает с этой станцией, и всё равно восстанавливаю</label>
    <label v-if="sys.staged_restore.has_key" class="chk">
      <input title="Нужно на новом сервере: без ключа из копии не расшифровать пароли SIP и секреты второго фактора" v-model="takeKey" type="checkbox" />
      Взять ключ шифрования из копии (на новом сервере)</label>
    <div class="row">
      <button title="Отменить восстановление, ничего не меняя" :disabled="busy" @click="dropRestore">Отмена</button>
      <button title="Заменить базу содержимым копии; портал на время перезапустится" class="primary danger" :disabled="busy || !canUse || !!sys.staged_restore.check.blockers.length || (needConfirm && !confirmOther)" @click="startRestore">Восстановить базу</button>
    </div>
  </section>

  <section v-if="arc" class="card pad" aria-label="Внешний архив">
    <h2>Внешний архив</h2>
    <p v-if="!arc.enabled" class="muted">
      Выключен: записи и копии хранятся только на узлах. Хранилище (NAS) подключается в блоке «Внешний архив» ниже на этой странице.
    </p>
    <template v-else>
      <p>
        Хранилище: <span class="mono">{{ arc.mode === "path" ? arc.target : arc.mode === "rsync" ? `rsync://${arc.target}` : arc.mode === "smb" ? `//${arc.target}/${arc.share}` : `${arc.target}:${arc.share}` }}</span>.
        В архиве записей: <b>{{ arc.archived }}</b>, ждут отправки: <b>{{ arc.pending }}</b>.
      </p>
      <p v-if="arc.last" :class="arc.last.ok ? 'muted' : 'err'">
        Последний проход {{ new Date(arc.last.at * 1000).toLocaleString("ru-RU") }}:
        {{ arc.last.ok ? `успешно, отправлено ${arc.last.sent ?? 0}` : `ошибка: ${arc.last.error}` }}
      </p>
    </template>
    <div v-if="arc.mode === 'smb' || arc.mode === 'nfs'" class="mount" aria-label="Подключение хранилища">
      <p>Подключение на этом узле:
        <b :class="arc.mounted ? '' : 'err'">{{ arc.mounted ? `подключено (${arc.mount_point})` : "не подключено" }}</b>.
        <span class="muted">После переключения узлов новый главный подключает хранилище сам.</span></p>
      <div v-if="arc.mode === 'smb'" class="row">
        <input title="Пароль пользователя SMB; хранится в базе зашифрованным, обратно не показывается" v-model="arcPassword" type="password" autocomplete="new-password" :placeholder="arc.has_password ? 'Пароль сохранён (введите новый, чтобы заменить)' : 'Пароль SMB'" />
        <button title="Сохранить пароль SMB в зашифрованном виде" class="mini" :disabled="busy || !arcPassword" @click="savePassword">Сохранить пароль</button>
      </div>
      <div class="row">
        <button title="Смонтировать хранилище на этом узле, внести в fstab и проверить запись; при неудаче всё возвращается" class="primary mini" :disabled="busy || !arc.helper || sys?.job.state === 'running'" @click="mountArchive">Подключить хранилище</button>
        <button title="Отключить хранилище и убрать его из fstab; настройки архива останутся" class="mini" :disabled="busy || !arc.helper || sys?.job.state === 'running'" @click="unmountArchive">Отключить</button>
      </div>
      <p v-if="sys && sys.job.action?.startsWith('archive-') && sys.job.state === 'running'" role="status" class="alert">{{ ACTION_TITLES[sys.job.action] }}…</p>
      <p v-else-if="sys && sys.job.action?.startsWith('archive-') && sys.job.state === 'failed'" role="alert" class="alert">{{ ACTION_TITLES[sys.job.action] }}: не удалось. {{ sys.job.message }}</p>
      <p v-else-if="sys && sys.job.action?.startsWith('archive-') && sys.job.state === 'ok'" role="status" class="note">{{ ACTION_TITLES[sys.job.action] }}: выполнено. {{ sys.job.message }}</p>
    </div>
    <button title="Проверить, что внешнее хранилище доступно и в него можно записывать" class="mini" :disabled="busy" @click="testArchive">Проверить хранилище</button>
  </section>

  <h2 v-if="canSettings" class="sec">Расписание копий</h2>
  <SettingsForm v-if="canSettings" :fields="BACKUP_FIELDS" :lead="BACKUP_LEAD" save-title="Сохранить расписание и хранение автоматических копий" @saved="load" />
  <h2 v-if="canSettings" class="sec">Параметры внешнего архива</h2>
  <SettingsForm v-if="canSettings" :fields="ARCHIVE_FIELDS" :lead="ARCHIVE_LEAD" save-title="Сохранить параметры отправки записей и копий во внешний архив" @saved="load" />

  <section class="card scroll">
    <table>
      <thead><tr><th>Когда</th><th>Тип</th><th>Размер</th><th>Файл</th><th></th></tr></thead>
      <tbody>
        <tr v-for="b in list?.items" :key="b.name">
          <td class="nowrap">{{ new Date(b.created_at).toLocaleString("ru-RU") }}</td>
          <td>{{ b.kind === "auto" ? "Автоматическая" : "Ручная" }}</td>
          <td class="nowrap">{{ size(b.size) }}</td>
          <td class="mono small">{{ b.name }}</td>
          <td class="nowrap">
            <a :title="`Скачать архив ${b.name} на компьютер`" class="mini btn" :href="`/api/backups/${b.name}`" download :aria-label="`Скачать ${b.name}`">Скачать</a>
            <button :title="`Проверить целостность архива ${b.name}`" class="mini" :disabled="busy" :aria-label="`Проверить ${b.name}`" @click="verify(b.name)">Проверить</button>
            <button :title="`Подготовить восстановление станции из архива ${b.name}; сначала покажем, что будет заменено`" class="mini" :disabled="busy || !canUse" :aria-label="`Восстановить ${b.name}`" @click="stageRestore(b.name)">Восстановить</button>
            <button :title="`Удалить архив ${b.name} с узла; восстановить его будет невозможно`" class="mini" :disabled="busy" :aria-label="`Удалить ${b.name}`" @click="remove(b.name)">Удалить</button>
          </td>
        </tr>
        <tr v-if="list && !list.items.length"><td colspan="5" class="muted">Копий пока нет</td></tr>
      </tbody>
    </table>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { upload } from "../api";
import SettingsForm from "../components/SettingsForm.vue";
import { ARCHIVE_FIELDS, ARCHIVE_LEAD, BACKUP_FIELDS, BACKUP_LEAD } from "../settingsFields";
import { can } from "../session";
import { ACTION_TITLES, useSystem } from "../system";
import { api, type ArchiveState, type BackupList } from "../api";

const canSettings = can("settings.edit");
const list = ref<BackupList | null>(null);
const arc = ref<ArchiveState | null>(null);
const error = ref(""); const notice = ref(""); const busy = ref(false);
const size = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} МБ` : `${Math.max(1, Math.round(n / 1024))} КБ`);

async function load() {
  list.value = await api<BackupList>("GET", "/api/backups");
  arc.value = await api<ArchiveState>("GET", "/api/archive");
}
const arcPassword = ref("");
const savePassword = () => guard(async () => {
  await api("PUT", "/api/archive/password", { password: arcPassword.value });
  arcPassword.value = ""; notice.value = "Пароль сохранён"; await load();
});
const mountArchive = () => guard(async () => { await api("POST", "/api/archive/mount"); await loadSys(); });
const unmountArchive = () => guard(async () => {
  if (!confirm("Отключить хранилище архива? Копирование остановится, пока оно не будет подключено снова.")) return;
  await api("POST", "/api/archive/unmount"); await loadSys();
});
const testArchive = () => guard(async () => {
  const r = await api<{ ok: boolean; note: string }>("POST", "/api/archive/test");
  if (r.ok) notice.value = r.note; else error.value = r.note;
});
async function guard(fn: () => Promise<void>) {
  busy.value = true; error.value = ""; notice.value = "";
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const create = () => guard(async () => { await api("POST", "/api/backups"); await load(); notice.value = "Копия сделана"; });
const verify = (name: string) => guard(async () => {
  const r = await api<{ version: string; migration: string }>("POST", `/api/backups/${name}/verify`);
  notice.value = `Копия в порядке: версия ${r.version}, миграция ${r.migration}`;
});
const remove = (name: string) => guard(async () => {
  if (!confirm(`Удалить копию ${name}?`)) return;
  await api("DELETE", `/api/backups/${name}`); await load();
});
const { info: sys, offline, load: loadSys } = useSystem();
watch(() => sys.value?.job.state, (st, old) => { if (old === "running" && st !== "running") void load(); });
const takeKey = ref(false);
const keepStation = ref(true);
const confirmOther = ref(false);
const needConfirm = computed(() => {
  const c = sys.value?.staged_restore?.check;
  return !!c && (!c.known || !c.same_station || !c.same_nodes);
});
const canUse = computed(() => !!sys.value?.helper && sys.value.job.state !== "running");
const reload = () => window.location.reload();
const stageRestore = (name: string) => guard(async () => {
  await api("POST", "/api/system/restore/stage", { name });
  await loadSys();
});
const onUpload = (ev: Event) => guard(async () => {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  if (!f) return;
  await upload("/api/system/restore/archive", f);
  input.value = "";
  await loadSys();
});
const dropRestore = () => guard(async () => { await api("DELETE", "/api/system/restore/staged"); await loadSys(); });
const startRestore = () => guard(async () => {
  if (!confirm("Заменить базу станции содержимым копии? Изменения, сделанные после копии, будут потеряны.")) return;
  await api("POST", "/api/system/restore/start", {
    restore_key: takeKey.value, keep_station: keepStation.value, confirm_other: confirmOther.value,
  });
  confirmOther.value = false;
  await loadSys();
});
onMounted(() => { guard(load); loadSys(); });
</script>

<style scoped>
.err { color: #a01818; }
.chk { display: flex; gap: 8px; align-items: center; font-size: 14px; }
.upl { cursor: pointer; display: inline-flex; align-items: center; }
</style>
