<template>
  <header class="head">
    <div>
      <h1>Антифрод</h1>
      <div class="muted sub">Защита от подозрительных входящих вызовов</div>
    </div>
  </header>
  <div v-if="error" role="alert" class="alert">{{ error }}</div>

  <section v-if="sum" class="card pad mode" aria-label="Режим работы">
    <div class="line">
      <h2>Режим работы</h2>
      <span class="pill">{{ sum.mode === "observe" ? "Наблюдение" : "Блокировка" }}</span>
      <button title="Показать или скрыть переключатель режима и срока наблюдения" v-if="can('settings.edit')" class="mini" @click="modeOpen = !modeOpen">{{ modeOpen ? "Скрыть" : "Изменить режим" }}</button>
    </div>
    <p class="muted">
      {{ sum.mode === "observe"
        ? `Наблюдение ${sum.observe_days} суток: только метка и событие в ленте, вызов не отклоняется.`
        : "Блокировка: вызовы по сработавшим правилам отклоняются, событие попадает в ленту." }}
    </p>
    <div v-if="sum.mode === 'observe'" class="line">
      <span>Осталось суток: <b>{{ sum.days_left }}</b> из {{ sum.observe_days }}</span>
      <button title="Перезапустить отсчёт периода наблюдения с полного срока" v-if="can('antifraud.manage')" class="mini" @click="restart">Начать заново</button>
    </div>
  </section>

  <SettingsForm v-if="modeOpen && can('settings.edit')" :fields="FRAUD_FIELDS" :lead="FRAUD_LEAD" save-title="Сохранить режим антифрода и срок наблюдения" @saved="load" />

  <section v-if="sum" class="kpis">
    <div class="card kpi"><div class="muted small">Подозрительных за сутки</div><div class="val">{{ sum.suspicious_24h }}</div></div>
    <div class="card kpi"><div class="muted small">Помечено или отклонено</div><div class="val">{{ sum.marked_24h }}</div></div>
    <div class="card kpi"><div class="muted small">Жалоб сотрудников</div><div class="val">{{ sum.complaints_24h }}</div></div>
    <div class="card kpi"><div class="muted small">Номеров в списках</div><div class="val">{{ sum.list_entries }}</div></div>
  </section>

  <div class="tabs" role="tablist">
    <button :title="TAB_TIPS[t.id]" v-for="t in tabs" :key="t.id" role="tab" :aria-selected="tab === t.id"
      :class="['tab', { on: tab === t.id }]" @click="tab = t.id">{{ t.title }}</button>
  </div>

  <section v-if="tab === 'feed'" class="card scroll">
    <table>
      <thead><tr><th>Время</th><th>Номер звонившего</th><th>Кому</th><th>Имя адресата</th><th>Сигнал</th><th>Действие</th><th></th></tr></thead>
      <tbody>
        <template v-for="e in events" :key="e.id">
        <tr>
          <td class="mono small nowrap">{{ when(e.occurred_at) }}</td>
          <td class="mono">{{ e.caller }}</td>
          <td class="mono">{{ e.callee }}</td>
          <td>{{ e.callee_name || "—" }}</td>
          <td>{{ e.signals.map((s) => s.title.split(":")[0]).join(", ") }}</td>
          <td>{{ ACTIONS[e.action] }}</td>
          <td class="actions">
            <button v-if="e.recording_id && can('recordings.listen')" :title="`Послушать запись разговора с номером ${e.caller}, чтобы решить, мошенник это или нет`" class="mini" :aria-label="`Слушать запись звонка ${e.caller}`" @click="playing = playing === e.id ? null : e.id">{{ playing === e.id ? "Закрыть запись" : "Слушать запись" }}</button>
            <template v-if="!e.resolution && can('antifraud.manage')">
              <button :title="`Добавить номер ${e.caller} в чёрный список: его вызовы будут отклоняться`" class="mini" @click="resolve(e, 'black')">Это мошенник</button>
              <button :title="`Добавить номер ${e.caller} в белый список: вызовы больше не блокируются`" class="mini" @click="resolve(e, 'white')">В белый список</button>
            </template>
            <span v-else-if="e.resolution" class="muted">{{ e.resolution === "blacklisted" ? "В чёрном списке" : "В белом списке" }}</span>
          </td>
        </tr>
        <tr v-if="playing === e.id && e.recording_id" class="player">
          <td colspan="7">
            <audio controls autoplay preload="none" :src="`/api/recordings/${e.recording_id}/audio`"></audio>
            <span class="muted small"> Послушали? Решите справа: «Это мошенник» или «В белый список».</span>
          </td>
        </tr>
        </template>
        <tr v-if="!events.length"><td colspan="7" class="muted">Событий нет</td></tr>
      </tbody>
    </table>
  </section>

  <section v-else-if="tab === 'rules'" class="card scroll">
    <table>
      <thead><tr><th>Условие</th><th>Окно</th><th>Порог</th><th>Включено</th><th></th></tr></thead>
      <tbody>
        <tr v-for="r in drafts" :key="r.code">
          <td>{{ r.title }}</td>
          <td>
            <label v-if="r.hasWindow" class="inl">
              <input title="Длина интервала подсчёта вызовов; для жалоб — в сутках, для остальных — в минутах" v-model.number="r.window" type="number" min="1" :aria-label="`Окно: ${r.title}`" />
              {{ r.code === "complaints" ? "суток" : "мин" }}
            </label>
            <div v-if="r.code === 'out_burst'" class="burst">
              <label class="field">Готовый вариант
                <select title="Готовые сочетания окна и лимита; после выбора числа можно поправить вручную" :value="presetOf(r)" aria-label="Готовый вариант лимита" @change="applyPreset(r, ($event.target as HTMLSelectElement).value)">
                  <option v-for="p in PRESETS" :key="p.id" :value="p.id" :title="p.tip">{{ p.title }}</option>
                  <option value="custom">Свои числа</option>
                </select>
              </label>
              <label class="field">Что считать
                <select title="Какие исходящие считаются: только за рубеж, за рубеж и платные 8-809 или ещё и на мобильные" v-model="r.scope" aria-label="Что считать">
                  <option value="international">Только за рубеж</option>
                  <option value="intl_premium">За рубеж и платные 8-809</option>
                  <option value="paid">За рубеж, платные и мобильные</option>
                </select>
              </label>
              <label class="field">Не ограничивать добавочные
                <input title="Номера добавочных через пробел или запятую, которым звонить за рубеж можно без лимита, например отдел закупок" v-model="r.exempt" class="mono" placeholder="например 1005 1006" aria-label="Добавочные без лимита" />
              </label>
              <p class="muted small">Следующий вызов после лимита отклоняется в режиме блокировки и только помечается в режиме наблюдения.</p>
            </div>
            <div v-else-if="r.code === 'pattern'" class="pat">
              <label class="field">Префиксы и маски, по одному в строке
                <textarea title="Начала номеров или маски, по одному в строке; вызовы с совпадением считаются подозрительными" v-model="r.patterns" rows="3" class="mono" aria-label="Префиксы паттерна"></textarea>
              </label>
              <div class="inl">
                с <input title="Час суток от 0 до 23, с которого действует правило" v-model.number="r.hour_from" type="number" min="0" max="23" aria-label="Час начала" />
                до <input title="Час суток от 0 до 23, до которого действует правило" v-model.number="r.hour_to" type="number" min="0" max="23" aria-label="Час конца" /> ч
              </div>
            </div>
            <span v-else class="muted">не задаётся</span>
          </td>
          <td>
            <label v-if="r.hasWindow" class="inl">
              <input title="Сколько вызовов или сотрудников в окне делает правило сработавшим" v-model.number="r.threshold" type="number" min="1" :aria-label="`Порог: ${r.title}`" />
              {{ r.code === "complaints" ? "сотрудников" : r.code === "out_burst" ? "вызовов разрешено" : "вызовов" }}
            </label>
            <label v-else-if="r.code === 'pattern'" class="inl">
              до <input title="Максимальная длительность вызова в секундах, при которой он считается подозрительным" v-model.number="r.max_duration" type="number" min="0" aria-label="Длительность" /> с
            </label>
            <span v-else class="muted">не задаётся</span>
          </td>
          <td>
            <button :title="`Включить или выключить правило «${r.title}»; изменение применяется сразу`" role="switch" :aria-checked="r.enabled" :aria-label="`Правило: ${r.title}`" class="mini"
              :disabled="!can('antifraud.manage')" @click="r.enabled = !r.enabled; saveRule(r)">
              {{ r.enabled ? "Вкл" : "Выкл" }}</button>
          </td>
          <td><button :title="`Сохранить окно и порог правила «${r.title}»`" v-if="can('antifraud.manage')" class="mini" @click="saveRule(r)">Сохранить</button></td>
        </tr>
      </tbody>
    </table>
    <p class="muted small pad">Стартовые значения: их уточняют после замеров на реальном трафике.</p>
  </section>

  <ListsView v-else-if="tab === 'lists'" embedded />
  <NumberplanTab v-else-if="tab === 'numbers'" />

  <section v-else class="props">
    <div v-for="p in proposals" :key="p.caller" class="card pad">
      <div class="mono strong">{{ p.caller }}</div>
      <div>Жалобы {{ p.complaints }} разных сотрудников за {{ p.window_days }} сут.</div>
      <div class="muted small">Добавочные: <span class="mono">{{ p.extensions.join(", ") }}</span> · последняя {{ when(p.last) }}</div>
      <div v-if="can('antifraud.manage')" class="bar left">
        <button :title="`Добавить номер ${p.caller} в чёрный список: его вызовы будут отклоняться`" class="primary" @click="accept(p)">В чёрный список</button>
        <button :title="`Отклонить предложение по номеру ${p.caller}; номер заблокирован не будет`" @click="dismiss(p)">Отклонить</button>
      </div>
    </div>
    <p v-if="!proposals.length" class="muted">Предложений нет</p>
  </section>

  <footer class="foot">
    <div class="muted small">Белый список выше чёрного: номер из белого списка не будет отклонён, даже если совпал с правилом или чёрным списком.</div>
    <button title="Сформировать CSV со всеми данными антифрода по одному номеру" @click="openReport">Выгрузить данные по номеру</button>
  </footer>

  <dialog ref="dlg" class="dlg">
    <form class="form" @submit.prevent="download">
      <h2>Данные по номеру</h2>
      <label class="field">Номер
        <input title="Номер звонившего, по которому нужна выгрузка, цифрами" v-model="reportNumber" required class="mono" inputmode="tel" />
      </label>
      <div class="row">
        <button title="Закрыть окно без выгрузки" type="button" @click="dlg?.close()">Отмена</button>
        <button title="Скачать данные по номеру файлом CSV" class="primary">Скачать CSV</button>
      </div>
    </form>
  </dialog>
