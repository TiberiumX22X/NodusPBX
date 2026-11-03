<template>
  <dialog ref="dlg" class="dlg wide">
    <div class="form">
      <h2>Массовое назначение телефонов</h2>
      <p class="muted small">
        До 100 аппаратов. Модель, номер, сотрудник и профиль проверяются до
        записи. Пустой номер снимает назначение; пустой профиль возвращает
        параметры модели. Запись всех строк выполняется целиком.
      </p>
      <div v-if="error" class="alert" role="alert">{{ error }}</div>
      <div class="row">
        <button
          title="Добавить строку для нового MAC-адреса"
          type="button"
          :disabled="rows.length >= 100"
          @click="rows.push(blank())"
        >
          Добавить строку</button
        ><select
          title="Назначить один профиль всем строкам в таблице"
          aria-label="Общий профиль"
          v-model.number="commonProfile"
        >
          <option :value="0">Из модели</option>
          <option v-for="p in profiles" :key="p.id" :value="p.id">
            {{ p.name }}
          </option></select
        ><button
          title="Подставить выбранный профиль во все строки; изменения пока не сохраняются"
          type="button"
          @click="rows.forEach((r) => (r.profile_id = commonProfile))"
        >
          Подставить профиль всем
        </button>
      </div>
      <div class="scroll">
        <table class="keep-table">
          <thead>
            <tr>
              <th>MAC</th>
              <th>Модель</th>
              <th>Сотрудник</th>
              <th>Номер</th>
              <th>Профиль</th>
              <th>Действие</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(r, i) in rows" :key="i">
              <td>
                <input
                  title="MAC нового или существующего телефона"
                  v-model="r.mac"
                  :aria-label="`MAC строки ${i + 1}`"
                />
              </td>
              <td>
                <select
                  title="Модель аппарата в этой строке"
                  v-model.number="r.model_id"
                  :aria-label="`Модель строки ${i + 1}`"
                >
                  <option :value="0">Выберите</option>
                  <option v-for="m in models" :key="m.id" :value="m.id">
                    {{ m.name }}
                  </option>
                </select>
              </td>
              <td>
                <select
                  title="Сотрудник из справочника; его номер подставится автоматически"
                  v-model.number="r.employee_id"
                  :aria-label="`Сотрудник строки ${i + 1}`"
                  @change="employee(r)"
                >
                  <option :value="0">Не менять</option>
                  <option
                    v-for="e in options.employees"
                    :key="e.id"
                    :value="e.id"
                  >
                    {{ e.name }}
                  </option>
                </select>
              </td>
              <td>
                <select
                  title="Основной добавочный; пустой снимает назначение"
                  v-model.number="r.extension_id"
                  :aria-label="`Номер строки ${i + 1}`"
                >
                  <option :value="0">Не назначен</option>
                  <option
                    v-for="e in options.extensions"
                    :key="e.id"
                    :value="e.id"
                  >
                    {{ e.number }} · {{ e.name }}
                  </option>
                </select>
              </td>
              <td>
                <select
                  title="Профиль этой строки; пустой снимает профиль"
                  v-model.number="r.profile_id"
                  :aria-label="`Профиль строки ${i + 1}`"
                >
                  <option :value="0">Из модели</option>
                  <option v-for="p in profiles" :key="p.id" :value="p.id">
                    {{ p.name }}
                  </option>
                </select>
              </td>
              <td>
                <button
                  title="Убрать строку из таблицы без удаления устройства"
                  type="button"
                  @click="rows.splice(i, 1)"
                >
                  Убрать
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <label class="field"
        >Загрузить таблицу CSV<input
          title="CSV с колонками MAC, Модель, Номер, Сотрудник, Профиль; имена должны совпадать с каталогами станции"
          type="file"
          accept=".csv,.txt"
          @change="readFile"
      /></label>
      <label class="field"
        >CSV<textarea
          title="Вставьте CSV: MAC;Модель;Номер;Сотрудник;Профиль. Разбор пока ничего не записывает"
          v-model="csv"
          rows="3"
        />
      </label>
      <button
        title="Разобрать CSV и заменить таблицу выше; изменения пока не сохраняются"
        type="button"
        :disabled="!csv.trim() || busy"
        @click="parse"
      >
        Разобрать CSV
      </button>
      <section v-if="preview" class="panel">
        <h3>Предпросмотр</h3>
        <ul>
          <li v-for="r in preview.rows" :key="r.mac">
            {{ r.mac }} ·
            {{ r.action === "create" ? "добавить" : "изменить" }} · номер
            {{ r.before_number ?? "—" }} →
            <strong>{{ r.number ?? "не назначен" }}</strong> · {{ r.model }} ·
            {{ r.profile ?? "из модели" }}
          </li>
        </ul>
      </section>
      <div class="row">
        <button
          title="Закрыть таблицу без записи"
          type="button"
          @click="dlg?.close()"
        >
          Закрыть</button
        ><button
          title="Проверить все строки и показать результат без изменений"
          type="button"
          :disabled="busy || !rows.length"
          @click="submit(true)"
        >
          Предпросмотр</button
        ><button
          title="Применить все проверенные строки; при любой ошибке ничего не запишется"
          type="button"
          class="primary"
          :disabled="busy || !preview"
          @click="submit(false)"
        >
          Применить назначения
        </button>
      </div>
    </div>
  </dialog>
