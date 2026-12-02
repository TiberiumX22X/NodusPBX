<template>
  <dialog ref="dlg" class="dlg kwide" @close="reset">
    <form v-if="device" method="dialog" @submit.prevent="save">
      <h2>Клавиши: {{ device.mac }}<span v-if="device.number"> · {{ device.number }}</span></h2>
      <p class="muted small">
        Клавиши на самом аппарате и на панелях расширения (EXT) настраиваются здесь, каждая в своей зоне. Для Fanvil J6 панель разделена на три страницы по 20 клавиш.
        Меняйте порядок кнопками или перетаскиванием за значок ⠿ — в пустую или на занятую клавишу (тогда они поменяются местами).
      </p>
      <div class="bar left">
        <label class="inl">Панели расширения (EXT)
          <select :title="`Одна панель: ${perModule} клавиш, страниц: ${layout.module_pages ?? 1}`" aria-label="Панели расширения" :value="modules" @change="changeModules">
            <option v-for="n in (layout.max_modules ?? 4) + 1" :key="n" :value="n - 1">{{ n - 1 }}</option>
          </select>
        </label>
        <a :title="`Скачать все клавиши телефона в файле CSV (${filled} шт.)`" class="btn" :href="`/api/devices/${device.id}/keys.csv`" download>Экспорт CSV</a>
        <button title="Загрузить клавиши из файла CSV: сначала покажем, что в нём, потом решите, как применить" type="button" @click="file?.click()">Импорт CSV</button>
        <input title="Выбор файла CSV с клавишами" ref="file" type="file" accept=".csv,text/csv" hidden @change="readFile" />
        <button title="Убрать настройку со всех клавиш; изменения сохранятся только после кнопки «Сохранить»" type="button" :disabled="!filled" @click="clearAll">Очистить все</button>
      </div>
      <div v-if="imp" class="imp-box" role="status">
        <b>В файле: {{ imp.keys.length }} клавиш<span v-if="imp.errors.length">, ошибок: {{ imp.errors.length }}</span>.</b>
        <ul v-if="imp.errors.length" class="errs">
          <li v-for="e in imp.errors.slice(0, 8)" :key="e.line">строка {{ e.line }}: {{ e.error }}</li>
          <li v-if="imp.errors.length > 8">…и ещё {{ imp.errors.length - 8 }}</li>
        </ul>
        <p v-if="imp.modules_needed > modules" class="muted small">Файл рассчитан на панелей расширения: {{ imp.modules_needed }}; они будут подключены.</p>
        <div class="row">
          <button title="Стереть текущие клавиши и поставить вместо них клавиши из файла" type="button" @click="applyFile(true)">Заменить все клавиши</button>
          <button title="Оставить текущие клавиши; клавиши из файла заменят только те, что стоят на тех же местах" type="button" @click="applyFile(false)">Дополнить по местам</button>
          <button title="Не применять файл" type="button" @click="imp = null">Отмена</button>
        </div>
      </div>
      <div v-if="info" class="ok-note" role="status">{{ info }}</div>
      <details v-for="z in zones" :key="z.id" class="zone" open>
        <summary :title="z.module ? 'Клавиши этой панели расширения' : 'Клавиши на корпусе телефона (физические и виртуальные)'">{{ z.title }}<span class="muted small"> · занято {{ used(z) }}</span></summary>
        <div v-for="p in range(z)" :key="p" class="krow" :class="{ empty: isEmpty(slots[p - 1]), over: dragOver === p }"
             @dragover.prevent="dragOver = p" @dragleave="dragOver = 0" @drop.prevent="drop(p)">
          <span :title="`Перетащите на другую клавишу, чтобы переставить настройку с клавиши ${p}`" class="grip" draggable="true" aria-label="Перетащить" @dragstart="drag = p" @dragend="drag = 0; dragOver = 0">⠿</span>
          <span class="kn mono" :title="`Номер клавиши ${p} в настройке телефона`">{{ layout.module_pages === 3 ? `F${p - z.from + 1}` : p }}</span>
          <input :title="`Внутренний номер, за которым следит клавиша ${p}`" v-model="slots[p - 1].number" class="mono" :aria-label="`Номер, клавиша ${p}`" placeholder="Номер" />
          <input :title="`Короткая подпись клавиши ${p} на экране телефона`" v-model="slots[p - 1].label" :aria-label="`Подпись, клавиша ${p}`" placeholder="Подпись" />
          <select title="BLF показывает занятость номера, «Линия» — дополнительная линия" v-model="slots[p - 1].mode" :aria-label="`Тип, клавиша ${p}`">
            <option value="blf">BLF</option>
            <option value="line">Линия</option>
          </select>
          <span class="acts">
            <button :title="`Поднять клавишу ${p} на одно место выше`" type="button" class="mini" :disabled="p <= z.from" aria-label="Выше" @click="slots = swap(slots, p - 1, p - 2)">↑</button>
            <button :title="`Опустить клавишу ${p} на одно место ниже`" type="button" class="mini" :disabled="p >= z.to" aria-label="Ниже" @click="slots = swap(slots, p - 1, p)">↓</button>
            <button :title="`Вставить пустое место перед клавишей ${p}: все следующие сдвинутся вниз`" type="button" class="mini" aria-label="Вставить пустую" @click="gap(p)">＋</button>
            <button :title="`Убрать клавишу ${p} и поднять все следующие на одно место`" type="button" class="mini" aria-label="Убрать со сдвигом" @click="slots = removeShift(slots, p - 1)">−</button>
            <button :title="`Очистить клавишу ${p}, не сдвигая остальные`" type="button" class="mini" :disabled="isEmpty(slots[p - 1])" aria-label="Очистить" @click="slots[p - 1] = emptySlot()">×</button>
          </span>
        </div>
      </details>
      <p v-if="modules" class="muted small">Клавиши панелей расширения сохраняются. В шаблонах Fanvil J6 и Yealink они передаются в конфигурацию; в шаблонах Grandstream пока нет: коды панелей на аппаратах не подтверждены.</p>
      <div v-if="error" role="alert" class="alert">{{ error }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить клавиши; телефон получит их при следующем запросе настройки" class="primary" :disabled="busy">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, ref } from "vue";
import { api, type DeviceRow } from "../api";
import {
  applyImport, emptySlot, fromSlots, insertGap, isEmpty, occupiedBeyond, moduleCapacity, removeShift, resize, swap, toSlots,
  zonesOf, type KeyLayout, type KeyItem, type Slot, type Zone,
} from "../keyGrid";

const emit = defineEmits<{ saved: [] }>();
const dlg = ref<HTMLDialogElement | null>(null);
const file = ref<HTMLInputElement | null>(null);
const device = ref<DeviceRow | null>(null);
const own = ref(0);
const modules = ref(0);
const layout = ref<KeyLayout>({});
const perModule = computed(() => moduleCapacity(layout.value));
const slots = ref<Slot[]>([]);
const error = ref("");
const info = ref("");
const busy = ref(false);
const drag = ref(0);
const dragOver = ref(0);
interface Parsed { keys: KeyItem[]; errors: { line: number; error: string }[]; modules_needed: number }
const imp = ref<Parsed | null>(null);

const zones = computed(() => zonesOf(own.value, modules.value, layout.value));
const filled = computed(() => slots.value.filter((s) => !isEmpty(s)).length);
const range = (z: Zone) => Array.from({ length: Math.max(0, Math.min(z.to, slots.value.length) - z.from + 1) }, (_, i) => z.from + i);
const used = (z: Zone) => range(z).filter((p) => !isEmpty(slots.value[p - 1])).length;

function open(d: DeviceRow, ownKeys: number) {
  device.value = d;
  own.value = ownKeys;
  layout.value = d.key_layout ?? {};
  modules.value = d.modules;
  slots.value = toSlots(d.keys, ownKeys + perModule.value * d.modules);
  error.value = info.value = "";
  imp.value = null;
  dlg.value?.showModal();
}
function reset() {
  error.value = info.value = "";
  imp.value = null;
}
function setModules(n: number) {
  modules.value = n;
  slots.value = resize(slots.value, own.value + perModule.value * n);
}
function changeModules(ev: Event) {
  // Сетку и число панелей меняем вместе, в одном обработчике: иначе страница на миг рисуется
  // с новым числом панелей, но со старой сеткой клавиш.
  const sel = ev.target as HTMLSelectElement;
  const n = Number(sel.value);
  if (occupiedBeyond(slots.value, own.value + perModule.value * n)) {
    error.value = "На убираемых панелях есть настроенные клавиши: сначала очистите их или перенесите выше.";
    sel.value = String(modules.value);
    return;
  }
  error.value = "";
  setModules(n);
}
function drop(to: number) {
  const from = drag.value;
  drag.value = dragOver.value = 0;
  if (from && from !== to) slots.value = swap(slots.value, from - 1, to - 1);
}
function gap(p: number) {
  const r = insertGap(slots.value, p - 1);
  if (!r) error.value = "Некуда сдвигать: последняя клавиша занята.";
  else {
    error.value = "";
    slots.value = r;
  }
}
function clearAll() {
  if (window.confirm("Очистить все клавиши этого телефона? Изменения сохранятся только после кнопки «Сохранить».")) slots.value = slots.value.map(emptySlot);
}
async function readFile(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const f = input.files?.[0];
  input.value = "";
  if (!f || !device.value) return;
  error.value = info.value = "";
  try {
    imp.value = await api<Parsed>("POST", `/api/devices/${device.value.id}/keys/parse`, { csv: await f.text() });
  } catch (e) {
    imp.value = null;
    error.value = (e as Error).message;
  }
}
function applyFile(replace: boolean) {
  if (!imp.value) return;
  if (imp.value.modules_needed > modules.value) setModules(Math.min(imp.value.modules_needed, layout.value.max_modules ?? 4));
  const r = applyImport(slots.value, imp.value.keys, replace);
  slots.value = r.slots;
  info.value = `Из файла применено клавиш: ${imp.value.keys.length - r.skipped}. Нажмите «Сохранить», чтобы записать.`;
  imp.value = null;
}
async function save() {
  if (!device.value) return;
  busy.value = true;
  error.value = "";
  try {
    await api("PUT", `/api/devices/${device.value.id}/keys`, { modules: modules.value, keys: fromSlots(slots.value) });
    dlg.value?.close();
    emit("saved");
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
defineExpose({ open });
</script>

<style scoped>
.kwide { width: min(860px, 96vw); max-height: 92vh; overflow-y: auto; }
.inl { display: inline-flex; align-items: center; gap: 8px; }
.zone { border: 1px solid var(--border); border-radius: 8px; padding: 8px 12px; margin-top: 10px; display: flex; flex-direction: column; gap: 4px; }
.zone > summary { cursor: pointer; font-weight: 500; padding: 4px 0; }
.krow { display: grid; grid-template-columns: 20px 34px minmax(0, 1fr) minmax(0, 1fr) 88px auto; gap: 6px; align-items: center; padding: 2px 0; }
.krow input, .krow select { min-width: 0; width: 100%; }
.krow.empty .kn { opacity: .5; }
.krow.over { outline: 2px dashed var(--accent, #3b82f6); outline-offset: 1px; border-radius: 6px; }
.grip { cursor: grab; color: var(--muted); text-align: center; user-select: none; }
.kn { text-align: center; }
.acts { display: flex; gap: 3px; }
.imp-box { border: 1px solid var(--border); border-radius: 8px; padding: 10px 12px; display: flex; flex-direction: column; gap: 6px; margin-top: 8px; }
.errs { margin: 0; padding-left: 18px; }
.bar.left { justify-content: flex-start; flex-wrap: wrap; gap: 8px; align-items: center; }
@media (max-width: 640px) {
  .krow { grid-template-columns: 20px 30px minmax(0, 1fr) minmax(0, 1fr); }
  .krow select, .krow .acts { grid-column: 3 / -1; }
}
</style>
