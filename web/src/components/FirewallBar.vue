<template>
  <ChangeBar v-slot="{ left }" base="/api/firewall" label="Подтверждение сетевой защиты" on-changed="nodus-fw-changed"
    confirm-title="Подтвердить правила сетевой защиты и отменить автооткат"
    revert-title="Не ждать таймера и сразу вернуть прежние правила">
    <strong>Правила сетевой защиты применены.</strong>
    Если портал и телефоны работают, подтвердите — иначе через <b class="mono">{{ left }} с</b> прежние правила вернутся сами.
  </ChangeBar>
</template>

<script setup lang="ts">
import ChangeBar from "./ChangeBar.vue";
</script>
