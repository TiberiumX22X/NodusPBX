<template>
  <header class="head">
    <h1>Профили телефонов</h1>
    <button
      title="Создать общий профиль параметров, который можно назначить нескольким аппаратам"
      class="primary"
      @click="open()"
    >
      Добавить профиль
    </button>
  </header>
  <p class="muted">
    Модель задаёт базовые параметры, профиль — общие настройки отдела, карточка
    телефона — личные исключения. Изменённый профиль попадёт в конфигурацию при
    следующем запросе аппарата.
  </p>
  <div v-if="error" class="alert" role="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead>
        <tr>
          <th>Профиль</th>
          <th>Описание</th>
          <th>Аппаратов</th>
          <th>Действия</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="p in rows" :key="p.id">
          <td>{{ p.name }}</td>
          <td>{{ p.description }}</td>
          <td>{{ p.devices }}</td>
          <td class="actions">
            <button
              title="Изменить общие параметры профиля"
              class="mini"
              @click="open(p)"
            >
              Изменить</button
            ><button
              title="Удалить профиль; назначенные устройствам профили удалить нельзя"
              class="mini danger"
              @click="remove(p)"
            >
              Удалить
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td colspan="4" class="muted">
            Профилей пока нет. Можно создать, например, профиль отдела или
            рабочего места.
          </td>
        </tr>
      </tbody>
    </table>
  </section>
  <dialog ref="dlg" class="dlg wide">
    <form class="form" @submit.prevent="save">
      <h2>{{ id ? "Профиль телефона" : "Новый профиль" }}</h2>
      <label class="field"
        >Название<input
          title="Понятное название профиля, до 128 знаков"
          v-model="form.name"
          maxlength="128"
          required
      /></label>
      <label class="field"
        >Описание<input
          title="Для каких аппаратов и сотрудников предназначен профиль"
          v-model="form.description"
          maxlength="2000"
      /></label>
      <label class="field"
        >Общие клавиши<select
          title="Набор клавиш по умолчанию; личный набор и клавиши аппарата имеют приоритет"
          v-model.number="form.key_template_id"
        >
          <option :value="0">Из модели / без набора</option>
          <option v-for="t in templates" :key="t.id" :value="t.id">
            {{ t.name }}
          </option>
        </select></label
      >
      <PhoneParams v-model="form.params" />
      <div v-if="dialogError" class="alert" role="alert">{{ dialogError }}</div>
      <div class="row">
        <button
          title="Закрыть окно без сохранения изменений"
          type="button"
          @click="dlg?.close()"
        >
          Отмена</button
        ><button
          title="Сохранить профиль для всех назначенных ему аппаратов"
          class="primary"
          :disabled="busy"
        >
          Сохранить
        </button>
      </div>
    </form>
  </dialog>
</template>
<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api, type KeyTemplateRow } from "../api";
import type { PhoneProfile } from "../phoneWorkspace";
import PhoneParams from "../components/PhoneParams.vue";
const rows = ref<PhoneProfile[]>([]),
  templates = ref<KeyTemplateRow[]>([]),
  error = ref(""),
  dialogError = ref("");
const dlg = ref<HTMLDialogElement>(),
  id = ref<number>(),
  busy = ref(false);
const form = reactive({
  name: "",
  description: "",
  key_template_id: 0,
  params: {} as Record<string, unknown>,
});
async function load() {
  try {
    [rows.value, templates.value] = await Promise.all([
      api<PhoneProfile[]>("GET", "/api/phone-workspace/profiles"),
      api<KeyTemplateRow[]>("GET", "/api/key-templates"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
function open(p?: PhoneProfile) {
  id.value = p?.id;
  dialogError.value = "";
  Object.assign(form, {
    name: p?.name ?? "",
    description: p?.description ?? "",
    key_template_id: p?.key_template_id ?? 0,
    params: { ...p?.params },
  });
  dlg.value?.showModal();
}
async function save() {
  busy.value = true;
  dialogError.value = "";
  try {
    await api(
      id.value ? "PUT" : "POST",
      `/api/phone-workspace/profiles${id.value ? "/" + id.value : ""}`,
      { ...form, key_template_id: form.key_template_id || null },
    );
    dlg.value?.close();
    await load();
  } catch (e) {
    dialogError.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function remove(p: PhoneProfile) {
  if (!confirm(`Удалить профиль «${p.name}»?`)) return;
  try {
    await api("DELETE", `/api/phone-workspace/profiles/${p.id}`);
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);
</script>
