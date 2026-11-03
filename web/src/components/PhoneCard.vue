<template>
  <dialog ref="dlg" class="dlg wide" @close="stop">
    <div class="form">
      <h2>Телефон {{ info?.device.number ?? info?.device.mac ?? "" }}</h2>
      <div v-if="error" class="alert" role="alert">{{ error }}</div>
      <template v-if="info">
        <div class="panel">
          <p>
            <strong>{{ info.device.name || info.device.model }}</strong> ·
            {{ info.device.mac }}
          </p>
          <p>
            {{ info.device.model }} · IP:
            <PhoneIp :value="info.device.last_ip" /> · Прошивка:
            {{ info.device.firmware ?? "не сообщена" }}
          </p>
          <p v-for="e in info.employees" :key="e.id">
            Сотрудник: {{ e.name }} · {{ e.department }}
          </p>
          <p>
            Последний запрос настройки:
            {{
              info.device.last_fetch_at
                ? formatTime(info.device.last_fetch_at)
                : "не было"
            }}
          </p>
          <p>
            Сервер настройки:
            <code>{{ info.config_server || "не задан" }}</code>
          </p>
          <p class="muted small">
            Укажите этот адрес на телефоне как сервер настройки. Для конкретной
            модели может потребоваться отдельный способ и протокол подключения.
          </p>
        </div>
        <h3>Почему не работает?</h3>
        <ul>
          <li v-for="c in info.checks" :key="c.code">
            <span :class="c.ok ? 'ok' : 'muted'">{{ c.ok ? "✓" : "•" }}</span>
            {{ c.message }}
          </li>
        </ul>
        <p class="muted small">
          Проверено {{ formatTime(info.checked_at) }}. Это данные станции, а не
          активная проверка сети или пароля телефона. Регистрация номера может
          относиться к другому аппарату.
        </p>
        <div class="row">
          <button
            title="Заново проверить назначение, сборку конфигурации, запрос настройки и регистрацию"
            type="button"
            :disabled="busy"
            @click="load"
          >
            Проверить ещё раз</button
          ><button
            title="Изменить модель, назначение номера и место установки"
            type="button"
            @click="edit"
          >
            Изменить назначение</button
          ><button
            title="Открыть существующее управление аппаратом: запрос настройки и команды телефону"
            type="button"
            @click="ctl?.open(info.device)"
          >
            Управление</button
          ><button
            title="Открыть редактор личных клавиш и панелей телефона"
            type="button"
            :disabled="!keyCount"
            @click="keys?.open(info.device, keyCount)"
          >
            Клавиши</button
          ><button
            title="Просмотреть файл настройки с паролем SIP; действие записывается в аудит"
            type="button"
            @click="emit('config', info.device)"
          >
            Конфигурация
          </button>
        </div>
        <section class="panel">
          <h3>Профиль и личные исключения</h3>
          <label class="field"
            >Профиль<select
              title="Общие настройки аппарата; снятие профиля возвращает настройки модели"
              v-model.number="profileId"
            >
              <option :value="0">Из модели</option>
              <option v-for="p in profiles" :key="p.id" :value="p.id">
                {{ p.name }}
              </option>
            </select></label
          >
          <PhoneParams v-model="params" :inherited="inherited" />
          <button
            title="Сохранить профиль и индивидуальные параметры; телефон получит их при следующем запросе настройки"
            type="button"
            class="primary"
            :disabled="busy"
            @click="save"
          >
            Сохранить параметры
          </button>
        </section>
        <button
          title="Перенести назначение и совместимые клавиши на новый MAC; старый аппарат перестанет получать конфигурацию"
          type="button"
          @click="openReplace"
        >
          Заменить аппарат
        </button>
      </template>
      <div class="row">
        <button
          title="Закрыть карточку телефона"
          type="button"
          @click="dlg?.close()"
        >
          Закрыть
        </button>
      </div>
    </div>
  </dialog>
  <KeysEditor ref="keys" @saved="changed" /><PhoneControl ref="ctl" />
  <dialog ref="replacement" class="dlg wide">
    <form class="form" @submit.prevent="replace(false)">
      <h2>Замена телефона</h2>
      <p>
        Номер, профиль и личные параметры сохранятся. Старый MAC будет выведен
        из реестра. Старый аппарат может сохранять SIP-регистрацию до её
        истечения — отключите его от сети.
      </p>
      <label class="field"
        >Новый MAC<input
          title="MAC нового аппарата; можно выбрать ещё не назначенный телефон из реестра"
          v-model="newMac"
          required
          @input="preview = null"
      /></label>
      <label class="field"
        >Новая модель<select
          title="Модель нового телефона; при смене модели панели расширения сбрасываются"
          v-model.number="newModel"
          @change="preview = null"
        >
          <option v-for="m in models" :key="m.id" :value="m.id">
            {{ m.name }}
          </option>
        </select></label
      >
      <label class="check"
        ><input
          title="Пропустить личные клавиши, которых нет на новой модели; перечень виден в предпросмотре"
          type="checkbox"
          v-model="dropKeys"
          @change="preview = null"
        />
        Пропустить несовместимые клавиши</label
      >
      <div v-if="preview" class="panel">
        <p>
          {{ preview.old_mac }} → {{ preview.new_mac }} · номер
          {{ preview.number }}
        </p>
        <p v-if="preview.modules_reset">
          Панели расширения сбросятся: настройте их для новой модели.
        </p>
        <p>Несовместимых личных клавиш: {{ preview.incompatible.length }}</p>
        <ul>
          <li v-for="k in preview.incompatible" :key="k.position">
            Клавиша {{ k.position }} · {{ k.label || k.number }}
          </li>
        </ul>
      </div>
      <div v-if="replaceError" class="alert" role="alert">
        {{ replaceError }}
      </div>
      <div class="row">
        <button
          title="Закрыть окно без замены аппарата"
          type="button"
          @click="replacement?.close()"
        >
          Отмена</button
        ><button
          title="Проверить перенос и показать несовместимые клавиши без изменений"
          type="button"
          :disabled="busy"
          @click="replace(true)"
        >
          Проверить замену</button
        ><button
          title="Вывести старый MAC из реестра и перенести назначение на новый аппарат"
          class="primary"
          :disabled="
            busy || !preview || (preview.incompatible.length > 0 && !dropKeys)
          "
        >
          Заменить аппарат
        </button>
      </div>
    </form>
  </dialog>
