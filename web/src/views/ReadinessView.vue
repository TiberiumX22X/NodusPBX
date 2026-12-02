<template>
  <header class="head"><div><h1>Проверка готовности АТС</h1><p class="muted">Настройки, сохранённые результаты и локальные файлы. Без звонков, отправки сообщений и применения изменений.</p></div></header>
  <form class="card panel" @submit.prevent="run">
    <h2>Проверить конфигурацию</h2>
    <p class="muted">Можно дополнительно указать пару номеров для проверки прав и назначения. Оставьте оба поля пустыми для общего отчёта.</p>
    <div class="row"><label class="field">Звонящий<input v-model="caller" title="Необязательно: внутренний номер звонящего, только цифры" inputmode="numeric" pattern="[0-9]{1,32}" maxlength="32" placeholder="Например, 7000" :disabled="busy" /></label><label class="field">Набираемый номер<input v-model="dialled" title="Номер для проверки без реального вызова; заполните вместе со звонящим" inputmode="numeric" pattern="[0-9]{1,32}" maxlength="32" placeholder="Например, 7001" :disabled="busy" /></label></div>
    <div class="actions"><button title="Прочитать настройки и сформировать новый отчёт без изменения станции" class="primary" :disabled="busy">{{ busy?'Проверяем…':'Проверить сейчас' }}</button><button v-if="report" type="button" title="Скачать текущий отчёт JSON, чтобы сохранить результаты проверки" :disabled="busy" @click="download">Скачать отчёт</button></div>
  </form>
  <p v-if="error" role="alert" class="alert">{{ error }}</p>
  <template v-if="report">
    <section class="card panel" aria-label="Итог проверки"><h2>{{ headlines[report.status] }}</h2><p>Проверено: {{ when(report.checked_at) }}<span v-if="busy"> · Обновляем, ниже предыдущий результат</span></p><div class="summary"><span v-for="status in statuses" :key="status" :class="['badge',status]">{{ labels[status] }}: {{ report.counts[status]??0 }}</span></div><ul><li v-for="limit in report.limits" :key="limit" class="muted">{{ limit }}</li></ul><p v-if="report.control">Контрольная пара: {{ report.control.caller }} → {{ report.control.dialled }}</p><p v-if="error" class="alert">Обновить результат не удалось. Ниже показан предыдущий отчёт с указанным временем проверки.</p><p v-if="changed" class="alert">Номера в форме изменены после проверки. Обновите отчёт.</p></section>
    <div class="filters"><label class="field">Показать<select v-model="filter" title="Оставить проблемы, непроверенные пункты или все результаты"><option value="all">Все результаты</option><option value="attention">Требуют внимания</option><option v-for="status in statuses" :key="status" :value="status">{{ labels[status] }}</option></select></label><p class="muted">Пунктов: {{ shown.length }} из {{ report.checks.length }}</p></div>
    <section class="checks" aria-label="Результаты проверок"><article v-for="check in shown" :key="check.id" class="card panel check"><div class="check-head"><h3>{{ check.title }}</h3><span :class="['badge',check.status]">{{ labels[check.status] }}</span></div><p>{{ check.detail }}</p><ul v-if="check.items.length"><li v-for="(item,index) in check.items" :key="index">{{ item }}</li></ul><p v-if="check.omitted" class="muted">Ещё замечаний: {{ check.omitted }}. Полный список объектов смотрите в соответствующем разделе.</p><a v-if="check.href" :href="check.href" :title="`Открыть раздел настроек: ${check.title}`">Открыть раздел →</a><small v-else class="muted">Переход к настройке недоступен вашей роли.</small></article><p v-if="!shown.length" class="muted">Нет пунктов по выбранному фильтру.</p></section>
  </template>
</template>
<script setup lang="ts">
import {computed,onMounted,ref} from 'vue';
import {api} from '../api';
import {whenFull as when} from '../format';
type Status='error'|'warning'|'unknown'|'pass'|'unused';
interface Check {id:string;area:string;title:string;status:Status;detail:string;items:string[];omitted:number;href:string|null}
interface Report {checked_at:string;control?:{caller:string;dialled:string}|null;status:Status;counts:Record<Status,number>;checks:Check[];limits:string[]}
const statuses:Status[]=['error','warning','unknown','pass','unused'];
const labels:Record<Status,string>={error:'Ошибка',warning:'Требует внимания',unknown:'Не удалось проверить',pass:'Проверено',unused:'Не используется'};
const headlines:Record<Status,string>={error:'Найдены ошибки настройки',warning:'Есть замечания к настройкам',unknown:'Проверка выполнена частично',pass:'В рамках выполненных проверок замечаний нет',unused:'Нет используемых функций для проверки'};
const report=ref<Report>(),busy=ref(false),error=ref(''),caller=ref(''),dialled=ref(''),filter=ref('all'),checkedInput=ref('');
const changed=computed(()=>!!report.value&&checkedInput.value!==JSON.stringify([caller.value.trim(),dialled.value.trim()]));
const shown=computed(()=>(report.value?.checks??[]).filter(c=>filter.value==='all'||filter.value==='attention'&&['error','warning','unknown'].includes(c.status)||c.status===filter.value));
async function run(){
  if(busy.value)return;error.value='';const a=caller.value.trim(),b=dialled.value.trim();
  if(!!a!==!!b){error.value='Укажите звонящего и набираемый номер вместе либо очистите оба поля';return;}
  if(a&&(!/^\d{1,32}$/.test(a)||!/^\d{1,32}$/.test(b))){error.value='Номера должны содержать только цифры, до 32 знаков';return;}
  busy.value=true;try{const query=a?`?${new URLSearchParams({caller:a,dialled:b})}`:'';report.value=await api<Report>('GET',`/api/readiness${query}`);checkedInput.value=JSON.stringify([a,b]);}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}
}
function download(){if(!report.value)return;const url=URL.createObjectURL(new Blob([JSON.stringify(report.value,null,2)],{type:'application/json'}));const link=document.createElement('a');link.href=url;link.download=`nodus-readiness-${report.value.checked_at.replace(/[:.]/g,'-')}.json`;link.click();URL.revokeObjectURL(url);}
onMounted(run);
</script>
<style scoped>
.actions,.summary,.check-head{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.summary{margin:12px 0}.badge{padding:5px 9px;border-radius:6px;font-size:.85rem;border:1px solid var(--border)}.error{color:var(--err);background:var(--soft)}.warning{color:var(--warn-fg);background:var(--soft)}.unknown,.unused{color:var(--muted)}.pass{color:var(--ok)}.checks{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,350px),1fr));gap:16px}.check h3{margin:0;flex:1}.check p{overflow-wrap:anywhere}.check ul{padding-left:20px}.check small{display:block}.filters{display:flex;align-items:end;gap:16px;flex-wrap:wrap}
</style>
