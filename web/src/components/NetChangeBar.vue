<template>
  <ChangeBar v-slot="{ ch, left }" base="/api/os" label="Подтверждение смены сети"
    confirm-title="Подтвердить новые сетевые настройки и отменить автооткат"
    revert-title="Не ждать таймера и сразу вернуть прежние сетевые настройки">
    <strong>Сеть изменена: {{ ch.new?.address }}/{{ ch.new?.prefix }}, шлюз {{ ch.new?.gateway }}.</strong>
    Если всё работает, подтвердите — иначе через <b class="mono">{{ left }} с</b> прежние настройки вернутся сами.
  </ChangeBar>
</template>

<script setup lang="ts">
import ChangeBar from "./ChangeBar.vue";
</script>