</template>

<script setup lang="ts">
import { when } from "../format";
import { computed, onMounted, reactive, ref } from "vue";
import { api, type FraudEventRow, type FraudProposal, type FraudRuleRow, type FraudSummary } from "../api";
import { can } from "../session";
import SettingsForm from "../components/SettingsForm.vue";
import { FRAUD_FIELDS, FRAUD_LEAD } from "../settingsFields";
import ListsView from "./ListsView.vue";
import NumberplanTab from "./NumberplanTab.vue";

const TAB_TIPS: Record<string, string> = {
  feed: "Подозрительные вызовы с сигналами и принятым действием",
  rules: "Условия срабатывания антифрода: окна, пороги, включение",
  props: "Номера, которые предлагается заблокировать по жалобам сотрудников",
  lists: "Номера и маски, которые всегда блокируются или всегда разрешены; белый список выше чёрного",
  numbers: "Проверка кода номера, волны автодозвона, реестр Россвязи и разбор журнала звонков",
};
const ACTIONS = { observed: "Зафиксировано", marked: "Метка «[Подозрительный]»", rejected: "Отклонён" };
interface Draft {
  code: string; title: string; enabled: boolean; hasWindow: boolean; window: number | null;
  threshold: number | null; patterns: string; hour_from: number; hour_to: number; max_duration: number;
  scope: string; exempt: string;
}

