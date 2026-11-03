<template>
  <dialog ref="dlg" class="dlg wide">
    <form class="form" @submit.prevent="next">
      <h2>Подключить телефон · шаг {{ step }} из 3</h2>
      <div v-if="loading" class="muted">Загрузка…</div>
      <template v-else-if="step === 1">
        <div class="row">
          <button
            title="Найти аппарат в локальной сети, добавить в реестр и выбрать его в мастере"
            type="button"
            @click="scan?.open()"
          >
            Найти телефон в сети
          </button>
        </div>
        <label v-if="pending.length" class="field"
          >Из реестра<select
            title="Выбрать уже обнаруженный телефон без назначения"
            v-model="pendingId"
            @change="pickPending"
          >
            <option value="">Новый MAC вручную</option>
            <option v-for="d in pending" :key="d.id" :value="d.id">
              {{ d.mac }} · {{ d.model }}
            </option>
          </select></label
        >
        <label class="field"
          >MAC<input
            title="MAC с этикетки телефона, например 00:15:65:AA:00:01"
            v-model="form.mac"
            required
        /></label>
        <label class="field"
          >Модель<select
            title="Модель определяет шаблон конфигурации телефона"
            v-model.number="form.model_id"
            required
          >
            <option :value="0" disabled>Выберите модель</option>
            <option v-for="m in models" :key="m.id" :value="m.id">
              {{ m.name }}
            </option>
          </select></label
        >
        <p v-if="!models.length" class="alert">
          Сначала добавьте модель во вкладке «Модели и шаблоны».
        </p>
      </template>
      <template v-else-if="step === 2">
        <label v-if="options.employees.length" class="field"
          >Сотрудник<select
            title="Выбрать сотрудника справочника; его назначенный номер подставится автоматически"
            v-model.number="employeeId"
            @change="pickEmployee"
          >
            <option :value="0">Без записи справочника</option>
            <option v-for="e in options.employees" :key="e.id" :value="e.id">
              {{ e.name }} · {{ e.department }}
            </option>
          </select></label
        >
        <label v-if="options.can_create_extension" class="check"
          ><input
            title="Создать добавочный внутри существующего диапазона одновременно с подключением телефона"
            v-model="createNumber"
            type="checkbox"
          />
          Новый номер</label
        >
        <template v-if="createNumber"
          ><label class="field"
            >Номер<input
              title="Свободный номер из диапазона нумерации станции"
              v-model="number"
              pattern="[0-9]+"
              required /></label
          ><label class="field"
            >Имя<input
              title="Имя для добавочного и экрана телефона"
              v-model="name"
              maxlength="128"
              required /></label
        ></template>
        <label v-else class="field"
          >Добавочный<select
            title="Номер, под которым аппарат будет регистрироваться"
            v-model.number="form.extension_id"
            required
          >
            <option :value="0" disabled>Выберите номер</option>
            <option v-for="e in options.extensions" :key="e.id" :value="e.id">
              {{ e.number }} · {{ e.name }}
            </option>
          </select></label
        >
        <label class="field"
          >Профиль<select
            title="Общие параметры отдела; без профиля действуют настройки модели"
            v-model.number="form.profile_id"
          >
            <option :value="0">Из модели</option>
            <option v-for="p in profiles" :key="p.id" :value="p.id">
              {{ p.name }}
            </option>
          </select></label
        >
        <label class="field"
          >Место установки<input
            title="Необязательная заметка, например кабинет"
            v-model="form.note"
        /></label>
      </template>
      <template v-else>
        <p>
          Телефон <strong>{{ form.mac }}</strong
          >, модель {{ models.find((m) => m.id === form.model_id)?.name }}.
        </p>
        <p>
          Номер:
          <strong>{{
            createNumber
              ? number
              : options.extensions.find((e) => e.id === form.extension_id)
                  ?.number
          }}</strong
          >. Профиль:
          {{
            profiles.find((p) => p.id === form.profile_id)?.name ?? "Из модели"
          }}.
        </p>
        <p class="muted">
          После подключения откроется карточка с адресом сервера настройки и
          проверкой регистрации. Сохранение назначения само по себе не означает,
          что аппарат получил конфигурацию.
        </p>
      </template>
      <div v-if="error" class="alert" role="alert">{{ error }}</div>
      <div class="row">
        <button
          title="Закрыть мастер без подключения телефона"
          type="button"
          @click="dlg?.close()"
        >
          Отмена</button
        ><button
          v-if="step > 1"
          title="Вернуться к предыдущему шагу мастера"
          type="button"
          @click="step--"
        >
          Назад</button
        ><button
          title="Перейти к следующему шагу или сохранить назначение телефона"
          class="primary"
          :disabled="busy || loading"
        >
          {{ step === 3 ? "Подключить телефон" : "Далее" }}
        </button>
      </div>
    </form>
  </dialog>
  <ScanDialog ref="scan" :models="models" @added="load" />
