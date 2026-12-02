<template>
  <header class="head">
    <div>
      <h1>События</h1>
      <div class="muted sub">Предупреждения станции в одном месте: узлы, копии, линии, антифрод, блокировки входа</div>
    </div>
  </header>
  <SectionSettings section="events" title="Контроль и уведомления" />
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="notice" role="status" class="ok-note">{{ notice }}</div>

  <div class="tabs" role="tablist">
    <button :title="{events:'Лента предупреждений станции: открытые и закрытые события',channels:'Куда рассылать события: почта и webhook',hooks:'Отправка событий звонков (начало, ответ, конец) во внешние системы',monitoring:'Выгрузка состояния станции для Prometheus и Zabbix'}[t.id]" v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.title }}</button>
  </div>

  <template v-if="tab === 'events'">
    <div class="bar">
      <label>Показать
        <select title="Какие события показывать в списке: открытые, закрытые или все" v-model="status" @change="load">
          <option value="open">Открытые</option><option value="resolved">Закрытые</option><option value="all">Все</option>
        </select>
      </label>
      <label>Уровень
        <select title="Показывать только события выбранной важности" v-model="level" @change="load">
          <option value="">Любой</option><option value="error">Ошибки</option>
          <option value="warning">Предупреждения</option><option value="info">Сведения</option>
        </select>
      </label>
    </div>
    <section class="card scroll">
      <table>
        <thead><tr><th>Когда</th><th>Уровень</th><th>Что случилось</th><th>Повторов</th><th></th></tr></thead>
        <tbody>
          <tr v-for="e in list?.items" :key="e.id" :class="{ dim: e.resolved || e.acknowledged }">
            <td class="nowrap">{{ fmt(e.last_at) }}</td>
            <td><span :class="['pill', e.level]">{{ LEVEL[e.level] }}</span></td>
            <td>{{ e.title }}<div class="muted small">{{ SOURCE[e.source] ?? e.source }}<span v-if="e.node"> · узел {{ e.node }}</span></div></td>
            <td>{{ e.count }}</td>
            <td class="nowrap">
              <button :title="`Отметить, что вы видели событие: оно перестанет считаться новым и не будет рассылаться`" v-if="!e.acknowledged && !e.resolved" class="mini" :aria-label="`Подтвердить: ${e.title}`" @click="act(e.id, 'ack')">Подтвердить</button>
              <button :title="`Закрыть событие; повторные проверки той же проблемы не покажут его снова до восстановления`" v-if="!e.resolved" class="mini" :aria-label="`Закрыть: ${e.title}`" @click="act(e.id, 'resolve')">Закрыть</button>
              <span v-if="e.resolved" class="muted small">закрыто</span>
            </td>
          </tr>
          <tr v-if="list && !list.items.length"><td colspan="5" class="muted">Событий нет</td></tr>
        </tbody>
      </table>
    </section>
    <p class="muted small">Событие закрывается само, когда причина пропала (линия снова отвечает, копия сделана). «Закрыть» — скрыть текущую проблему до восстановления; если после восстановления она возникнет заново, появится новое событие. Отдельные новые происшествия показываются независимо от закрытых. «Подтвердить» — отметить, что вы его видели: оно перестаёт считаться новым и не рассылается.</p>
  </template>

  <template v-else-if="tab === 'channels'">
    <div class="bar spread">
      <span class="muted small">Куда рассылать события: почта, сообщения, webhook.</span>
      <button title="Создать новый канал рассылки событий" class="primary" @click="add">Добавить канал</button>
    </div>
    <section class="card scroll">
      <table>
        <thead><tr><th>Канал</th><th>Тип</th><th>С уровня</th><th>Состояние</th><th></th></tr></thead>
        <tbody>
          <tr v-for="c in channels" :key="c.id">
            <td>{{ c.name }}<div class="muted small mono">{{ c.kind === "email" ? (c.config.to as string[]).join(", ") : c.config.url }}</div></td>
            <td>{{ c.kind === "email" ? "Почта" : "Webhook" }}</td>
            <td>{{ LEVEL[c.min_level] }}</td>
            <td>{{ c.enabled ? "включён" : "выключен" }}
              <div v-if="c.last_error" class="muted small err">{{ c.last_error }}</div>
              <div v-else-if="c.last_ok_at" class="muted small">последняя отправка {{ fmt(c.last_ok_at) }}</div></td>
            <td class="nowrap">
              <button title="Отправить тестовое сообщение в канал и проверить, что оно доходит" class="mini" :disabled="busy" :aria-label="`Проверить канал ${c.name}`" @click="test(c)">Проверить</button>
              <button title="Открыть форму изменения настроек канала" class="mini" :aria-label="`Изменить канал ${c.name}`" @click="edit(c)">Изменить</button>
              <button title="Удалить канал: события перестанут рассылаться через него" class="mini" :aria-label="`Удалить канал ${c.name}`" @click="remove(c)">Удалить</button>
            </td>
          </tr>
          <tr v-if="!channels.length"><td colspan="5" class="muted">Каналов нет: события видны только здесь</td></tr>
        </tbody>
      </table>
    </section>

    <section v-if="form" class="card pad">
      <h2>{{ form.id ? "Изменить канал" : "Новый канал" }}</h2>
      <form class="form" @submit.prevent="save">
        <label class="field">Название<input title="Понятное имя канала, до 128 знаков, например «Почта дежурных»" v-model="form.name" required maxlength="128" /></label>
        <label class="field">Тип
          <select title="Способ доставки событий; у созданного канала тип не меняется" v-model="form.kind" :disabled="!!form.id"><option value="email">Почта (почтовый сервер сети)</option><option value="webhook">Webhook (адрес в сети)</option></select>
        </label>
        <label class="field">Присылать, начиная с уровня
          <select title="Минимальная важность события для рассылки: более важные тоже придут" v-model="form.min_level"><option value="error">Ошибки</option><option value="warning">Предупреждения</option><option value="info">Сведения</option></select>
        </label>
        <template v-if="form.kind === 'email'">
          <label class="field">Почтовый сервер<input title="Имя или IP-адрес почтового сервера сети, например 10.0.0.5" v-model="form.host" class="mono" required /></label>
          <label class="field">Порт<input title="Порт SMTP от 1 до 65535, обычно 25, 465 или 587" v-model.number="form.port" type="number" min="1" max="65535" /></label>
          <label class="field">Защита соединения
            <select title="Шифрование соединения с почтовым сервером; должно совпадать с портом сервера" v-model="form.security"><option value="none">Нет</option><option value="starttls">STARTTLS</option><option value="ssl">SSL/TLS</option></select>
          </label>
          <label class="field">Адрес отправителя<input title="Адрес, от имени которого уходят письма, например pbx@example.local" v-model="form.from" type="email" required /></label>
          <label class="field">Получатели через запятую<input title="Адреса получателей через запятую, например a@example.local, b@example.local" v-model="form.to" required /></label>
          <label class="field">Логин (если сервер требует)<input title="Логин для входа на почтовый сервер; оставьте пустым, если вход не нужен" v-model="form.username" autocomplete="off" /></label>
          <label class="field">Пароль<input title="Пароль почтового сервера; пустое поле оставляет сохранённый пароль без изменений" v-model="form.secret" type="password" autocomplete="new-password" :placeholder="form.has_secret ? 'не менять' : ''" /></label>
        </template>
        <template v-else>
          <label class="field">Адрес<input title="Адрес в сети, на который станция отправляет события методом POST" v-model="form.url" class="mono" placeholder="http://10.0.0.5:8080/hook" required /></label>
          <label class="field">Ключ доступа (Bearer, необязательно)<input title="Ключ в заголовке Bearer; пустое поле оставляет сохранённый ключ без изменений" v-model="form.secret" type="password" autocomplete="new-password" :placeholder="form.has_secret ? 'не менять' : ''" /></label>
        </template>
        <label class="check"><input title="Выключенный канал сохраняется, но события через него не рассылаются" v-model="form.enabled" type="checkbox" /> Канал включён</label>
        <div v-if="form.has_secret" class="muted small"><label><input title="При сохранении сохранённый пароль или ключ будет стёрт без возможности восстановления" v-model="form.clear" type="checkbox" /> Удалить сохранённый пароль или ключ</label></div>
        <div class="row">
          <button title="Закрыть окно без сохранения изменений" type="button" @click="form = null">Отмена</button>
          <button title="Сохранить канал уведомлений" class="primary" :disabled="busy">Сохранить</button>
        </div>
      </form>
    </section>
  </template>
  <CallWebhooksTab v-else-if="tab === 'hooks'" />
  <MonitoringTab v-else-if="tab === 'monitoring'" />

