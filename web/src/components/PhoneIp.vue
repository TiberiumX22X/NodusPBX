<template>
  <a v-if="url" :href="url" target="_blank" rel="noopener noreferrer" class="mono phone-ip"
    :title="`Открыть страницу телефона ${host} в новой вкладке (вход по паролю администратора телефона)`">{{ host }}</a>
  <span v-else class="mono">{{ value || "—" }}</span>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { phoneUrl } from "../phoneIp";

const props = defineProps<{ value: string | null | undefined }>();
const url = computed(() => phoneUrl(props.value));
const host = computed(() => (url.value ? new URL(url.value).hostname.replace(/^\[|\]$/g, "") : ""));
</script>

<style scoped>
.phone-ip { white-space: nowrap; }
</style>
