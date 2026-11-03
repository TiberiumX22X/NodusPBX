<template>
  <div class="wrap">
    <section class="card panel box" :class="{ wide }">
      <Brand class="center" />
      <slot />
    </section>
  </div>
</template>

<script setup lang="ts">
import Brand from "./Brand.vue";

defineProps<{ wide?: boolean }>();
</script>

<style scoped>
.wrap { min-height: 100vh; display: flex; align-items: center; justify-content: center; padding: 24px; }
.box { width: 100%; max-width: 400px; padding: 28px; border-radius: 12px; }
.box.wide { max-width: 720px; }
.center { justify-content: center; }
</style>