</template>

<script setup lang="ts">
import SectionSettings from "../components/SectionSettings.vue";
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { api, type ChannelItem, type EventList } from "../api";
import { can } from "../session";
import CallWebhooksTab from "./CallWebhooksTab.vue";
import MonitoringTab from "./MonitoringTab.vue";

const LEVEL: Record<string, string> = { error: "Ошибка", warning: "Предупреждение", info: "Сведения" };
const SOURCE: Record<string, string> = {
  ha: "Узлы", backups: "Копии", recordings: "Записи", trunks: "Линии", antifraud: "Антифрод", auth: "Вход",
};
const all = [
  { id: "events", title: "События", perm: "audit.view" },
  { id: "channels", title: "Каналы уведомлений", perm: "settings.edit" },
  { id: "hooks", title: "Webhook звонков", perm: "settings.edit" },
  { id: "monitoring", title: "Мониторинг", perm: "settings.edit" },
];
const tabs = computed(() => all.filter((t) => can(t.perm)));
const tab = ref(can("audit.view") ? "events" : "channels");
const list = ref<EventList | null>(null);
const channels = ref<ChannelItem[]>([]);
const status = ref("open"); const level = ref("");
const error = ref(""); const notice = ref(""); const busy = ref(false);
const form = ref<any>(null);
const fmt = (s: string) => new Date(s).toLocaleString("ru-RU");

