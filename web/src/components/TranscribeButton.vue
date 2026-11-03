<template>
  <button v-if="!busy && status === 'queued'" title="Запись стоит в очереди на расшифровку; текст появится в разделе «Расшифровки»" class="mini" disabled>В очереди…</button>
  <button v-else :title="TIPS[status ?? 'none']" class="mini" :disabled="busy" :aria-label="`${LABEL[status ?? 'none']}: запись ${id}`" @click="go">{{ busy ? "…" : LABEL[status ?? "none"] }}</button>
</template>

<script setup lang="ts">
// Кнопка ручной расшифровки одной записи; общая для журнала звонков, записей и расшифровок.
import { ref } from "vue";
import { api } from "../api";

const props = defineProps<{ id: number; status?: string | null }>();
const emit = defineEmits<{ queued: []; failed: [message: string] }>();
const busy = ref(false);

const LABEL: Record<string, string> = { none: "Расшифровать", done: "Расшифровать заново", failed: "Повторить расшифровку", queued: "В очереди…" };
const TIPS: Record<string, string> = {
  none: "Поставить эту запись на расшифровку вручную: станция переведёт разговор в текст, результат появится в разделе «Расшифровки»",
  done: "Расшифровать эту запись ещё раз; прежний текст будет заменён",
  failed: "Прошлая попытка не удалась: поставить запись на расшифровку заново",
  queued: "Запись в очереди",
};

async function go() {
  busy.value = true;
  try {
    await api("POST", `/api/transcripts/${props.id}/transcribe`);
    emit("queued");
  } catch (e) {
    emit("failed", (e as Error).message);
  } finally {
    busy.value = false;
  }
}
</script>
