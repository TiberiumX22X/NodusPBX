<template>
  <div class="jp" role="status" :title="`Ход операции: ${percent}%. Этап: ${stage}`">
    <div class="line"><b>{{ title }}</b><span class="muted">{{ percent }}%</span></div>
    <div class="track" role="progressbar" aria-valuemin="0" aria-valuemax="100" :aria-valuenow="percent" :aria-label="`Ход операции: ${stage}`">
      <div class="bar" :style="{ width: percent + '%' }"></div>
    </div>
    <div class="muted small">{{ stage }}<span v-if="offline"> · портал перезапускается, страница подключится сама</span></div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{ title: string; progress: { percent: number; stage: string } | null; offline?: boolean }>();
const percent = computed(() => Math.max(0, Math.min(100, props.progress?.percent ?? 0)));
const stage = computed(() => props.progress?.stage ?? "Подготовка");
</script>

<style scoped>
.jp { display: flex; flex-direction: column; gap: 8px; }
.line { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; }
.track { height: 12px; border-radius: 6px; background: var(--soft); border: 1px solid var(--border); overflow: hidden; }
.bar { height: 100%; background: var(--primary); transition: width 0.4s ease; }
</style>
