<template>
  <header class="head">
    <div>
      <h1>Модели и шаблоны</h1>
      <div class="muted sub">Каталог телефонов и шаблоны настройки. Новая модель добавляется данными, без правки кода.</div>
    </div>
    <button title="Добавить в каталог новую модель телефона вместе с шаблоном настройки" class="primary" @click="openDlg(null)">Добавить модель</button>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <section class="card scroll">
    <table>
      <thead>
        <tr><th>Модель</th><th>Производитель</th><th>Телефонов</th><th>Клавиш корпуса</th><th>Действия</th></tr>
      </thead>
      <tbody>
        <tr v-for="m in models" :key="m.id">
          <td class="strong">{{ m.name }}</td>
          <td>{{ m.vendor || "—" }}</td>
          <td>{{ m.devices }}</td>
          <td>{{ m.key_count }}</td>
          <td class="actions">
            <button :title="`Изменить параметры и шаблон настройки модели ${m.name}`" class="mini" @click="openDlg(m)">Изменить</button>
            <button :title="`Удалить модель ${m.name} из каталога; история удалённых аппаратов сохранится`" class="mini danger" @click="remove(m)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!models.length"><td colspan="5" class="muted">Моделей нет. Нажмите «Добавить модель» и выберите производителя и модель из списка.</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg wide" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Модель телефона" : "Новая модель телефона" }}</h2>
      <template v-if="!editId">
        <div class="grid2">
          <label class="field">Производитель
            <select title="Выберите производителя из готового списка; остальное подставится само" v-model="vendorPick" @change="pickVendor">
              <option value="">— выберите —</option>
              <option v-for="v in vendors" :key="v" :value="v">{{ v }}</option>
              <option :value="OWN">Другой (заполнить вручную)</option>
            </select>
          </label>
          <label v-if="vendorPick && vendorPick !== OWN" class="field">Модель
            <select title="Готовая модель: шаблон, имя файла и число кнопок подставятся автоматически" v-model="examplePick" @change="pickExample">
              <option value="">— выберите —</option>
              <option v-for="ex in vendorExamples" :key="ex.name" :value="ex.name">{{ shortName(ex.name) }}</option>
            </select>
          </label>
        </div>
      </template>
      <p v-if="examples.find(e => e.name === examplePick)?.note" class="muted small">{{ examples.find(e => e.name === examplePick)?.note }}</p>
      <label class="field">Название
        <input title="Название модели, как оно будет видно в списке устройств" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Часовой пояс телефонов
        <select title="Часовой пояс, который получат телефоны этой модели" v-model="form.params.timezone">
          <option v-for="z in zones" :key="z.value" :value="z.value">{{ z.label }}</option>
        </select>
      </label>
      <label class="field">Пароль администратора аппаратов
        <input title="Новый пароль администратора для всех аппаратов модели; пустое поле оставит прежний" v-model="form.params.admin_password" type="password" autocomplete="new-password" maxlength="64"
          :placeholder="hasPassword ? 'Задан — оставьте пустым, чтобы не менять' : 'Не задан'" />
        <span class="muted small">Нужен для массовой перезагрузки. Хранится в зашифрованном виде.</span>
      </label>

      <details class="more">
        <summary title="Язык, формат даты и времени, яркость, VLAN и другие параметры телефонов">Параметры телефонов</summary>
        <div class="grid2">
          <label class="field">Язык (две буквы)
            <input title="Код языка меню из двух букв, например ru" v-model="form.params.language" class="mono" maxlength="2" />
          </label>
          <label class="field">Формат даты (0–5)
            <input title="Код формата 0–5; для Fanvil смотрите соответствия ниже" v-model.number="form.params.date_format" type="number" min="0" max="5" />
          </label>
          <label class="field">Формат времени
            <select title="Показывать время в 24-часовом или 12-часовом виде" v-model.number="form.params.time_format">
              <option :value="1">24 часа</option>
              <option :value="0">12 часов</option>
            </select>
          </label>
          <p v-if="form.vendor.toLowerCase() === 'fanvil'" class="muted small">Fanvil: дата 0=DD MMM WW, 1=MMM DD WW, 2=WW DD MMM, 3=WW MMM DD, 4=DD MM YY, 5=DD MM YYYY. Яркость переводится в шкалу 1–16; заставка включается через 2 часа.</p>
          <label class="field">Яркость экрана, %
            <input title="Яркость экрана в процентах, от 0 до 100" v-model.number="form.params.brightness" type="number" min="0" max="100" />
          </label>
          <label class="field">Метка VLAN (0 — без метки)
            <input title="Номер VLAN от 1 до 4094; 0 отключает метку" v-model.number="form.params.vlan_tag" type="number" min="0" max="4094" />
          </label>
          <label class="field">Приоритет VLAN
            <input title="Приоритет трафика VLAN (802.1p), от 0 до 7" v-model.number="form.params.vlan_priority" type="number" min="0" max="7" />
          </label>
        </div>
        <label class="check"><input :title="form.vendor.toLowerCase() === 'fanvil' ? 'Fanvil автоматически принимает входящие вызовы; включайте осознанно' : 'Телефон сам ответит на вызов с заголовком Call-Info, например для оповещения'" v-model="form.params.auto_answer" type="checkbox" /> {{ form.vendor.toLowerCase() === 'fanvil' ? 'Автоответ на входящие вызовы' : 'Автоответ по заголовку Call-Info (оповещение)' }}</label>
        <label class="check"><input title="Включить Bluetooth на телефонах этой модели" v-model="form.params.bluetooth" type="checkbox" /> Bluetooth включён</label>
        <label class="check"><input title="Включить заставку на экране телефона" v-model="form.params.screensaver" type="checkbox" /> Заставка включена</label>
      </details>

      <details class="more" :open="vendorPick === OWN">
        <summary title="Шаблон настройки и имя файла: подставляются сами при выборе готовой модели; менять нужно только для новых моделей">Шаблон и имя файла (для опытных)</summary>
        <label class="field">Производитель
          <input title="Производитель телефона, например Yealink или Fanvil" v-model="form.vendor" maxlength="64" />
        </label>
        <label class="field">Имя файла настройки ({mac} — строчными, {MAC} — заглавными)
          <input title="Шаблон имени файла, который запрашивает телефон, например {mac}.cfg" v-model="form.file_name_pattern" class="mono" required />
        </label>
        <p v-if="form.key_layout.module_pages" class="muted small">Раскладка шаблона: панель {{ form.key_layout.module_pages }} × {{ form.key_layout.module_page_size }} клавиш; максимум панелей {{ form.key_layout.max_modules }}.</p>
        <label class="field">Тип содержимого
          <input title="MIME-тип ответа для телефона, например text/plain" v-model="form.content_type" class="mono" required />
        </label>
        <label class="field">Клавиши корпуса (без панелей EXT)
          <input title="Количество клавиш самого аппарата, без панелей расширения; от 0 до 200" v-model.number="form.key_count" type="number" min="0" max="200" />
        </label>
        <label class="field">Версия прошивки (справочно)
          <input title="Версия прошивки для справки, на работу телефонов не влияет" v-model="form.firmware" class="mono" maxlength="64" />
        </label>
        <label class="field">Описание
          <input title="Короткое пояснение к модели для администраторов" v-model="form.description" />
        </label>
        <label class="field">Шаблон настройки
          <textarea title="Текст шаблона настройки с переменными; по нему строится файл для каждого телефона" v-model="form.template_body" class="mono tpl" rows="12" spellcheck="false"></textarea>
        </label>
        <div class="muted small">
          Переменные: <code>mac, MAC, model, number, display_name, sip_password, number2, display_name2,
          sip_password2, sip_server, sip_port, sip_hostport, ntp_server, tz, srtp, tls, transport, language,
          date_format, time_format, admin_password, auto_answer, config_server, firmware_server,
          firmware_file, phonebook_url, keys</code> (в цикле <code>{% raw %}{% for k in keys %}{% endraw %}</code>:
          <code>k.n, k.number, k.label, k.mode</code>).
        </div>
        <div class="row">
          <button title="Показать результат шаблона на тестовых данных без сохранения" type="button" @click="preview">Проверить шаблон</button>
        </div>
        <pre v-if="previewText" class="out mono small">{{ previewName }}