// Готовые лимиты исходящих за рубеж и на платные номера с одного добавочного (окно в минутах)
const PRESETS = [
  { id: "strict", title: "Строго: 3 вызова за час", window: 60, threshold: 3, tip: "Для офиса, где за рубеж почти не звонят" },
  { id: "office", title: "Обычный офис: 5 вызовов за час (рекомендуется)", window: 60, threshold: 5, tip: "Хватает для обычной работы, перебор виден сразу" },
  { id: "free", title: "Свободно: 10 вызовов за час", window: 60, threshold: 10, tip: "Для отделов, которые регулярно звонят партнёрам за границу" },
  { id: "day", title: "Суточный лимит: 15 вызовов за сутки", window: 1440, threshold: 15, tip: "Вместо часового окна: общий потолок на день" },
];
const presetOf = (r: Draft) => PRESETS.find((p) => p.window === r.window && p.threshold === r.threshold)?.id ?? "custom";
function applyPreset(r: Draft, id: string) {
  const p = PRESETS.find((x) => x.id === id);
  if (p) { r.window = p.window; r.threshold = p.threshold; }
}

const sum = ref<FraudSummary | null>(null);
const events = ref<FraudEventRow[]>([]);
const playing = ref<number | null>(null);
const proposals = ref<FraudProposal[]>([]);
const drafts = ref<Draft[]>([]);
const tab = ref("feed");
const modeOpen = ref(false);
const error = ref("");
const dlg = ref<HTMLDialogElement | null>(null);
const reportNumber = ref("");

