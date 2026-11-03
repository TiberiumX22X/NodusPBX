<template>
  <a v-if="overview" class="light" href="#/events" :title="`Состояние станции: ${levelTitle(overview.level)}. Нажмите, чтобы открыть события`"
    :aria-label="`Состояние станции: ${levelTitle(overview.level)}`">
    <span class="dot" :style="{ background: levelColor(overview.level) }" aria-hidden="true"></span>
    <span class="t">{{ levelTitle(overview.level) }}</span>
  </a>
</template>

<script setup lang="ts">
import { levelColor, levelTitle, overview } from "../stationStatus";
</script>

<style scoped>
.light { display: inline-flex; align-items: center; gap: 6px; min-height: 32px; padding: 0 8px;
  border-radius: 16px; border: 1px solid var(--border); color: var(--text); text-decoration: none; font-size: 13px; }
.light:hover { background: var(--soft); }
.dot { width: 10px; height: 10px; border-radius: 50%; }
</style>
