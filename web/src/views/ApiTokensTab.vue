<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="fresh" role="status" class="ok-note panel-w">
    <b>Токен «{{ fresh.name }}» создан.</b> Скопируйте его сейчас: потом он не показывается.
    <div class="mono tok" tabindex="0" aria-label="Новый токен">{{ fresh.token }}</div>
    <div class="bar"><button title="Копирует токен в буфер обмена" class="mini" @click="copy">Скопировать</button>
    <button title="Прячет токен с экрана; повторно показать его нельзя" class="mini" @click="fresh = null">Скрыть</button></div>
  </div>
  <p class="muted small panel-w">Токены нужны внешним системам (CRM, отчёты). Передаётся в заголовке <span class="mono">Authorization: Bearer …</span>. Права токена не шире ваших и только из безопасного набора; управлять пользователями и настройками токеном нельзя.</p>

  <section class="card scroll">
    <table>
      <thead><tr><th>Название</th><th>Права</th><th>Сети</th><th>Срок</th><th>Последнее использование</th><th></th></tr></thead>
      <tbody>
        <tr v-for="t in items" :key="t.id" :class="{ dim: t.revoked || t.expired }">
          <td>{{ t.name }}<div class="muted small mono">{{ t.prefix }}…</div></td>
          <td class="small">{{ t.permissions.map((p) => PERM[p] ?? p).join(", ") }}</td>
          <td class="mono small">{{ t.networks.length ? t.networks.join(", ") : "любые" }}</td>
          <td class="small">{{ t.revoked ? "отозван" : t.expired ? "истёк" : t.expires_at ? "до " + fmt(t.expires_at) : "бессрочный" }}</td>
          <td class="small">{{ t.last_used_at ? `${fmt(t.last_used_at)}, ${t.last_used_ip}` : "не использовался" }}</td>
          <td><button :title="`Отозвать токен «${t.name}»: внешняя система сразу потеряет доступ, отменить нельзя`" v-if="!t.revoked" class="mini" :aria-label="`Отозвать токен ${t.name}`" @click="revoke(t)">Отозвать</button></td>
        </tr>
        <tr v-if="!items.length"><td colspan="6" class="muted">Токенов нет</td></tr>
      </tbody>
    </table>
  </section>

  <section class="card panel">
    <h2>Новый токен</h2>
    <form class="form" @submit.prevent="create">
      <label class="field">Название (кто пользуется)<input title="Имя системы или человека, который будет пользоваться токеном, например CRM" v-model="form.name" required maxlength="128" /></label>
      <fieldset class="grp"><legend>Права</legend>
        <div class="checks"><label v-for="p in allowed" :key="p" class="check"><input :title="`Выдать токену право «${PERM[p] ?? p}»`" v-model="form.permissions" type="checkbox" :value="p" /> {{ PERM[p] ?? p }}</label></div>
      </fieldset>
      <label class="field">Разрешённые сети через запятую (пусто — любые)
        <input title="Адреса или сети CIDR через запятую, с которых токен работает" v-model="form.networks" class="mono" placeholder="10.0.0.0/24, 192.168.1.5" /></label>
      <label class="field">Срок действия, суток (пусто — бессрочный)
        <input title="Через сколько суток токен перестанет работать, от 1 до 3650" v-model.number="form.days" type="number" min="1" max="3650" /></label>
      <div class="row"><button title="Создаёт токен и один раз показывает его значение" class="primary" :disabled="busy || !form.permissions.length">Выпустить токен</button></div>
    </form>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api, type TokenItem } from "../api";

const PERM: Record<string, string> = {
  "reports.view": "Отчёты и журнал звонков", "recordings.listen": "Записи разговоров",
  "antifraud.view": "Антифрод (просмотр)", "paging.send": "Оповещение",
  "health.view": "Состояние станции (для Zabbix)",
};
const items = ref<TokenItem[]>([]); const allowed = ref<string[]>([]);
const fresh = ref<(TokenItem & { token: string }) | null>(null);
const error = ref(""); const busy = ref(false);
const form = reactive<{ name: string; permissions: string[]; networks: string; days: number | null }>(
  { name: "", permissions: [], networks: "", days: null });
const fmt = (s: string) => new Date(s).toLocaleString("ru-RU");

async function load() {
  const r = await api<{ items: TokenItem[]; allowed_permissions: string[] }>("GET", "/api/api-tokens");
  items.value = r.items; allowed.value = r.allowed_permissions;
}
async function guard(fn: () => Promise<void>) {
  busy.value = true; error.value = "";
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
const create = () => guard(async () => {
  fresh.value = await api("POST", "/api/api-tokens", {
    name: form.name, permissions: form.permissions, days: form.days || null,
    networks: form.networks.split(",").map((x) => x.trim()).filter(Boolean),
  });
  form.name = ""; form.permissions = []; form.networks = ""; form.days = null;
  await load();
});
const revoke = (t: TokenItem) => guard(async () => {
  if (!confirm(`Отозвать токен «${t.name}»? Внешняя система потеряет доступ.`)) return;
  await api("DELETE", `/api/api-tokens/${t.id}`); await load();
});
const copy = () => navigator.clipboard?.writeText(fresh.value?.token ?? "").catch(() => {});
onMounted(() => guard(load));
</script>

<style scoped>
.tok { padding: 8px; margin: 8px 0; background: var(--surface); border: 1px solid var(--border); border-radius: 6px; word-break: break-all; user-select: all; }
.panel-w { max-width: 720px; }
.dim { opacity: 0.6; }
</style>
