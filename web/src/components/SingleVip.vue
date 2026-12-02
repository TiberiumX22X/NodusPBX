<template>
  <section class="card pad" aria-label="Общий IP телефонии">
    <h2>Общий IP телефонии</h2>
    <p class="muted small">Дополнительный адрес для телефонов на одном сервере. Основной IP и шлюз сохраняются. Для перехода с другой АТС укажите её прежний общий адрес и перенесите номера с SIP-паролями. Подключите выбранный интерфейс к нужной сети/VLAN.</p>
    <p class="muted small">«Сохранить параметры» только готовит настройку. Включайте адрес после его освобождения на всех узлах прежней АТС. Автонастройка телефонов остаётся по HTTP; прежние порт и пути загрузки нужно проверить отдельно.</p>
    <p v-if="ha" class="alert">В HA-паре общий IP управляется через «Узлы и резервирование».</p>
    <p v-if="active" role="status" class="note">Включён: <b class="mono">{{ active.address }}/{{ active.prefix }}</b> на {{ active.interface }}.</p>
    <p v-else role="status" class="muted">Общий IP выключен{{ saved ? ' · параметры сохранены' : '' }}.</p>
    <p v-if="active && !present" role="alert" class="alert">Адрес настроен, но сейчас отсутствует на интерфейсе. Проверьте сеть узла.</p>
    <p v-if="sipBind && sipBind !== '0.0.0.0'" class="alert">SIP сейчас слушает {{ sipBind }}. До перехода настройте приём SIP на общем IP (обычно «Адрес SIP» 0.0.0.0 в настройках SIP и сети) и примените настройки. Само включение IP настройки Asterisk не меняет.</p>
    <div v-if="pending" class="alert" role="status">
      <b>Проверьте регистрацию и звонки. Подтвердите изменение за {{ state?.change?.seconds_left ?? 0 }} с.</b>
      <p>Без подтверждения вернётся прежнее состояние. При выключении IP для передачи другой АТС обязательно подтвердите выключение до назначения адреса на новом сервере.</p>
      <p v-if="state?.change?.error" role="alert">Не удалось завершить изменение: {{ state.change.error }}. Проверьте состояние адреса и повторите отмену.</p>
      <div class="row">
        <button class="primary" title="Подтвердить общее сетевое изменение и сохранить его после перезагрузки" :disabled="blocked" @click="action('confirm')">Всё работает</button>
        <button title="Вернуть состояние общего IP до последнего включения или выключения" :disabled="blocked" @click="action('revert')">Отменить изменение</button>
      </div>
    </div>
    <p v-else-if="state?.change?.state === 'rolled_back'" class="note">Изменение общего IP отменено, прежнее состояние восстановлено.</p>
    <p v-if="error" role="alert" class="alert">{{ error }}</p>
    <form class="grid" @submit.prevent="save">
      <label class="field">Интерфейс
        <select v-model="draft.interface" title="Существующий интерфейс в сети телефонов; VLAN должен быть настроен заранее" :disabled="!editable">
          <option v-for="i in interfaces" :key="i.name" :value="i.name">{{ i.name }}</option>
        </select>
      </label>
      <label class="field">Общий IPv4-адрес
        <input v-model="draft.address" title="Прежний общий IP АТС, например 172.16.40.10; до включения его нужно освободить" placeholder="172.16.40.10" inputmode="decimal" required :disabled="!editable" />
      </label>
      <label class="field">Маска, бит
        <input v-model.number="draft.prefix" title="Префикс сети телефонов: 24 соответствует 255.255.255.0" type="number" min="8" max="30" required :disabled="!editable" />
      </label>
      <div class="row">
        <button type="submit" title="Сохранить параметры без назначения IP серверу и без изменения работы SSO" :disabled="!editable">Сохранить параметры</button>
        <button v-if="!active" type="button" class="primary" title="Проверить занятость IP и временно назначить его до подтверждения" :disabled="blocked || ha || pending || !saved || changed" @click="action('activate')">Включить общий IP</button>
        <button v-else type="button" class="danger" title="Убрать общий адрес с этого сервера; после проверки подтвердите выключение" :disabled="blocked || ha || pending" @click="action('deactivate')">Выключить общий IP</button>
      </div>
    </form>
    <p v-if="changed && saved" class="muted small">Сначала сохраните изменённые параметры.</p>
    <p class="muted small">При включённом общем IP изменение основной сети заблокировано. Для смены сети сначала выключите общий адрес и подтвердите это действие.</p>
  </section>
</template>

<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { api } from "../api";

interface Config { interface: string; address: string; prefix: number }
export interface VipState {
  draft?: Config; active?: Config | null;
  change?: { state: string; seconds_left?: number; error?: string };
}
const props = defineProps<{
  state?: VipState; interfaces: { name: string; addresses: { address: string; prefix: number }[] }[];
  ha: boolean; disabled: boolean; sipBind: string;
}>();
const emit = defineEmits<{ refresh: [] }>();
const draft = reactive<Config>({ interface: "", address: "", prefix: 24 });
const busy = ref(false); const error = ref("");
const saved = computed(() => props.state?.draft);
const active = computed(() => props.state?.active);
const pending = computed(() => props.state?.change?.state === "pending");
const blocked = computed(() => props.disabled || busy.value);
const editable = computed(() => !blocked.value && !props.ha && !active.value && !pending.value);
const changed = computed(() => !saved.value || draft.interface !== saved.value.interface || draft.address !== saved.value.address || draft.prefix !== saved.value.prefix);
const present = computed(() => props.interfaces.some(i => i.name === active.value?.interface && i.addresses.some(a => a.address === active.value?.address && a.prefix === active.value?.prefix)));
// Опрос статуса не перезаписывает редактируемую форму; только новое сохранённое значение.
watch(() => JSON.stringify(saved.value), () => {
  if (saved.value) Object.assign(draft, saved.value);
}, { immediate: true });
watch(() => props.interfaces, () => {
  if (!draft.interface) draft.interface = props.interfaces[0]?.name ?? "";
}, { immediate: true });

async function request(url: string, body: unknown) {
  busy.value = true; error.value = "";
  try { await api("POST", url, body); emit("refresh"); }
  catch (e) { error.value = (e as Error).message; }
  finally { busy.value = false; }
}
async function save() { await request("/api/os/vip", { ...draft }); }
async function action(name: string) {
  if (name === "activate" && !confirm(`Включить ${saved.value?.address}? Адрес должен быть освобождён на ВСЕХ узлах прежней АТС. Телефоны начнут подключаться к Nodus. После проверки подтвердите изменение.`)) return;
  if (name === "deactivate" && !confirm("Выключить общий IP? Связь телефонов с Nodus прервётся. Подтвердите выключение до передачи адреса другой АТС, иначе автооткат вернёт его на Nodus.")) return;
  await request(`/api/os/vip/${name}`, { confirm: true });
}
</script>

<style scoped>
.small { font-size: 0.85rem; }
.grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 12px; align-items: end; }
.grid .row { grid-column: 1 / -1; flex-wrap: wrap; }
</style>