</template>
<script setup lang="ts">
import { computed, onUnmounted, ref } from "vue";
import {
  api,
  type DeviceRow,
  type PhoneModelRow,
  type DeviceKeyRow,
} from "../api";
import type { PhoneOverview, PhoneProfile } from "../phoneWorkspace";
import { formatTime } from "../session";
import PhoneIp from "./PhoneIp.vue";
import PhoneParams from "./PhoneParams.vue";
import PhoneControl from "./PhoneControl.vue";
import KeysEditor from "./KeysEditor.vue";
const emit = defineEmits<{
  changed: [];
  edit: [DeviceRow];
  config: [DeviceRow];
}>();
const dlg = ref<HTMLDialogElement>(),
  replacement = ref<HTMLDialogElement>(),
  ctl = ref<InstanceType<typeof PhoneControl>>(),
  keys = ref<InstanceType<typeof KeysEditor>>();
const info = ref<PhoneOverview>(),
  profiles = ref<PhoneProfile[]>([]),
  models = ref<PhoneModelRow[]>([]);
const error = ref(""),
  busy = ref(false),
  profileId = ref(0),
  params = ref<Record<string, unknown>>({});
const keyCount = computed(
  () =>
    models.value.find((m) => m.id === info.value?.device.model_id)?.key_count ??
    0,
);
const inherited = computed(() => ({
  ...info.value?.model_params,
  ...profiles.value.find((p) => p.id === profileId.value)?.params,
}));
let did = 0,
  timer: ReturnType<typeof setInterval> | undefined,
  generation = 0, opening = 0;
function stop() {
  opening++;
  clearInterval(timer);
  generation++;
}
async function load() {
  const id = did,
    g = ++generation;
  error.value = "";
  try {
    const result = await api<PhoneOverview>(
      "GET",
      `/api/phone-workspace/devices/${id}`,
    );
    if (g !== generation) return;
    info.value = result;
    return result;
  } catch (e) {
    if (g === generation) error.value = (e as Error).message;
  }
}
async function open(d: DeviceRow | number) {
  stop();
  const currentOpening = ++opening;
  did = typeof d === "number" ? d : d.id;
  info.value = undefined;
  if (!dlg.value?.open) dlg.value?.showModal();
  busy.value = true;
  try {
    [profiles.value, models.value] = await Promise.all([
      api<PhoneProfile[]>("GET", "/api/phone-workspace/profiles"),
      api<PhoneModelRow[]>("GET", "/api/phone-models"),
    ]);
    if (currentOpening !== opening || !dlg.value?.open) return;
    const loaded = await load();
    if (currentOpening !== opening || !dlg.value?.open) return;
    profileId.value = loaded?.device.profile_id ?? 0;
    params.value = { ...loaded?.device.params };
    timer = setInterval(() => {
      if (!busy.value && !replacement.value?.open) void load();
    }, 10000);
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
async function save() {
  if (!info.value) return;
  busy.value = true;
  try {
    await api("PUT", `/api/devices/${did}`, {
      ...info.value.device,
      profile_id: profileId.value || null,
      params: params.value,
    });
    emit("changed");
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  } finally {
    busy.value = false;
  }
}
function edit() {
  if (info.value) {
    emit("edit", info.value.device);
    dlg.value?.close();
  }
}
async function changed() {
  emit("changed");
  await load();
}
interface ReplacementPreview {
  token: string;
  old_mac: string;
  new_mac: string;
  number: string | null;
  incompatible: DeviceKeyRow[];
  modules_reset: boolean;
}
const newMac = ref(""),
  newModel = ref(0),
  dropKeys = ref(false),
  preview = ref<ReplacementPreview | null>(null),
  replaceError = ref("");
function openReplace() {
  newMac.value = "";
  newModel.value = info.value?.device.model_id ?? 0;
  dropKeys.value = false;
  preview.value = null;
  replaceError.value = "";
  replacement.value?.showModal();
}
async function replace(dry: boolean) {
  replaceError.value = "";
  busy.value = true;
  try {
    const result = await api<ReplacementPreview & { device: DeviceRow }>(
      "POST",
      `/api/phone-workspace/devices/${did}/replace`,
      {
        mac: newMac.value,
        model_id: newModel.value,
        drop_incompatible: dropKeys.value,
        dry_run: dry,
        token: preview.value?.token,
      },
    );
    if (dry) preview.value = result;
    else {
      replacement.value?.close();
      emit("changed");
      await open(result.device);
    }
  } catch (e) {
    replaceError.value = (e as Error).message;
    preview.value = null;
  } finally {
    busy.value = false;
  }
}
onUnmounted(stop);
defineExpose({ open });
</script>