{{ previewText }}</pre>
      </details>

      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить модель; телефоны получат параметры при следующем запросе настройки" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { api, type ModelParams, type PhoneModelRow, type TimezoneRow } from "../api";

const models = ref<PhoneModelRow[]>([]);
const examples = ref<PhoneModelRow[]>([]);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const previewText = ref("");
const previewName = ref("");
const zones = ref<TimezoneRow[]>([]);
const hasPassword = ref(false);
const OWN = "__own";
const vendorPick = ref("");
const examplePick = ref("");
const vendors = computed(() => [...new Set(examples.value.map((e) => e.vendor ?? "").filter(Boolean))]);
const vendorExamples = computed(() => examples.value.filter((e) => e.vendor === vendorPick.value));
const shortName = (n: string) => n.replace(/ \(пример шаблона\)/, "");
const blankParams = (): ModelParams => ({
  timezone: "Asia/Yekaterinburg", language: "ru", date_format: 2, time_format: 1,
  vlan_dhcp: 0, vlan_manual: 1, vlan_tag: 0, vlan_priority: 0,
  auto_answer: true, bluetooth: false, screensaver: false, brightness: 100, admin_password: "",
});
const blank = {
  name: "", vendor: "", description: "", firmware: "", file_name_pattern: "{mac}.cfg",
  content_type: "text/plain; charset=utf-8", template_body: "", key_count: 0,
  key_layout: {} as import("../keyGrid").KeyLayout,
  params: blankParams(),
};
const form = reactive({ ...blank });

