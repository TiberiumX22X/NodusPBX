<template>
  <dialog ref="dlg" class="dlg wide" @close="stop">
    <div class="form">
      <h2>Поиск телефонов в сети</h2>
      <p class="muted small">
        Станция проверяет адреса подсети и по веб-странице и MAC определяет производителя и модель. Телефоны должны
        быть в той же сети, что и станция: за маршрутизатором MAC не виден.
      </p>
      <form class="row" @submit.prevent="start">
        <label class="field">Подсеть
          <input title="Подсеть для поиска, например 192.168.1.0/24; только частные адреса, не шире /21" v-model="cidr" class="mono" required aria-label="Подсеть" />
        </label>
        <button title="Начать поиск телефонов в этой подсети" class="primary" :disabled="running">Найти</button>
      </form>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="state !== 'none'" class="small" role="status">
        <template v-if="running">Проверено {{ done }} из {{ total }}…</template>
        <template v-else>Найдено узлов: {{ rows.length }}, телефонов: {{ phones.length }}.</template>
      </p>
      <label v-if="rows.length" class="inl">
        <input title="Показать вместе с телефонами и остальные устройства сети: принтеры, компьютеры" v-model="showAll" type="checkbox" aria-label="Показать все узлы" /> показать все узлы
      </label>
      <div class="scroll">
        <table v-if="shown.length">
          <thead>
            <tr>
              <th><input title="Отметить или снять отметку со всех телефонов, которые можно добавить" type="checkbox" aria-label="Выбрать все" :checked="allChecked" @change="toggleAll" /></th>
              <th>Адрес</th><th>MAC</th><th>Производитель</th><th>Модель</th><th>Состояние</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="r in shown" :key="r.ip">
              <td><input :title="`Добавить ${r.ip} в реестр устройств`" type="checkbox" :aria-label="`Выбрать ${r.ip}`" :disabled="!addable(r)" :checked="picked.includes(r.ip)" @change="pick(r.ip)" /></td>
              <td><PhoneIp :value="r.ip" /></td>
              <td class="mono small">{{ r.mac ?? "—" }}</td>
              <td>{{ r.vendor || "—" }}</td>
              <td>
                <select v-if="addable(r)" :title="`Модель телефона для ${r.ip} в реестре`" v-model.number="modelOf[r.ip]" :aria-label="`Модель для ${r.ip}`">
                  <option :value="0">выберите модель</option>
                  <option v-for="m in models" :key="m.id" :value="m.id">{{ m.name }}</option>
                </select>
                <span v-else>{{ r.model || "—" }}</span>
              </td>
              <td>
                <span v-if="r.registered">В реестре{{ r.number ? `, номер ${r.number}` : ", не назначен" }}</span>
                <span v-else-if="!r.mac" class="muted">нет MAC</span>
                <span v-else-if="!r.is_phone" class="muted">не телефон</span>
                <span v-else>новый</span>
              </td>
            </tr>
          </tbody>
        </table>
        <p v-else-if="!running && state !== 'none'" class="muted">Телефонов не найдено</p>
      </div>
      <div class="row">
        <button title="Закрыть окно поиска" type="button" @click="dlg?.close()">Закрыть</button>
        <button title="Добавить отмеченные телефоны в реестр устройств; номера назначаются позже" class="primary" :disabled="!picked.length" @click="addPicked">Добавить в реестр ({{ picked.length }})</button>
      </div>
    </div>
  </dialog>
</template>

<script setup lang="ts">
import PhoneIp from "./PhoneIp.vue";
import { computed, onBeforeUnmount, reactive, ref } from "vue";
import { api, type PhoneModelRow } from "../api";

interface Row {
  ip: string; mac: string | null; vendor: string; model: string; is_phone: boolean; web: boolean;
  registered: boolean; number: string | null; model_id: number | null;
}
interface Scan { state: string; error?: string; done?: number; total?: number; rows: Row[] }

defineProps<{ models: PhoneModelRow[] }>();
const emit = defineEmits<{ added: [count: number] }>();

const dlg = ref<HTMLDialogElement | null>(null);
const cidr = ref("");
const error = ref("");
const state = ref("none");
const done = ref(0);
const total = ref(0);
const rows = ref<Row[]>([]);
const showAll = ref(false);
const picked = ref<string[]>([]);
const modelOf = reactive<Record<string, number>>({});
let timer: ReturnType<typeof setInterval> | null = null;

const running = computed(() => state.value === "running");
const phones = computed(() => rows.value.filter((r) => r.is_phone));
const shown = computed(() => (showAll.value ? rows.value : phones.value));
const addable = (r: Row) => !!r.mac && r.is_phone && !r.registered;
const allChecked = computed(() => {
  const a = shown.value.filter(addable);
  return a.length > 0 && a.every((r) => picked.value.includes(r.ip));
});

function toggleAll() {
  picked.value = allChecked.value ? [] : shown.value.filter(addable).map((r) => r.ip);
}
function pick(ip: string) {
  picked.value = picked.value.includes(ip) ? picked.value.filter((x) => x !== ip) : [...picked.value, ip];
}
function stop() {
  if (timer) clearInterval(timer);
  timer = null;
}
onBeforeUnmount(stop);

async function poll() {
  try {
    const s = await api<Scan>("GET", "/api/network-scan");
    state.value = s.state;
    done.value = s.done ?? 0;
    total.value = s.total ?? 0;
    rows.value = s.rows;
    for (const r of s.rows) if (!(r.ip in modelOf)) modelOf[r.ip] = r.model_id ?? 0;
    if (s.state === "error") error.value = s.error || "Поиск не удался";
    if (s.state !== "running") stop();
  } catch (e) {
    error.value = (e as Error).message;
    stop();
  }
}

async function start() {
  error.value = "";
  picked.value = [];
  try {
    await api("POST", "/api/network-scan", { cidr: cidr.value });
    state.value = "running";
    done.value = 0;
    rows.value = [];
    stop();
    timer = setInterval(poll, 1500);
    await poll();
  } catch (e) {
    error.value = (e as Error).message;
  }
}

async function addPicked() {
  error.value = "";
  let count = 0;
  for (const ip of picked.value) {
    const r = rows.value.find((x) => x.ip === ip);
    if (!r?.mac) continue;
    if (!modelOf[ip]) {
      error.value = `Выберите модель для ${ip}`;
      break;
    }
    try {
      await api("POST", "/api/devices", { mac: r.mac, model_id: modelOf[ip], note: `Найден поиском в сети, ${ip}` });
      count++;
    } catch (e) {
      error.value = `${ip}: ${(e as Error).message}`;
      break;
    }
  }
  picked.value = [];
  if (count) emit("added", count);
  await poll();
}

async function open() {
  error.value = "";
  state.value = "none";
  rows.value = [];
  picked.value = [];
  dlg.value?.showModal();
  try {
    if (!cidr.value) cidr.value = (await api<{ cidr: string }>("GET", "/api/network-scan/suggest")).cidr;
    await poll();
    if (state.value === "running") timer = setInterval(poll, 1500);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
defineExpose({ open });
</script>
