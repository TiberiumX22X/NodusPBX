<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <section class="section">
    <h2>Направления</h2>
    <div class="muted small">
      Направление определяется по началу набранного номера; побеждает самый длинный префикс.
      «Внутренние» определяются диапазонами.
    </div>
    <div class="card scroll">
      <table>
        <thead><tr><th>Название</th><th>Префиксы (через запятую)</th><th>Действия</th></tr></thead>
        <tbody>
          <tr v-for="d in directions" :key="d.id">
            <td>{{ d.name }}</td>
            <td>
              <input title="Начала номеров через запятую, например 8, +7; побеждает самый длинный префикс" v-if="d.kind === 'prefix'" class="mono wide" :value="d.prefixes.join(', ')"
                :aria-label="`Префиксы: ${d.name}`" @change="savePrefixes(d, ($event.target as HTMLInputElement).value)" />
              <span v-else class="muted">по диапазонам</span>
            </td>
            <td><button :title="`Удалить направление ${d.name}: права на него исчезнут из профилей`" v-if="d.kind === 'prefix'" class="mini danger" @click="removeDirection(d)">Удалить</button></td>
          </tr>
        </tbody>
      </table>
    </div>
    <form class="bar" @submit.prevent="addDirection">
      <input title="Название нового направления, например «Международные»" v-model="newDirection" placeholder="Новое направление" aria-label="Новое направление" required />
      <button title="Создать направление; префиксы для него задаются в таблице">Добавить направление</button>
    </form>
  </section>

  <section class="section">
    <div class="head">
      <h2>Профили прав</h2>
      <button title="Создать профиль прав набора с лимитом длительности звонка" class="primary" @click="openProfile(null)">Добавить профиль</button>
    </div>
    <div class="card scroll">
      <table>
        <thead>
          <tr>
            <th>Профиль</th>
            <th v-for="d in directions" :key="d.id">{{ d.name }}</th>
            <th>Лимит звонка, мин</th><th>Назначен</th><th>Действия</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in profiles" :key="p.id">
            <td class="strong">{{ p.name }}</td>
            <td v-for="d in directions" :key="d.id">
              <input :title="`Разрешить звонки профиля ${p.name} на направление ${d.name}`" type="checkbox" class="chk" :checked="p.cells[d.id] === true"
                :aria-label="`${p.name}: ${d.name}`" @change="toggle(p, d, ($event.target as HTMLInputElement).checked)" />
            </td>
            <td>{{ p.max_call_seconds ? Math.round(p.max_call_seconds / 60) : "без лимита" }}</td>
            <td class="small">номеров: {{ p.extensions }}, групп: {{ p.groups }}</td>
            <td class="actions">
              <button :title="`Изменить название, описание и лимит звонка профиля ${p.name}`" class="mini" @click="openProfile(p)">Изменить</button>
              <button :title="`Удалить профиль ${p.name}: номера и группы с ним останутся без профиля`" class="mini danger" @click="removeProfile(p)">Удалить</button>
            </td>
          </tr>
          <tr v-if="!profiles.length"><td :colspan="directions.length + 4" class="muted">Профилей нет</td></tr>
        </tbody>
      </table>
    </div>
    <div class="muted small">
      Номер без профиля может звонить только на внутренние. Если профиль не задан у номера,
      берутся профили его групп, и звонок разрешён только когда разрешают все.
    </div>
  </section>

  <section class="section">
    <h2>Исключения</h2>
    <div class="muted small">Номер или префикс, который всегда разрешён или запрещён, поверх матрицы. Побеждает самый длинный.</div>
    <div class="card scroll">
      <table>
        <thead><tr><th>Номер или префикс</th><th>Для кого</th><th>Правило</th><th></th></tr></thead>
        <tbody>
          <tr v-for="x in exceptions" :key="x.id">
            <td class="mono">{{ x.pattern }}</td>
            <td>{{ x.profile_id ? profileName(x.profile_id) : "Для всех" }}</td>
            <td>{{ x.allow ? "Всегда разрешено" : "Всегда запрещено" }}</td>
            <td><button :title="`Удалить исключение ${x.pattern}: действует обычная матрица прав`" class="mini danger" @click="removeException(x)">Удалить</button></td>
          </tr>
          <tr v-if="!exceptions.length"><td colspan="4" class="muted">Исключений нет</td></tr>
        </tbody>
      </table>
    </div>
    <form class="bar" @submit.prevent="addException">
      <input title="Цифры номера или префикса, до 32 знаков, например 8800" v-model="exc.pattern" class="mono" placeholder="Номер или префикс" aria-label="Номер или префикс"
        required inputmode="numeric" pattern="[0-9]{1,32}" />
      <select title="Для какого профиля действует исключение или для всех" v-model.number="exc.profile_id" aria-label="Для кого">
        <option :value="0">Для всех</option>
        <option v-for="p in profiles" :key="p.id" :value="p.id">{{ p.name }}</option>
      </select>
      <select title="Всегда разрешить или всегда запретить совпавший номер, поверх матрицы" v-model="exc.allow" aria-label="Правило">
        <option :value="true">Всегда разрешено</option>
        <option :value="false">Всегда запрещено</option>
      </select>
      <button title="Сохранить исключение из матрицы прав">Добавить исключение</button>
    </form>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="saveProfile">
      <h2>{{ editId ? "Профиль" : "Новый профиль" }}</h2>
      <label class="field">Название
        <input title="Название профиля, до 64 знаков, например «Бухгалтерия»" v-model="pform.name" required maxlength="64" />
      </label>
      <label class="field">Описание
        <input title="Необязательное пояснение: кому подходит профиль" v-model="pform.description" />
      </label>
      <label class="field">Лимит длительности звонка, минут (пусто — без лимита)
        <input title="Максимум минут разговора; пусто — без ограничения, звонок по лимиту прерывается" v-model.number="pform.minutes" type="number" min="1" />
      </label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить профиль прав" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api, type DirectionRow, type ExceptionRow, type ProfileRow } from "../api";