async function load() {
  error.value = "";
  try {
    [models.value, examples.value, zones.value] = await Promise.all([
      api<PhoneModelRow[]>("GET", "/api/phone-models"),
      api<PhoneModelRow[]>("GET", "/api/phone-models/examples"),
      api<TimezoneRow[]>("GET", "/api/phone-timezones"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

function openDlg(m: PhoneModelRow | null) {
  editId.value = m?.id ?? null;
  previewText.value = "";
  Object.assign(form, m ? {
    name: m.name, vendor: m.vendor ?? "", description: m.description ?? "", firmware: m.firmware ?? "",
    file_name_pattern: m.file_name_pattern, content_type: m.content_type,
    template_body: m.template_body, key_count: m.key_count, key_layout: { ...m.key_layout },
    params: { ...blankParams(), ...(m.params ?? {}), admin_password: "" },
  } : { ...blank, params: blankParams() });
  hasPassword.value = !!m?.params?.has_admin_password;
  vendorPick.value = "";
  examplePick.value = "";
  dlg.value?.showModal();
}
function pickVendor() {
  examplePick.value = "";
  if (vendorPick.value === OWN) {
    Object.assign(form, { vendor: "", name: "", template_body: "", key_count: 0, key_layout: {} });
    return;
  }
  const list = vendorExamples.value;
  if (list.length === 1) { examplePick.value = list[0].name; pickExample(); }
}
function pickExample() {
  const ex = examples.value.find((e) => e.name === examplePick.value);
  if (!ex) return;
  Object.assign(form, {
    description: ex.description ?? ex.note ?? "",
    params: { ...blankParams(), ...(ex.params ?? {}) },
    name: shortName(ex.name), vendor: ex.vendor ?? "", file_name_pattern: ex.file_name_pattern,
    content_type: ex.content_type, key_count: ex.key_count, template_body: ex.template_body, key_layout: { ...ex.key_layout },
  });
}
const body = () => ({
  ...form, params: cleanParams(), vendor: form.vendor || null, description: form.description || null, firmware: form.firmware || null,
});
function cleanParams() {
  const { has_admin_password: _h, ...rest } = form.params;
  return rest;
}
async function preview() {
  dlgError.value = "";
  previewText.value = "";
  try {
    const r = await api<{ file_name: string; text: string }>("POST", "/api/phone-models/preview", body());
    previewName.value = `Файл: ${r.file_name} (условные данные)`;
    previewText.value = r.text;
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function save() {
  dlgError.value = "";
  if (!form.template_body.trim()) {
    dlgError.value = "Выберите производителя и модель из списка (шаблон подставится сам) или заполните «Шаблон и имя файла»";
    return;
  }
  try {
    if (editId.value) await api("PUT", `/api/phone-models/${editId.value}`, body());
    else await api("POST", "/api/phone-models", body());
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(m: PhoneModelRow) {
  if (!confirm(`Удалить модель «${m.name}»?`)) return;
  error.value = "";
  try {
    await api("DELETE", `/api/phone-models/${m.id}`);
    await load();
  } catch (e) {
    error.value = (e as Error).message;
  }
}
</script>

<style scoped>
.strong { font-weight: 500; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.wide { width: min(760px, 94vw); max-height: 92vh; overflow-y: auto; }
.tpl { width: 100%; box-sizing: border-box; padding: 10px 12px; border: 1px solid var(--border);
  border-radius: 8px; background: var(--surface); color: var(--text); resize: vertical; font-size: 13px; }
.out { margin: 0; padding: 12px; background: var(--soft); border-radius: 8px; overflow-x: auto; white-space: pre-wrap; }
.grid2 { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 10px; }
.check { display: flex; align-items: center; gap: 8px; }
.more { border: 1px solid var(--border); border-radius: 8px; padding: 10px 14px; display: flex; flex-direction: column; gap: 10px; }
.more > summary { cursor: pointer; font-weight: 500; }
.more[open] > summary { margin-bottom: 4px; }
code { font-family: "IBM Plex Mono", monospace; font-size: 12px; }
</style>