</template>
<script setup lang="ts">
import { reactive, ref } from "vue";
import { api, type DeviceRow, type PhoneModelRow } from "../api";
import type { PhoneOptions, PhoneProfile } from "../phoneWorkspace";
import ScanDialog from "./ScanDialog.vue";
const emit = defineEmits<{ connected: [DeviceRow] }>();
const dlg = ref<HTMLDialogElement>(),
  scan = ref<InstanceType<typeof ScanDialog>>();
const step = ref(1),
  loading = ref(false),
  busy = ref(false),
  error = ref(""),
  pendingId = ref("");
const models = ref<PhoneModelRow[]>([]),
  pending = ref<DeviceRow[]>([]),
  profiles = ref<PhoneProfile[]>([]);
const options = ref<PhoneOptions>({
  employees: [],
  extensions: [],
  can_create_extension: false,
});
const form = reactive({
  mac: "",
  model_id: 0,
  extension_id: 0,
  profile_id: 0,
  note: "",
});
const employeeId = ref(0),
  createNumber = ref(false),
  number = ref(""),
  name = ref("");
async function load() {
  loading.value = true;
  error.value = "";
  try {
    [models.value, pending.value, profiles.value, options.value] =
      await Promise.all([
        api<PhoneModelRow[]>("GET", "/api/phone-models"),
        api<DeviceRow[]>("GET", "/api/devices?state=pending"),
        api<PhoneProfile[]>("GET", "/api/phone-workspace/profiles"),
        api<PhoneOptions>("GET", "/api/phone-workspace/options"),
      ]);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    loading.value = false;
  }
}
function pickPending() {
  const d = pending.value.find((d) => d.id === Number(pendingId.value));
  if (d)
    Object.assign(form, {
      mac: d.mac,
      model_id: d.model_id,
      profile_id: d.profile_id ?? 0,
      note: d.note ?? "",
    });
}
function pickEmployee() {
  const e = options.value.employees.find((e) => e.id === employeeId.value);
  if (!e) return;
  name.value = e.name;
  if (e.extension_id) {
    form.extension_id = e.extension_id;
    createNumber.value = false;
  }
}
async function next() {
  error.value = "";
  if (
    step.value === 1 &&
    (!form.model_id || !/^[0-9a-f]{12}$/i.test(form.mac.replace(/[:.\-]/g, "")))
  ) {
    error.value = "Укажите корректный MAC и модель";
    return;
  }
  if (
    step.value === 2 &&
    !(createNumber.value ? number.value && name.value : form.extension_id)
  ) {
    error.value = "Выберите номер или заполните новый";
    return;
  }
  if (step.value < 3) {
    step.value++;
    return;
  }
  busy.value = true;
  try {
    const d = await api<DeviceRow>("POST", "/api/phone-workspace/connect", {
      ...form,
      extension_id: createNumber.value ? null : form.extension_id,
      profile_id: form.profile_id || null,
      employee_id: employeeId.value || null,
      new_extension: createNumber.value
        ? { number: number.value, name: name.value }
        : null,
    });
    dlg.value?.close();
    emit("connected", d);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
function open() {
  step.value = 1;
  pendingId.value = "";
  employeeId.value = 0;
  createNumber.value = false;
  number.value = name.value = "";
  Object.assign(form, {
    mac: "",
    model_id: 0,
    extension_id: 0,
    profile_id: 0,
    note: "",
  });
  dlg.value?.showModal();
  void load();
}
defineExpose({ open });
</script>
