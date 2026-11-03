<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card panel wide">
    <div class="muted">
      Сетевая защита пропускает к станции только указанные сети и ограничивает перебор SSH и портала.
      Сначала задайте сети, затем выберите, какой службе какие сети разрешены, и примените правила: у вас будет время проверить, что всё работает, иначе прежние правила вернутся сами.
    </div>
    <div v-if="st && !st.nft" role="note" class="alert">На станции не установлен пакет nftables: правила применить нельзя. Он ставится при обновлении станции (update.sh).</div>
    <div v-if="st && !st.helper" role="note" class="alert">Служба применения не установлена: обновите станцию (update.sh).</div>
    <div v-if="st" class="setting-line">
      <span class="lbl">Состояние<span class="muted hint">Ваш адрес в портале: <span class="mono">{{ st.admin_ip || "—" }}</span></span></span>
      <span class="pill">{{ stateText }}</span>
    </div>
  </section>

  <section class="card scroll">
    <table>
      <thead><tr><th>Название сети</th><th>Адреса (CIDR)</th><th></th></tr></thead>
      <tbody>
        <tr v-for="n in st?.nets ?? []" :key="n.id">
          <td>{{ n.name }}</td>
          <td class="mono">{{ n.cidr }}</td>
          <td class="actions"><button :title="`Убрать сеть «${n.name}» из списка`" class="mini" @click="removeNet(n)">Удалить</button></td>
        </tr>
        <tr v-if="!st?.nets.length"><td colspan="3" class="muted">Сетей пока нет: добавьте вручную или нажмите «Подобрать автоматически»</td></tr>
      </tbody>
    </table>
  </section>

  <section class="card panel wide">
    <form class="setting-line" @submit.prevent="addNet(name, cidr)">
      <span class="lbl">Добавить сеть<span class="muted hint">Адрес или сеть, например 10.1.1.0/24; весь интернет (/0) добавить нельзя</span></span>
      <input title="Название сети, например «Офис»" v-model="name" required maxlength="64" placeholder="Название, например Офис" aria-label="Название сети" />
      <input title="Адрес или сеть в формате CIDR, например 10.1.1.0/24" v-model="cidr" class="mono" required placeholder="Адрес, например 10.1.1.0/24" aria-label="Адреса сети" />
      <button title="Добавить сеть в список" class="primary">Добавить</button>
    </form>
    <div class="setting-line">
      <span class="lbl">Подобрать автоматически<span class="muted hint">Станция добавит сети своих интерфейсов и ваш компьютер и откроет им все службы</span></span>
      <button title="Добавить сети станции и ваш адрес и открыть им все службы" :disabled="busy" @click="auto">Подобрать автоматически</button>
    </div>
  </section>

  <section v-if="sugg.length" class="card scroll">
    <div class="pad muted small">Станция нашла эти сети среди телефонов, транков, узлов и настроек; добавьте нужные.</div>
    <table>
      <thead><tr><th>Название</th><th>Адреса (CIDR)</th><th>Откуда</th><th></th></tr></thead>
      <tbody>
        <tr v-for="s in sugg" :key="s.cidr">
          <td>{{ s.name }}</td>
          <td class="mono">{{ s.cidr }}</td>
          <td>{{ s.source }}</td>
          <td class="actions"><button :title="`Добавить сеть ${s.cidr} в список`" class="mini" @click="addNet(s.name, s.cidr)">Добавить</button></td>
        </tr>
      </tbody>
    </table>
  </section>

  <section class="card scroll">
    <table>
      <thead><tr><th>Служба</th><th>Порты</th><th>Кому открыта</th><th>Сети</th></tr></thead>
      <tbody>
        <tr v-for="s in st?.services ?? []" :key="s.key">
          <td>{{ s.title }}</td>
          <td class="mono small">{{ s.ports }}</td>
          <td>
            <select :title="`Кому разрешено подключаться к службе «${s.title}»`" v-model="s.mode" :aria-label="`Режим: ${s.title}`" @change="saveServices">
              <option value="all">Всем</option>
              <option value="nets">Только выбранным сетям</option>
              <option value="closed">Никому</option>
            </select>
          </td>
          <td>
            <label v-for="n in st?.nets ?? []" :key="n.id" class="netpick" :title="`Разрешить службе «${s.title}» подключения из сети «${n.name}»`">
              <input type="checkbox" :title="`Разрешить службе «${s.title}» подключения из сети «${n.name}»`" :disabled="s.mode !== 'nets'" :checked="s.nets.includes(n.id)" :aria-label="`${s.title}: ${n.name}`" @change="toggle(s, n.id)" />
              {{ n.name }}
            </label>
            <span v-if="s.mode === 'nets' && !st?.nets.length" class="muted">Нет сетей</span>
          </td>
        </tr>
      </tbody>
    </table>
  </section>

  <section class="card panel wide">
    <div v-if="prev">
      <div v-if="prev.errors.length" role="alert" class="alert">
        <div v-for="e in prev.errors" :key="e">{{ e }}</div>
      </div>
      <div v-for="w in prev.warnings" :key="w" role="note" class="muted">{{ w }}</div>
      <ul class="plain">
        <li v-for="l in prev.summary" :key="l">{{ l }}</li>
      </ul>
    </div>
    <div class="actions-row">
      <button title="Показать, что получится после применения, и проверить, что вы не потеряете доступ" :disabled="busy" @click="preview">Предпросмотр</button>
      <button title="Применить правила; если не подтвердить вовремя, прежние вернутся сами" class="primary" :disabled="busy || !canApply" @click="apply">Применить с автооткатом</button>
      <button title="Снять правила сетевой защиты: станция снова примет подключения от всех" :disabled="busy || !st?.enabled" @click="disable">Выключить защиту</button>
    </div>
  </section>

  <SettingsForm v-if="can('settings.edit')" :fields="FIREWALL_FIELDS" :lead="FIREWALL_LEAD" save-title="Сохранить настройки сетевой защиты" @saved="load" />
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { api } from "../api";
import { can } from "../session";
import SettingsForm from "../components/SettingsForm.vue";
import { FIREWALL_FIELDS, FIREWALL_LEAD } from "../settingsFields";

