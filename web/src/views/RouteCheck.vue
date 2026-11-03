<template>
  <section class="card pad">
    <h2>Куда пойдёт исходящий вызов</h2>
    <form class="inline" @submit.prevent="checkOut">
      <label class="field">Кто звонит
        <input title="Внутренний номер, с которого звонят, например 1001" v-model="caller" required class="mono" inputmode="numeric" placeholder="1001" />
      </label>
      <label class="field">Что набрано
        <input title="Номер, который набрал абонент, например 89121234567" v-model="dialled" required class="mono" inputmode="numeric" placeholder="89121234567" />
      </label>
      <button title="Показывает, пройдёт ли вызов, и через какой транк; реальный звонок не совершается" class="primary">Проверить</button>
    </form>
    <div v-if="outError" role="alert" class="alert">{{ outError }}</div>
    <div v-if="out" role="status" class="result">
      <div><b>{{ out.access.allowed ? "Разрешено" : "Запрещено" }}</b> · {{ out.access.reason }}</div>
      <div v-if="out.route">Транк: <b>{{ out.trunk }}</b><span v-if="out.backup_trunk">, резерв: {{ out.backup_trunk }}</span></div>
      <div v-if="out.number">Транк получит номер: <span class="mono">{{ out.number }}</span></div>
      <div v-if="out.note" class="muted">{{ out.note }}</div>
    </div>
  </section>
  <section class="card pad">
    <h2>Кому пойдёт входящий вызов</h2>
    <form class="inline" @submit.prevent="checkIn">
      <label class="field">Набранный номер
        <input title="Номер, на который звонят снаружи, например 83476xxxxx" v-model="number" required class="mono" inputmode="numeric" placeholder="83476xxxxx" />
      </label>
      <label class="field">Транк
        <select title="Транк, по которому пришёл вызов; «Любой» — без привязки" v-model.number="trunkId">
          <option :value="0">Любой</option>
          <option v-for="t in trunks" :key="t.id" :value="t.id">{{ t.name }}</option>
        </select>
      </label>
      <button title="Показывает, на какой пункт назначения попадёт вызов; реальный звонок не совершается" class="primary">Проверить</button>
    </form>
    <div v-if="inError" role="alert" class="alert">{{ inError }}</div>
    <div v-if="inn" role="status" class="result">
      <div v-if="inn.matched">Сработало правило <span class="mono">{{ inn.pattern }}</span> → <b>{{ inn.destination }}</b></div>
      <div v-else class="muted">{{ inn.note }}</div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from "vue";
import { api, type CheckResult, type TrunkRow } from "../api";

interface OutResult {
  access: CheckResult; route: { id: number; prefix: string } | null; number: string | null;
  trunk: string | null; backup_trunk: string | null; usable: boolean; note?: string;
}
interface InResult { matched: boolean; pattern?: string; destination?: string; note?: string }

const caller = ref("");
const dialled = ref("");
const out = ref<OutResult | null>(null);
const outError = ref("");
const number = ref("");
const trunkId = ref(0);
const inn = ref<InResult | null>(null);
const inError = ref("");
const trunks = ref<TrunkRow[]>([]);

onMounted(async () => {
  try {
    trunks.value = await api<TrunkRow[]>("GET", "/api/trunks");
  } catch {
    /* список транков необязателен для проверки */
  }
});

async function checkOut() {
  outError.value = "";
  out.value = null;
  try {
    const q = new URLSearchParams({ caller: caller.value.trim(), dialled: dialled.value.trim() });
    out.value = await api<OutResult>("GET", `/api/routes/check-outbound?${q}`);
  } catch (e) {
    outError.value = (e as Error).message;
  }
}
async function checkIn() {
  inError.value = "";
  inn.value = null;
  try {
    const q = new URLSearchParams({ number: number.value.trim() });
    if (trunkId.value) q.set("trunk_id", String(trunkId.value));
    inn.value = await api<InResult>("GET", `/api/routes/check-inbound?${q}`);
  } catch (e) {
    inError.value = (e as Error).message;
  }
}
</script>

<style scoped>
.card.pad { display: flex; flex-direction: column; gap: 12px; }
.inline { display: flex; flex-wrap: wrap; gap: 12px; align-items: flex-end; }
.result { display: flex; flex-direction: column; gap: 4px; padding: 12px; border-radius: 8px; background: var(--soft); }
</style>
