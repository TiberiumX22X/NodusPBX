<template>
  <section v-if="overview" class="card pad" aria-label="Состояние станции">
    <h2>Состояние станции <span class="lv" :style="{ color: levelColor(overview.level) }">· {{ levelTitle(overview.level) }}</span></h2>
    <ul class="grid">
      <li v-for="i in overview.items" :key="i.key">
        <a :href="`#/${i.link}`" class="item" :title="`${i.title}: ${i.text}. Открыть раздел для подробностей`">
          <span class="dot" :style="{ background: levelColor(i.level) }" aria-hidden="true"></span>
          <span class="body"><b>{{ i.title }}</b> <span class="muted small">{{ levelTitle(i.level) }}</span>
            <span class="txt muted">{{ i.text }}</span></span>
        </a>
      </li>
    </ul>
  </section>
</template>

<script setup lang="ts">
import { levelColor, levelTitle, overview } from "../stationStatus";
</script>

<style scoped>
.grid { list-style: none; margin: 12px 0 0; padding: 0; display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 8px 16px; }
.item { display: flex; gap: 10px; align-items: flex-start; text-decoration: none; color: var(--text);
  padding: 8px; border-radius: 8px; min-height: 44px; }
.item:hover { background: var(--soft); }
.dot { flex: none; width: 12px; height: 12px; border-radius: 50%; margin-top: 5px; }
.body { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.txt { font-size: 13px; overflow-wrap: anywhere; }
.lv { font-weight: 600; }
</style>