const directions = ref<DirectionRow[]>([]);
const profiles = ref<ProfileRow[]>([]);
const exceptions = ref<ExceptionRow[]>([]);
const error = ref("");
const newDirection = ref("");
const exc = reactive({ pattern: "", profile_id: 0, allow: true });

const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const pform = reactive({ name: "", description: "", minutes: null as number | null });

async function load() {
  try {
    [directions.value, profiles.value, exceptions.value] = await Promise.all([
      api<DirectionRow[]>("GET", "/api/directions"),
      api<ProfileRow[]>("GET", "/api/profiles"),
      api<ExceptionRow[]>("GET", "/api/exceptions"),
    ]);
  } catch (e) {
    error.value = (e as Error).message;
  }
}
onMounted(load);

async function run(fn: () => Promise<unknown>) {
  error.value = "";
  try {
    await fn();
  } catch (e) {
    error.value = (e as Error).message;
  }
  await load();
}
const profileName = (id: number) => profiles.value.find((p) => p.id === id)?.name ?? "—";

const savePrefixes = (d: DirectionRow, text: string) =>
  run(() => api("PUT", `/api/directions/${d.id}`, {
    name: d.name, sort_order: d.sort_order,
    prefixes: text.split(/[,\s;]+/).filter(Boolean),
  }));
const addDirection = () =>
  run(async () => {
    await api("POST", "/api/directions", { name: newDirection.value, sort_order: directions.value.length + 1 });
    newDirection.value = "";
  });
const removeDirection = (d: DirectionRow) =>
  confirm(`Удалить направление «${d.name}»?`) ? run(() => api("DELETE", `/api/directions/${d.id}`)) : undefined;

const toggle = (p: ProfileRow, d: DirectionRow, value: boolean) =>
  run(() => api("PUT", `/api/profiles/${p.id}/matrix`, { cells: { [d.id]: value } }));

function openProfile(p: ProfileRow | null) {
  editId.value = p?.id ?? null;
  Object.assign(pform, {
    name: p?.name ?? "", description: p?.description ?? "",
    minutes: p?.max_call_seconds ? Math.round(p.max_call_seconds / 60) : null,
  });
  dlg.value?.showModal();
}
async function saveProfile() {
  dlgError.value = "";
  const body = {
    name: pform.name, description: pform.description || null,
    max_call_seconds: pform.minutes ? pform.minutes * 60 : null,
  };
  try {
    if (editId.value) await api("PUT", `/api/profiles/${editId.value}`, body);
    else await api("POST", "/api/profiles", body);
    dlg.value?.close();
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
const removeProfile = (p: ProfileRow) =>
  confirm(`Удалить профиль «${p.name}»?`) ? run(() => api("DELETE", `/api/profiles/${p.id}`)) : undefined;

const addException = () =>
  run(async () => {
    await api("POST", "/api/exceptions", {
      pattern: exc.pattern, allow: exc.allow, profile_id: exc.profile_id || null,
    });
    exc.pattern = "";
  });
const removeException = (x: ExceptionRow) => run(() => api("DELETE", `/api/exceptions/${x.id}`));
</script>

<style scoped>
.strong { font-weight: 500; }
.wide { width: min(320px, 100%); }
.chk { min-height: 0; width: 20px; height: 20px; }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