async function guard(fn: () => Promise<void>) {
  busy.value = true; error.value = ""; notice.value = "";
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
async function load() {
  const q = new URLSearchParams({ status: status.value, limit: "200" });
  if (level.value) q.set("level", level.value);
  list.value = await api<EventList>("GET", `/api/events?${q}`);
}
async function loadChannels() { channels.value = (await api<{ items: ChannelItem[] }>("GET", "/api/notification-channels")).items; }
const act = (id: number, what: "ack" | "resolve") => guard(async () => { await api("POST", `/api/events/${id}/${what}`); await load(); });

function add() {
  form.value = { id: 0, name: "", kind: "email", min_level: "warning", enabled: true, host: "", port: 25, security: "none",
    from: "", to: "", username: "", url: "", secret: "", has_secret: false, clear: false };
}
function edit(c: ChannelItem) {
  const g = c.config as Record<string, any>;
  form.value = { id: c.id, name: c.name, kind: c.kind, min_level: c.min_level, enabled: c.enabled, host: g.host ?? "",
    port: g.port ?? 25, security: g.security ?? "none", from: g.from ?? "", to: (g.to ?? []).join(", "),
    username: g.username ?? "", url: g.url ?? "", secret: "", has_secret: c.has_secret, clear: false };
}
const save = () => guard(async () => {
  const f = form.value;
  const config = f.kind === "email"
    ? { host: f.host, port: f.port, security: f.security, from: f.from, username: f.username,
        to: String(f.to).split(",").map((x: string) => x.trim()).filter(Boolean) }
    : { url: f.url };
  const body = { name: f.name, kind: f.kind, enabled: f.enabled, min_level: f.min_level, config,
    secret: f.clear ? "" : f.secret ? f.secret : null };
  if (f.id) await api("PUT", `/api/notification-channels/${f.id}`, body);
  else await api("POST", "/api/notification-channels", body);
  form.value = null; await loadChannels(); notice.value = "Канал сохранён";
});
const remove = (c: ChannelItem) => guard(async () => {
  if (!confirm(`Удалить канал «${c.name}»?`)) return;
  await api("DELETE", `/api/notification-channels/${c.id}`); await loadChannels();
});
const test = (c: ChannelItem) => guard(async () => {
  const r = await api<{ ok: boolean; error: string | null }>("POST", `/api/notification-channels/${c.id}/test`);
  await loadChannels();
  if (r.ok) notice.value = `Канал «${c.name}»: тестовое сообщение отправлено`;
  else error.value = `Канал «${c.name}»: ${r.error}`;
});

let timer: number | undefined;
watch(tab, (t) => { if (t === "channels") guard(loadChannels); else if (t === "events") guard(load); });
onMounted(() => {
  guard(tab.value === "events" ? load : loadChannels);
  timer = window.setInterval(() => { if (tab.value === "events" && !busy.value) load().catch(() => {}); }, 15000);
});
onUnmounted(() => window.clearInterval(timer));
</script>

<style scoped>
.head { display: flex; flex-wrap: wrap; gap: 16px; align-items: center; justify-content: space-between; }
.sub { font-size: 14px; margin-top: 4px; }
.bar { display: flex; flex-wrap: wrap; gap: 16px; align-items: end; }
.bar label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.dim { opacity: 0.6; }
.pill.error { background: #fde7e7; color: #a01818; }
.pill.warning { background: #fff2d6; color: #8a5a00; }
.err { color: #a01818; }
.nowrap { white-space: nowrap; }
</style>
