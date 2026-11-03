<template>
  <div class="brand">
    <img v-if="brand.hasLogo" class="logo" :src="logoUrl()" :height="size" :style="{ maxWidth: size * 3 + 'px' }" alt="" />
    <svg v-else :width="size" :height="size" viewBox="0 0 48 48" fill="none" aria-hidden="true">
      <path d="M24 5 L43 40 H5 Z" stroke="var(--primary)" stroke-width="3.5" stroke-linejoin="round" />
      <circle cx="5" cy="40" r="4.5" fill="var(--primary)" />
      <circle cx="43" cy="40" r="4.5" fill="var(--primary)" />
      <circle cx="24" cy="5" r="4" fill="var(--amber)" />
    </svg>
    <span :class="['name', { long: brand.name !== DEFAULT_NAME && brand.name.length > 14 }]"><template v-if="brand.name === DEFAULT_NAME"><b>Nodus</b>PBX</template><template v-else>{{ brand.name }}</template></span>
  </div>
</template>

<script setup lang="ts">
import { brand, DEFAULT_NAME, logoUrl } from "../branding";

withDefaults(defineProps<{ size?: number }>(), { size: 40 });
</script>

<style scoped>
.brand { display: flex; align-items: center; gap: 10px; }
.brand svg, .logo { flex: none; }  /* значок не сжимается, как и раньше */
.logo { width: auto; object-fit: contain; }
.name { font-size: 24px; font-weight: 400; color: var(--head); white-space: nowrap; }
.name.long { white-space: normal; overflow-wrap: break-word; min-width: 0; }  /* длинное своё название переносится */
.name b { font-weight: 600; }
</style>