interface Net { id: number; name: string; cidr: string }
interface Svc { key: string; title: string; mode: string; nets: number[]; ports: string }
interface State { enabled: boolean; nft: boolean; helper: boolean; change: { state?: string } | null; nets: Net[]; services: Svc[]; admin_ip: string | null }
interface Sugg { name: string; cidr: string; source: string }
interface Prev { summary: string[]; warnings: string[]; errors: string[] }

const st = ref<State | null>(null);
const sugg = ref<Sugg[]>([]);
const prev = ref<Prev | null>(null);
const error = ref("");
const busy = ref(false);
const name = ref("");
const cidr = ref("");

const stateText = computed(() => {
  if (!st.value) return "…";
  if (st.value.change?.state === "pending") return "Ожидает подтверждения";
  return st.value.enabled ? "Включена" : "Выключена";
});
const canApply = computed(() => !!st.value?.nft && !!st.value?.helper && st.value?.change?.state !== "pending");

async function run(fn: () => Promise<unknown>) {
  error.value = ""; busy.value = true;
  try { await fn(); } catch (e) { error.value = (e as Error).message; } finally { busy.value = false; }
}
async function load() {
  try {
    st.value = await api<State>("GET", "/api/firewall");
    sugg.value = await api<Sugg[]>("GET", "/api/firewall/suggestions");
  } catch (e) { error.value = (e as Error).message; }
}
async function addNet(n: string, c: string) {
  await run(async () => {
    await api("POST", "/api/firewall/nets", { name: n, cidr: c });
    name.value = ""; cidr.value = "";
  });
  await load();
}
async function removeNet(n: Net) {
  await run(() => api("DELETE", `/api/firewall/nets/${n.id}`));
  await load();
}
function payload() {
  const out: Record<string, { mode: string; nets: number[] }> = {};
  for (const s of st.value?.services ?? []) out[s.key] = { mode: s.mode, nets: s.mode === "nets" ? s.nets : [] };
  return out;
}
async function saveServices() {
  await run(() => api("PUT", "/api/firewall/services", { services: payload() }));
  await load();
}
function toggle(s: Svc, id: number) {
  s.nets = s.nets.includes(id) ? s.nets.filter((x) => x !== id) : [...s.nets, id];
  void saveServices();
}
async function auto() {
  await run(() => api("POST", "/api/firewall/auto"));
  await load();
  await preview();
}
async function preview() {
  await run(async () => { prev.value = await api<Prev>("POST", "/api/firewall/preview"); });
}
async function apply() {
  await run(() => api("POST", "/api/firewall/apply"));
  await load();
}
async function disable() {
  if (!window.confirm("Выключить сетевую защиту? Станция снова примет подключения от всех адресов.")) return;
  await run(() => api("POST", "/api/firewall/disable"));
  await load();
}
const reload = () => { void load(); };
onMounted(() => { void load(); window.addEventListener("nodus-fw-changed", reload); });
onBeforeUnmount(() => window.removeEventListener("nodus-fw-changed", reload));
</script>

<style scoped>
.wide { max-width: none; }
.netpick { display: inline-flex; gap: 4px; align-items: center; margin-right: 12px; white-space: nowrap; }
.actions-row { display: flex; flex-wrap: wrap; gap: 8px; }
.plain { margin: 8px 0; padding-left: 20px; }
</style>
