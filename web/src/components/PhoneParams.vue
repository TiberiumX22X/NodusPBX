<template>
  <div class="form">
    <p class="muted small">
      Отметьте только параметры, которые хотите переопределить. Снятая отметка
      возвращает наследование. Возможность зависит от шаблона модели.
    </p>
    <div v-for="f in PARAM_FIELDS" :key="f.key" class="setting-line kv">
      <label class="check"
        ><input
          :title="`Задать «${f.label}» вместо унаследованного значения`"
          type="checkbox"
          :checked="has(f.key)"
          @change="toggle(f)"
        />
        {{ f.label }}</label
      >
      <div>
        <select
          v-if="has(f.key) && f.key === 'timezone'"
          title="Пояс телефона, либо автоматическое определение по DHCP"
          :value="modelValue[f.key]"
          :aria-label="f.label"
          @change="set(f.key, ($event.target as HTMLSelectElement).value)"
        >
          <option value="auto">По DHCP</option>
          <option v-for="z in timezones" :key="z.id" :value="z.id">
            {{ z.label }}
          </option>
        </select>
        <select
          v-else-if="has(f.key) && f.kind === 'bool'"
          :title="`Значение параметра «${f.label}»`"
          :aria-label="f.label"
          :value="String(modelValue[f.key])"
          @change="
            set(f.key, ($event.target as HTMLSelectElement).value === 'true')
          "
        >
          <option value="true">Включено</option>
          <option value="false">Выключено</option>
        </select>
        <input
          v-else-if="has(f.key)"
          :title="`Значение параметра «${f.label}»; допустимый формат указан в названии`"
          :aria-label="f.label"
          :type="f.kind === 'number' ? 'number' : 'text'"
          :value="modelValue[f.key]"
          @input="
            set(
              f.key,
              f.kind === 'number'
                ? Number(($event.target as HTMLInputElement).value)
                : ($event.target as HTMLInputElement).value,
            )
          "
        />
        <span v-else class="muted small"
          >Наследуется: {{ inherited?.[f.key] ?? "из модели" }}</span
        >
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { PARAM_FIELDS } from "../phoneWorkspace";
import { NEIGHBORS, RUSSIA } from "../timezones";
const props = defineProps<{
  modelValue: Record<string, unknown>;
  inherited?: Record<string, unknown>;
}>();
const emit = defineEmits<{ "update:modelValue": [Record<string, unknown>] }>();
const timezones = [...RUSSIA, ...NEIGHBORS];
const has = (key: string) => Object.hasOwn(props.modelValue, key);
function set(key: string, value: unknown) {
  emit("update:modelValue", { ...props.modelValue, [key]: value });
}
function toggle(f: (typeof PARAM_FIELDS)[number]) {
  const next = { ...props.modelValue };
  if (has(f.key)) delete next[f.key];
  else
    next[f.key] =
      props.inherited?.[f.key] ??
      (f.key === "timezone"
        ? timezones[0]?.id
        : f.kind === "bool"
          ? false
          : f.kind === "number"
            ? 0
            : "ru");
  emit("update:modelValue", next);
}
</script>