const tabs = computed(() => [
  { id: "feed", title: "Лента" },
  { id: "rules", title: "Правила" },
  { id: "props", title: `Предложения (${proposals.value.length})` },
  { id: "lists", title: "Чёрный и белый список" },
  { id: "numbers", title: "Номера и волны" },
]);


function toDraft(r: FraudRuleRow): Draft {
  const div = r.code === "complaints" ? 86400 : 60;
  return {
    code: r.code, title: r.title, enabled: r.enabled, hasWindow: r.window_seconds !== null,
    window: r.window_seconds === null ? null : Math.round(r.window_seconds / div), threshold: r.threshold,
    patterns: (r.params.patterns ?? []).join("\n"), hour_from: r.params.hour_from ?? 0,
    hour_to: r.params.hour_to ?? 0, max_duration: r.params.max_duration ?? 0,
    scope: r.params.scope ?? "intl_premium", exempt: (r.params.exempt ?? []).join(" "),
  };
}

async function load() {
  error.value = "";
  try {
    [sum.value, events.value, proposals.value] = await Promise.all([
      api<FraudSummary>("GET", "/api/antifraud/summary"),
      api<FraudEventRow[]>("GET", "/api/antifraud/events"),
      api<FraudProposal[]>("GET", "/api/antifraud/proposals"),
    ]);
    drafts.value = (await api<FraudRuleRow[]>("GET", "/api/antifraud/rules")).map(toDraft).map((d) => reactive(d));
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
const restart = () => run(() => api("POST", "/api/antifraud/restart-observation"));
const resolve = (e: FraudEventRow, to: string) => run(() => api("POST", `/api/antifraud/events/${e.id}/resolve`, { to }));
const accept = (p: FraudProposal) => run(() => api("POST", "/api/antifraud/proposals/accept", { caller: p.caller }));
const dismiss = (p: FraudProposal) => run(() => api("POST", "/api/antifraud/proposals/dismiss", { caller: p.caller }));
function saveRule(r: Draft) {
  const div = r.code === "complaints" ? 86400 : 60;
  const body: Record<string, unknown> = { enabled: r.enabled };
  if (r.hasWindow) {
    body.window_seconds = r.window === null ? null : r.window * div;
    body.threshold = r.threshold;
  }
  if (r.code === "pattern") {
    body.params = {
      patterns: r.patterns.split("\n").map((x) => x.trim()).filter(Boolean),
      hour_from: r.hour_from, hour_to: r.hour_to, max_duration: r.max_duration,
    };
  }
  if (r.code === "out_burst") {
    body.params = { scope: r.scope, exempt: r.exempt.split(/[\s,;]+/).filter(Boolean) };
  }
  return run(() => api("PUT", `/api/antifraud/rules/${r.code}`, body));
}
function openReport() {
  reportNumber.value = "";
  dlg.value?.showModal();
}
function download() {
  location.href = `/api/antifraud/number-report.csv?number=${encodeURIComponent(reportNumber.value)}`;
  dlg.value?.close();
}
</script>

<style scoped>
.mode { gap: 8px; }
.mode h2 { margin: 0; font-size: 16px; }
.pill { padding: 4px 12px; border-radius: 16px; background: var(--soft); color: var(--primary); font-weight: 600; }
.kpis { display: flex; flex-wrap: wrap; gap: 12px; }
.kpi { flex: 1 1 180px; padding: 16px; }
.val { font-size: 28px; font-weight: 600; color: var(--head); }
.actions { display: flex; flex-wrap: wrap; gap: 6px; }
.inl { display: flex; align-items: center; gap: 6px; }
.inl input { width: 80px; }
.pat, .burst { display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }
.burst { max-width: 320px; }
.burst select, .burst input { width: 100%; box-sizing: border-box; }
td .mini { white-space: nowrap; }
.props { display: flex; flex-wrap: wrap; gap: 12px; }
.props .card { flex: 1 1 280px; display: flex; flex-direction: column; gap: 8px; }
.strong { font-weight: 600; }
.bar.left { justify-content: flex-start; }
.foot { display: flex; flex-wrap: wrap; gap: 12px; justify-content: space-between; align-items: center; }
</style>