</template>
<script setup lang="ts">
import { ref, watch } from "vue";
import { api, type DeviceRow, type PhoneModelRow } from "../api";
import type { PhoneOptions, PhoneProfile } from "../phoneWorkspace";
interface Row {
  mac: string;
  model_id: number;
  extension_id: number;
  profile_id: number;
  employee_id: number;
}
interface Preview {
  token: string;
  rows: {
    mac: string;
    action: string;
    before_number: string | null;
    number: string | null;
    model: string;
    profile: string | null;
  }[];
}
const emit = defineEmits<{ saved: [] }>();
const dlg = ref<HTMLDialogElement>(),
  models = ref<PhoneModelRow[]>([]),
  profiles = ref<PhoneProfile[]>([]),
  options = ref<PhoneOptions>({
    employees: [],
    extensions: [],
    can_create_extension: false,
  });
const rows = ref<Row[]>([]),
  preview = ref<Preview | null>(null),
  error = ref(""),
  busy = ref(false),
  csv = ref(""),
  commonProfile = ref(0);
const blank = (): Row => ({
  mac: "",
  model_id: 0,
  extension_id: 0,
  profile_id: 0,
  employee_id: 0,
});
watch(
  rows,
  () => {
    preview.value = null;
  },
  { deep: true, flush: "sync" },
);
function employee(r: Row) {
  const e = options.value.employees.find((e) => e.id === r.employee_id);
  if (e?.extension_id) r.extension_id = e.extension_id;
}
async function open(devices: DeviceRow[] = []) {
  rows.value = devices.map((d) => ({
    mac: d.mac,
    model_id: d.model_id,
    extension_id: d.extension_id ?? 0,
    profile_id: d.profile_id ?? 0,
    employee_id: 0,
  }));
  if (!rows.value.length) rows.value.push(blank());
  error.value = csv.value = "";
  preview.value = null;
  dlg.value?.showModal();
  try {
    [models.value, profiles.value, options.value] = await Promise.all([
      api<PhoneModelRow[]>("GET", "/api/phone-models"),
      api<PhoneProfile[]>("GET", "/api/phone-workspace/profiles"),
      api<PhoneOptions>("GET", "/api/phone-workspace/options"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
async function readFile(e: Event) {
  const f = (e.target as HTMLInputElement).files?.[0];
  if (f) {
    if (f.size > 2000000) {
      error.value = "CSV больше 2 МБ";
      return;
    }
    csv.value = await f.text();
  }
}
async function parse() {
  error.value = "";
  busy.value = true;
  try {
    const result = await api<{
      rows: Row[];
      errors: { line: string; message: string }[];
    }>("POST", "/api/phone-workspace/assign/parse", { text: csv.value });
    if (result.errors.length) {
      error.value = result.errors
        .map((e) => `Строка ${e.line}: ${e.message}`)
        .join("; ");
      preview.value = null;
      return;
    }
    rows.value = result.rows.map((r) => ({
      ...r,
      extension_id: r.extension_id ?? 0,
      profile_id: r.profile_id ?? 0,
      employee_id: r.employee_id ?? 0,
    }));
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function submit(dry: boolean) {
  error.value = "";
  busy.value = true;
  try {
    const result = await api<Preview>("POST", "/api/phone-workspace/assign", {
      rows: rows.value.map((r) => ({
        ...r,
        extension_id: r.extension_id || null,
        profile_id: r.profile_id || null,
        employee_id: r.employee_id || null,
      })),
      dry_run: dry,
      token: preview.value?.token,
    });
    if (dry) preview.value = result;
    else {
      dlg.value?.close();
      emit("saved");
    }
  } catch (e) {
    error.value = (e as Error).message;
    preview.value = null;
  } finally {
    busy.value = false;
  }
}
defineExpose({ open });
</script>
