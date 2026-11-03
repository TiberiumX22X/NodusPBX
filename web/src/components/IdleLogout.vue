<template>
  <div v-if="warn" class="idle" role="alertdialog" aria-live="assertive" aria-label="Автовыход">
    <div class="box card panel">
      <p>Вы давно ничего не делали. Сеанс завершится через <b>{{ left }}</b> с.</p>
      <button title="Продолжить работу в портале, сеанс не завершается" class="primary" @click="stay">Остаться</button>
      <button title="Завершить сеанс сейчас" @click="logout">Выйти</button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { logout, session } from "../session";

const WARN_SECONDS = 60;
const warn = ref(false);
const left = ref(WARN_SECONDS);
let last = Date.now();
let timer: number | undefined;
const EVENTS = ["mousemove", "mousedown", "keydown", "scroll", "touchstart", "click"] as const;

function touch() {
  if (!warn.value) last = Date.now(); // во время предупреждения только кнопка «Остаться»
}
function stay() {
  warn.value = false;
  last = Date.now();
}
async function tick() {
  const minutes = session.idleMinutes;
  if (!minutes || session.status !== "ok") {
    warn.value = false;
    return;
  }
  const idle = (Date.now() - last) / 1000;
  const total = minutes * 60;
  if (idle >= total) {
    warn.value = false;
    await logout();
  } else if (idle >= total - WARN_SECONDS) {
    warn.value = true;
    left.value = Math.max(0, Math.ceil(total - idle));
  }
}
onMounted(() => {
  for (const e of EVENTS) window.addEventListener(e, touch, { passive: true });
  timer = window.setInterval(() => void tick(), 1000);
});
onBeforeUnmount(() => {
  for (const e of EVENTS) window.removeEventListener(e, touch);
  window.clearInterval(timer);
});
</script>

<style scoped>
.idle { position: fixed; inset: 0; background: rgba(0, 0, 0, 0.45); display: flex; align-items: center;
  justify-content: center; z-index: 50; }
.box { max-width: 360px; }
.box p { margin: 0; }
</style>
