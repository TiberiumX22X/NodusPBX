<template>
  <div class="np">
    <p v-if="error" class="error" role="alert">{{ error }}</p>

    <section class="card pad">
      <h3>Правила</h3>
      <p class="muted small">
        «Несуществующий номер» отличает мошенников по коду: в России нет номеров на 0, 1, 2, 5, 6, а коды зон и
        операторов выдаёт Россвязь. Казахстан (+7 7xx) и другие страны не считаются ошибкой.
      </p>
      <div v-if="bad" class="grp">
        <label class="inl">Номера других стран:
          <select title="Что делать со звонками из других стран: пропускать как обычные или только помечать в ленте" v-model="foreign" aria-label="Номера других стран">
            <option value="pass">пропускать</option>
            <option value="signal">помечать в ленте (не блокировать)</option>
          </select>
        </label>
        <label class="inl">
          <input title="Включить проверку кода номера: звонки с несуществующих номеров попадают в ленту" v-model="bad.enabled" type="checkbox" aria-label="Правило: несуществующий номер" />
          Проверять код номера
        </label>
        <button v-if="canManage" title="Сохранить настройки проверки кода номера" class="mini" @click="saveBad">Сохранить</button>
      </div>
      <div v-if="wave" class="grp">
        <label class="inl">Волна: от
          <input title="Сколько разных звонящих за окно считается волной автодозвона" v-model.number="wave.threshold" type="number" min="1" aria-label="Звонящих в волне" /> звонящих
        </label>
        <label class="inl">на
          <input title="Не меньше стольких разных добавочных должны быть набраны за окно" v-model.number="minCallees" type="number" min="1" aria-label="Разных добавочных" /> добавочных
        </label>
        <label class="inl">за
          <input title="Длина окна подсчёта в минутах" v-model.number="waveMinutes" type="number" min="1" aria-label="Окно волны, минут" /> мин
        </label>
        <label class="inl">
          <input title="Если включено, в режиме блокировки вызовы во время волны отклоняются; иначе только помечаются" v-model="waveReject" type="checkbox" aria-label="Блокировать во время волны" />
          блокировать (иначе только помечать)
        </label>
        <label class="inl">
          <input title="Включить обнаружение волн автодозвона" v-model="wave.enabled" type="checkbox" aria-label="Правило: волна" />
          Включено
        </label>
        <button v-if="canManage" title="Сохранить настройки обнаружения волн" class="mini" @click="saveWave">Сохранить</button>
      </div>
    </section>

    <section class="card pad">
      <h3>План нумерации</h3>
      <p v-if="st" class="small">
        <template v-if="st.loaded">Реестр Россвязи загружен: кодов {{ st.codes }}, диапазонов {{ st.ranges }}<span v-if="st.loaded_at">, {{ when(st.loaded_at) }}</span>.</template>
        <template v-else>Реестр не загружен: работает встроенный список из {{ st.builtin_codes }} кодов зон (по реестру Россвязи на октябрь 2026), мобильные коды 9xx считаются верными.</template>
      </p>
      <p class="muted small">
        Для точной проверки (в том числе выдан ли номеру диапазон) загрузите открытые данные Россвязи: файлы ABC-3xx,
        ABC-4xx, ABC-8xx и DEF-9xx, по одному.
      </p>
      <div v-if="canManage" class="grp">
        <input ref="regFile" title="Файл реестра Россвязи в формате CSV: ABC-3xx, ABC-4xx, ABC-8xx или DEF-9xx" type="file" accept=".csv,text/csv" aria-label="Файл реестра" />
        <label class="inl">
          <input title="Убрать ранее загруженные диапазоны и оставить только этот файл" v-model="replace" type="checkbox" aria-label="Заменить загруженное" />
          заменить загруженное
        </label>
        <button title="Загрузить выбранный файл реестра" class="primary" @click="uploadRegistry">Загрузить</button>
        <button v-if="st?.loaded" title="Удалить загруженный реестр и вернуться к встроенному списку кодов" @click="clearRegistry">Удалить реестр</button>
      </div>
      <p v-if="uploaded" role="status" class="ok small">{{ uploaded }}</p>
      <table v-if="st?.files?.length" class="files small" aria-label="Загруженные файлы реестра">
        <thead><tr><th>Файл</th><th>Коды</th><th>Строк</th><th>Пропущено</th><th>Загружен</th></tr></thead>
        <tbody>
          <tr v-for="f in st.files" :key="f.name">
            <td class="mono">{{ f.name }}</td><td>{{ f.codes }}</td><td>{{ f.rows }}</td><td>{{ f.skipped }}</td><td>{{ when(f.at) }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else-if="st && !st.loaded" class="muted small">Файлы пока не загружены.</p>
      <form class="grp" @submit.prevent="check">
        <label class="inl">Проверить номер:
          <input title="Номер звонившего в любом виде: 8…, +7…, 10 цифр или международный" v-model="num" class="mono" inputmode="tel" aria-label="Номер для проверки" />
        </label>
        <button title="Показать, существует ли такой номер и к какой стране относится" type="submit">Проверить</button>
        <span v-if="res" :class="res.valid ? 'ok' : 'error'">{{ res.e164 || "—" }}: {{ res.valid ? "верный" : "несуществующий" }}, {{ res.reason }}</span>
      </form>
    </section>

    <section class="card pad">
      <h3>Разбор журнала звонков</h3>
      <p class="muted small">
        Загрузите выгрузку журнала звонков из Yeastar (CSV). Ничего не блокируется и не сохраняется: вы увидите, кого
        отметили бы правила.
      </p>
      <div class="grp">
        <input ref="cdrFile" title="Выгрузка журнала звонков из Yeastar в формате CSV" type="file" accept=".csv,text/csv" aria-label="Файл журнала звонков" />
        <button title="Разобрать журнал звонков и показать подозрительные номера" class="primary" @click="reviewCdr">Разобрать</button>
        <button v-if="rev && rev.rows.length" title="Скачать таблицу подозрительных звонков файлом CSV" @click="downloadCsv">Скачать CSV</button>
      </div>
      <div v-if="rev" class="rev">
        <p>
          Звонков: {{ rev.total }}. Несуществующих номеров: {{ rev.bad_numbers }}. Звонков внутри волн: {{ rev.waves }}.
          <span v-for="(n, k) in rev.counts" :key="k" class="pill">{{ k }}: {{ n }}</span>
        </p>
        <div class="grp flt">
          <label class="field">Вывод
            <select title="Показать только звонки с выбранным выводом разбора" v-model="fv">
              <option value="">Любой</option>
              <option v-for="(n, k) in rev.counts" :key="k" :value="k">{{ k }} ({{ n }})</option>
            </select>
          </label>
          <label class="field">Номер или адресат
            <input title="Часть номера звонившего или того, кому звонили" v-model="fq" class="mono" placeholder="часть номера" @keydown.enter="rpage = 0" />
          </label>
          <label class="field">Ответ
            <select title="Были ли звонки отвечены" v-model="fa">
              <option value="">Любой</option><option value="yes">Отвечены</option><option value="no">Не отвечены</option>
            </select>
          </label>
          <label class="field">На странице
            <select title="Сколько звонков показывать на одной странице" v-model.number="rsize">
              <option v-for="n in [20, 50, 100, 200]" :key="n" :value="n">{{ n }}</option>
            </select>
          </label>
          <button title="Сбросить фильтры и сортировку" @click="resetRev">Сбросить</button>
        </div>
        <div class="scroll">
          <table>
            <thead><tr>
              <th v-for="c in COLS" :key="c.key"><button :title="`Сортировать по столбцу «${c.title}»; повторное нажатие меняет направление`" class="sorter" @click="sortBy(c.key)">{{ c.title }}{{ sk === c.key ? (sd > 0 ? " ▲" : " ▼") : "" }}</button></th>
              <th v-if="canManage">Решение</th>
            </tr></thead>
            <tbody>
              <tr v-for="(r, i) in pageRows" :key="i">
                <td class="mono small nowrap">{{ r.time }}</td>
                <td class="mono">{{ r.caller }}</td>
                <td>{{ r.callee }}<span v-if="r.name" class="muted"> {{ r.name }}</span></td>
                <td>{{ r.answered ? "да, " + r.talk : "нет" }}</td>
                <td>{{ r.flags.join("; ") }}</td>
                <td>{{ r.verdict }}</td>
                <td v-if="canManage" class="nowrap">
                  <span v-if="decided[r.caller]" class="muted small">{{ decided[r.caller] }}</span>
                  <template v-else>
                    <button :title="`Добавить номер ${r.caller} в чёрный список: его вызовы будут отклоняться`" class="mini" @click="decide(r.caller, 'black')">Заблокировать</button>
                    <button :title="`Добавить номер ${r.caller} в белый список: вызовы не будут блокироваться`" class="mini" @click="decide(r.caller, 'white')">Пропускать</button>
                  </template>
                </td>
              </tr>
              <tr v-if="!pageRows.length"><td :colspan="canManage ? 7 : 6" class="muted">{{ rev.rows.length ? "По этим условиям звонков нет" : "Подозрительных звонков не найдено" }}</td></tr>
            </tbody>
          </table>
        </div>
        <div class="grp muted small">
          Найдено: {{ filtered.length }} из {{ rev.rows.length }}
          <button title="Предыдущая страница" class="mini" :disabled="rpage === 0" @click="rpage--">Назад</button>
          <button title="Следующая страница" class="mini" :disabled="(rpage + 1) * rsize >= filtered.length" @click="rpage++">Дальше</button>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { when } from "../format";
import { computed, onMounted, reactive, ref, watch } from "vue";
import { api, upload, type CdrReview, type FraudRuleRow, type NumberCheck, type NumberplanStatus } from "../api";
import { can } from "../session";

const canManage = computed(() => can("antifraud.manage"));
const error = ref("");
const st = ref<NumberplanStatus | null>(null);
const bad = ref<FraudRuleRow | null>(null);
const wave = ref<FraudRuleRow | null>(null);
const foreign = ref<"pass" | "signal">("pass");
const minCallees = ref(10);
const waveMinutes = ref(10);
const waveReject = ref(false);
const replace = ref(false);
const num = ref("");
const res = ref<NumberCheck | null>(null);
const rev = ref<CdrReview | null>(null);
const regFile = ref<HTMLInputElement | null>(null);
const uploaded = ref("");
const cdrFile = ref<HTMLInputElement | null>(null);


async function load() {
  try {
    st.value = await api<NumberplanStatus>("GET", "/api/antifraud/numberplan");
    const rules = await api<FraudRuleRow[]>("GET", "/api/antifraud/rules");
    const b = rules.find((r) => r.code === "bad_number");
    const w = rules.find((r) => r.code === "wave");
    bad.value = b ? reactive(b) : null;
    wave.value = w ? reactive(w) : null;
    foreign.value = bad.value?.params.foreign_policy ?? "pass";
    minCallees.value = wave.value?.params.min_callees ?? 10;
    waveReject.value = wave.value?.params.reject ?? false;
    waveMinutes.value = Math.round((wave.value?.window_seconds ?? 600) / 60);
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
}
const saveBad = () => run(async () => {
  await api("PUT", "/api/antifraud/rules/bad_number", { enabled: bad.value!.enabled, params: { foreign_policy: foreign.value } });
  await load();
});
const saveWave = () => run(async () => {
  await api("PUT", "/api/antifraud/rules/wave", {
    enabled: wave.value!.enabled, window_seconds: waveMinutes.value * 60, threshold: wave.value!.threshold,
    params: { min_callees: minCallees.value, reject: waveReject.value },
  });
  await load();
});
const uploadRegistry = () => run(async () => {
  const f = regFile.value?.files?.[0];
  if (!f) throw new Error("Выберите файл реестра");
  const r = await upload<{ added: number; skipped: number; file: string }>(
    `/api/antifraud/numberplan?name=${encodeURIComponent(f.name)}&replace=${replace.value}`, f, "POST");
  if (regFile.value) regFile.value.value = "";
  uploaded.value = `Загружен файл «${r.file}»: добавлено строк ${r.added}, пропущено ${r.skipped}.`;
  await load();
});
const clearRegistry = () => run(async () => {
  await api("DELETE", "/api/antifraud/numberplan");
  uploaded.value = "";
  await load();
});
const check = () => run(async () => {
  res.value = await api<NumberCheck>("GET", `/api/antifraud/numberplan/check?number=${encodeURIComponent(num.value)}`);
});
// ---- таблица разбора: фильтры, сортировка, страницы (всё в браузере, до 5000 строк) ----
type RevRow = CdrReview["rows"][number];
const COLS: { key: keyof RevRow; title: string }[] = [
  { key: "time", title: "Время" }, { key: "caller", title: "Номер" }, { key: "callee", title: "Кому" },
  { key: "answered", title: "Ответ" }, { key: "flags", title: "Признаки" }, { key: "verdict", title: "Вывод" },
];
const fv = ref("");
const fq = ref("");
const fa = ref("");
const rsize = ref(50);
const rpage = ref(0);
const sk = ref<keyof RevRow | "">("");
const sd = ref(1);
const decided = reactive<Record<string, string>>({});
const filtered = computed(() => {
  const q = fq.value.trim();
  let rows = (rev.value?.rows ?? []).filter((r) =>
    (!fv.value || r.verdict === fv.value)
    && (!q || r.caller.includes(q) || r.callee.includes(q))
    && (!fa.value || (fa.value === "yes") === r.answered));
  if (sk.value) {
    const k = sk.value;
    const val = (r: RevRow) => (k === "flags" ? r.flags.join("; ") : (r[k] as string | boolean));
    rows = [...rows].sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * sd.value);
  }
  return rows;
});
const pageRows = computed(() => filtered.value.slice(rpage.value * rsize.value, (rpage.value + 1) * rsize.value));
watch([fv, fq, fa, rsize], () => { rpage.value = 0; });
function sortBy(k: keyof RevRow) {
  if (sk.value === k) sd.value = -sd.value;
  else { sk.value = k; sd.value = 1; }
  rpage.value = 0;
}
function resetRev() { fv.value = ""; fq.value = ""; fa.value = ""; sk.value = ""; sd.value = 1; rpage.value = 0; }
const decide = (caller: string, to: "black" | "white") => run(async () => {
  await api("POST", "/api/number-lists", {
    list_kind: to, pattern: caller, comment: "Из разбора журнала звонков",
  });
  decided[caller] = to === "black" ? "В чёрном списке" : "В белом списке";
});
const reviewCdr = () => run(async () => {
  const f = cdrFile.value?.files?.[0];
  if (!f) throw new Error("Выберите файл журнала звонков");
  rev.value = await upload<CdrReview>(`/api/antifraud/cdr-review?name=${encodeURIComponent(f.name)}`, f, "POST");
  resetRev();
  for (const k of Object.keys(decided)) delete decided[k];
});
function downloadCsv() {
  if (!rev.value) return;
  const q = (s: string) => `"${s.replace(/"/g, '""')}"`;
  const lines = ["время;номер;кому;ответ;признаки;вывод;запись"];
  for (const r of rev.value.rows) {
    lines.push([r.time, r.caller, r.callee, r.answered ? "да" : "нет", r.flags.join("; "), r.verdict, r.record].map(q).join(";"));
  }
  const url = URL.createObjectURL(new Blob(["﻿" + lines.join("\n")], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = "fraud-review.csv";
  a.click();
  URL.revokeObjectURL(url);
}
</script>

<style scoped>
.np { display: flex; flex-direction: column; gap: 12px; }
h3 { margin: 0; font-size: 15px; }
.grp { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
.inl { display: flex; align-items: center; gap: 6px; }
.inl input[type="number"] { width: 80px; }
.pill { margin-left: 8px; padding: 2px 10px; border-radius: 12px; background: var(--soft); color: var(--primary); }
.ok { color: var(--ok, #1a7f37); }
.flt { align-items: flex-end; }
.sorter { background: none; border: 0; padding: 0; font: inherit; font-weight: 600; cursor: pointer; color: inherit; text-align: left; min-height: 0; }
</style>
