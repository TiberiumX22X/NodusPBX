<template>
  <div :class="['wb', { alarm: d?.alerts.length }]">
    <header class="top">
      <h1>{{ title }}</h1>
      <div class="clock" aria-live="off">{{ clock }}</div>
      <a title="Вернуться к обычному порталу" class="back" href="#/monitor">Выйти из табло</a>
    </header>
    <div v-if="error" role="alert" class="err">{{ error }}</div>
    <div v-for="a in d?.alerts ?? []" :key="a.id" class="banner" role="alert">
      ТРЕВОГА · {{ a.scenario }} · {{ a.kind_title }} · дозвонились {{ a.answered }} из {{ a.total }}
    </div>
    <section class="nums" aria-label="Сводка">
      <div class="n"><b>{{ d?.summary.calls_now ?? 0 }}</b><span>Разговоров сейчас</span></div>
      <div :class="['n', { warn: (d?.waiting.length ?? 0) > 0 }]"><b>{{ d?.waiting.length ?? 0 }}</b>
        <span>Ждут ответа<template v-if="d?.waiting.length"> · до {{ longest }} с</template></span></div>
      <div class="n"><b>{{ d?.summary.calls_today ?? 0 }}</b><span>Звонков за день</span></div>
      <div class="n"><b>{{ d?.summary.missed_today ?? 0 }}</b><span>Пропущено за день</span></div>
      <div class="n"><b>{{ d?.counts.free ?? 0 }}</b><span>Свободны</span></div>
      <div class="n"><b>{{ d?.counts.offline ?? 0 }}</b><span>Не в сети</span></div>
    </section>
    <section class="grid" aria-label="Добавочные">
      <div v-for="b in d?.board ?? []" :key="b.number" :class="['t', b.state]">
        <div class="tn">{{ b.number }}</div>
        <div class="tname">{{ b.name }}</div>
        <div class="ts">{{ b.state_title }}<template v-if="b.peer"> · {{ b.peer }}</template></div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from "vue";
import { api } from "../api";

interface Board { number: string; name: string; state: string; state_title: string; peer: string }
interface Data {
  summary: { calls_now: number; calls_today: number; missed_today: number };
  counts: Record<string, number>;
  waiting: { caller: string; seconds: number }[];
  board: Board[];
  alerts: { id: number; scenario: string; kind_title: string; answered: number; total: number }[];
}
const d = ref<Data | null>(null);
const error = ref("");
const clock = ref("");
const title = "Телефония · табло";
const longest = computed(() => Math.max(0, ...(d.value?.waiting.map((w) => w.seconds) ?? [0])));
let t1: number | undefined;
let t2: number | undefined;

async function load() {
  try {
    d.value = await api<Data>("GET", "/api/wallboard");
    error.value = "";
  } catch (e) {
    error.value = `Нет связи с порталом: ${(e as Error).message}`;
  }
}
const tick = () => { clock.value = new Date().toLocaleTimeString("ru-RU"); };
onMounted(() => { load(); tick(); t1 = window.setInterval(load, 3000); t2 = window.setInterval(tick, 1000); });
onUnmounted(() => { window.clearInterval(t1); window.clearInterval(t2); });
</script>

<style scoped>
.wb { min-height: 100vh; padding: 24px 32px; background: #0f1b1e; color: #eaf4f5; display: flex; flex-direction: column; gap: 20px; box-sizing: border-box; }
.wb.alarm { background: #3a0f0f; }
.top { display: flex; align-items: center; gap: 24px; }
.top h1 { margin: 0; font-size: 28px; flex: 1; }
.clock { font-size: 40px; font-variant-numeric: tabular-nums; }
.back { color: #9fc3c8; font-size: 14px; }
.err { background: #7a2a1a; padding: 10px 16px; border-radius: 8px; }
.banner { background: #c0392b; color: #fff; font-size: 32px; font-weight: 700; padding: 16px 24px; border-radius: 10px; text-align: center; }
.nums { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; }
.n { background: #17292d; border-radius: 12px; padding: 16px 20px; display: flex; flex-direction: column; gap: 4px; }
.n b { font-size: 64px; line-height: 1; font-variant-numeric: tabular-nums; }
.n span { font-size: 18px; color: #9fc3c8; }
.n.warn { background: #8a5a00; }
.n.warn span { color: #ffe3a3; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); gap: 12px; }
.t { border-radius: 10px; padding: 10px 14px; background: #17292d; border-left: 8px solid #3b5b60; }
.tn { font-size: 26px; font-weight: 700; }
.tname { font-size: 15px; color: #c5dadd; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ts { font-size: 14px; color: #9fc3c8; }
.t.free { border-left-color: #2ecc71; }
.t.ringing { border-left-color: #f1c40f; background: #3a3410; }
.t.talking { border-left-color: #e74c3c; background: #3a1a17; }
.t.calling { border-left-color: #3498db; }
.t.offline { opacity: 0.45; }
</style>
