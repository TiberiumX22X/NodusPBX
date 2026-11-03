<template>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>
  <div v-if="notice" role="status" class="ok-note">{{ notice }}</div>
  <section class="panel">
    <div class="setting-line">
      <span class="muted">Внешняя система получает POST с JSON в начале, при ответе и в конце каждого звонка; тело подписано секретом (заголовок X-Nodus-Signature).</span>
      <button title="Добавить получателя событий звонков" class="primary" @click="openDlg(null)">Добавить получателя</button>
    </div>
  </section>
  <section class="card scroll">
    <table>
      <thead><tr><th>Название</th><th>Адрес</th><th>События</th><th>Состояние</th><th>Действия</th></tr></thead>
      <tbody>
        <tr v-for="h in rows" :key="h.id">
          <td class="strong">{{ h.name }}</td>
          <td class="mono">{{ h.url }}</td>
          <td>{{ h.events.map((e) => EV[e]).join(", ") }}</td>
          <td>
            <span v-if="!h.enabled" class="muted">Выключен</span>
            <span v-else-if="h.last_error" class="bad" :title="h.last_error">Ошибка</span>
            <span v-else-if="h.last_ok_at">Работает</span>
            <span v-else class="muted">Ещё не отправлял</span>
          </td>
          <td class="actions">
            <button :title="`Отправить пробное событие получателю ${h.name}`" class="mini" @click="test(h)">Проверить</button>
            <button :title="`Изменить получателя ${h.name}`" class="mini" @click="openDlg(h)">Изменить</button>
            <button :title="`Удалить получателя ${h.name}`" class="mini danger" @click="remove(h)">Удалить</button>
          </td>
        </tr>
        <tr v-if="!rows.length"><td colspan="5" class="muted">Получателей нет</td></tr>
      </tbody>
    </table>
  </section>

  <dialog ref="dlg" class="dlg" @close="dlgError = ''">
    <form class="form" @submit.prevent="save">
      <h2>{{ editId ? "Получатель событий звонков" : "Новый получатель" }}</h2>
      <label class="field">Название
        <input title="Понятное имя, например название внешней системы" v-model="form.name" required maxlength="128" />
      </label>
      <label class="field">Адрес
        <input title="Куда отправлять события: http:// или https:// и адрес приёма" v-model="form.url" required placeholder="https://crm.local/nodus" />
      </label>
      <label class="field">Секрет подписи
        <input title="Общий секрет для проверки подписи; пусто — оставить прежний, «-» — убрать подпись" v-model="form.secret" type="password" autocomplete="new-password" :placeholder="editHas ? 'Задан: пусто — не менять, «-» — убрать' : 'Необязательно'" />
      </label>
      <fieldset class="chips">
        <legend>События</legend>
        <label v-for="(t, k) in EV" :key="k" class="check"><input :title="`Отправлять событие «${t}»`" type="checkbox" :value="k" v-model="form.events" /> {{ t }}</label>
      </fieldset>
      <label class="check"><input title="Выключенный получатель событий не получает" type="checkbox" v-model="form.enabled" /> Включён</label>
      <div v-if="dlgError" role="alert" class="alert">{{ dlgError }}</div>
      <div class="row">
        <button title="Закрыть окно без сохранения изменений" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Сохранить получателя" class="primary">Сохранить</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { api } from "../api";

interface Hook { id: number; name: string; url: string; events: string[]; enabled: boolean; has_secret: boolean; last_ok_at: string | null; last_error: string | null }
const EV: Record<string, string> = { started: "Начало", answered: "Ответ", ended: "Конец" };
const rows = ref<Hook[]>([]);
const error = ref("");
const notice = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const dlgError = ref("");
const editId = ref<number | null>(null);
const editHas = ref(false);
const form = reactive({ name: "", url: "", secret: "", events: ["started", "answered", "ended"] as string[], enabled: true });

async function load() {
  try { rows.value = await api<Hook[]>("GET", "/api/call-webhooks"); } catch (e) { error.value = (e as Error).message; }
}
onMounted(load);
function openDlg(h: Hook | null) {
  editId.value = h?.id ?? null;
  editHas.value = !!h?.has_secret;
  Object.assign(form, h ? { name: h.name, url: h.url, secret: "", events: [...h.events], enabled: h.enabled }
    : { name: "", url: "", secret: "", events: ["started", "answered", "ended"], enabled: true });
  dlgError.value = "";
  dlg.value?.showModal();
}
async function save() {
  try {
    const body = { ...form, secret: form.secret || null };
    if (editId.value) await api("PUT", `/api/call-webhooks/${editId.value}`, body);
    else await api("POST", "/api/call-webhooks", body);
    dlg.value?.close();
    notice.value = "Получатель сохранён";
    await load();
  } catch (e) {
    dlgError.value = (e as Error).message;
  }
}
async function remove(h: Hook) {
  if (!confirm(`Удалить получателя «${h.name}»?`)) return;
  try { await api("DELETE", `/api/call-webhooks/${h.id}`); } catch (e) { error.value = (e as Error).message; }
  await load();
}
async function test(h: Hook) {
  error.value = ""; notice.value = "";
  const r = await api<{ ok: boolean; error: string | null }>("POST", `/api/call-webhooks/${h.id}/test`);
  if (r.ok) notice.value = `Получатель «${h.name}» принял пробное событие`;
  else error.value = `Получатель «${h.name}»: ${r.error}`;
  await load();
}
</script>

<style scoped>
.chips { border: 0; padding: 0; display: flex; flex-wrap: wrap; gap: 8px 16px; }
.check { display: inline-flex; gap: 6px; align-items: center; }
.bad { color: #c0392b; }
</style>
