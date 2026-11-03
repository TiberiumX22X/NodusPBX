<template>
  <section class="card pad section">
    <h2>Проверка набора</h2>
    <div class="muted small">Звонит номер → набирает → результат по профилям, направлениям и исключениям.</div>
    <form class="line end" @submit.prevent="run">
      <label class="field">Звонит номер
        <input title="Номер вызывающего абонента, только цифры, до 32 знаков, например 101" v-model="caller" class="mono" required inputmode="numeric" pattern="[0-9]{1,32}" />
      </label>
      <label class="field">Набирает
        <input title="Набираемый номер, только цифры, до 32 знаков, например 89001234567" v-model="dialled" class="mono" required inputmode="numeric" pattern="[0-9]{1,32}" />
      </label>
      <button title="Проверить, разрешит ли политика такой вызов; реальный звонок не совершается" class="primary">Проверить</button>
    </form>
    <div v-if="error" role="alert" class="alert">{{ error }}</div>
    <div v-if="result" class="result" :class="result.allowed ? 'yes' : 'no'" role="status">
      <strong>{{ result.allowed ? "Разрешено" : "Запрещено" }}</strong>
      <span v-if="result.direction">· направление «{{ result.direction }}»</span>
      <div>{{ result.reason }}</div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { ref } from "vue";
import { api, type CheckResult } from "../api";

const caller = ref("");
const dialled = ref("");
const result = ref<CheckResult | null>(null);
const error = ref("");

async function run() {
  error.value = "";
  result.value = null;
  try {
    const q = new URLSearchParams({ caller: caller.value, dialled: dialled.value });
    result.value = await api<CheckResult>("GET", `/api/dial/check?${q}`);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
</script>

<style scoped>
.result { padding: 12px 16px; border-radius: 8px; border: 1px solid var(--border); }
.result.yes strong { color: var(--ok); }
.result.no strong { color: var(--err); }
</style>
