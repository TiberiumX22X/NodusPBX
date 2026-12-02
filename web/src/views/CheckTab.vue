<template>
  <section class="card pad section"><h2>Проверка сохранённых настроек</h2><p class="muted">Разрешение по правам и возможность выбрать маршрут — разные проверки. Звонок не выполняется, регистрация и доступность телефона не проверяются.</p>
    <form class="line end" @submit.prevent="run"><label class="field">Звонящий<input v-model="caller" list="numbering-callers" title="Внутренний номер звонящего, только цифры" required inputmode="numeric" pattern="[0-9]{1,32}" placeholder="Например, 7000" /><datalist id="numbering-callers"><option v-for="e in extensions" :key="e.id" :value="e.number">{{ e.name }}</option></datalist></label><label class="field">Набираемый номер<input v-model="dialled" title="Номер в том виде, как его набирает абонент, только цифры" required inputmode="numeric" pattern="[0-9]{1,32}" placeholder="Например, 810123456" /></label><button class="primary" title="Проверить права, исключения и маршрут без реального звонка" :disabled="busy">{{ busy?'Проверяем…':'Проверить' }}</button></form>
    <p v-if="error" role="alert" class="alert">{{ error }}</p>
    <div v-if="result" class="results" role="status">
      <section class="verdict"><h3 :class="result.access.allowed?'yes':'no'">Права: {{ result.access.allowed?'разрешено':'запрещено' }}</h3><p>{{ result.access.reason }}</p><ol><li v-for="(step,i) in result.access.trace??[]" :key="i"><strong>{{ step.title }}</strong><span>{{ step.detail }}</span></li></ol>
        <details v-if="result.access.candidates?.length"><summary>Совпавшие префиксы</summary><p v-for="(c,i) in result.access.candidates" :key="i">{{ c.prefix }} → {{ c.name }}</p></details>
      </section>
      <section class="verdict"><h3>Назначение и маршрут</h3><template v-if="result.internal"><p>Внутренний номер</p><p>{{ result.target||'Номер входит в диапазон, но ещё никому не назначен' }}</p></template><template v-else><p v-if="result.routing.route">Маршрут по префиксу: {{ result.routing.route.prefix||'любой номер' }}</p><p v-else>Подходящего внешнего маршрута нет</p><p v-if="result.routing.trunk">Основной транк: {{ result.routing.trunk }}</p><p v-if="result.routing.backup_trunk">Резервный транк: {{ result.routing.backup_trunk }}</p><p v-if="result.routing.number">В транк уйдёт: {{ result.routing.number }}</p><p>{{ result.routing.note||'Маршрут и права позволяют отправить вызов. Фактическое соединение зависит от линии.' }}</p></template><p>Лимит вызова: {{ result.max_duration_seconds?`${result.max_duration_seconds} с`:'не ограничен' }}</p><small class="muted">Для вызовов от добавочного учитываются личный/групповые профили и общий лимит станции.</small></section>
    </div>
  </section>
</template>
<script setup lang="ts">
import {onMounted,ref} from 'vue';
import {api,type ExtensionRow} from '../api';
interface Result {access:{allowed:boolean;reason:string;trace?:{title:string;detail:string}[];candidates?:{prefix:string;name:string}[]};internal:boolean;target:string|null;max_duration_seconds:number;routing:{route:{prefix:string}|null;trunk:string|null;backup_trunk:string|null;number:string|null;note?:string}}
const caller=ref(''),dialled=ref(''),result=ref<Result>(),error=ref(''),busy=ref(false),extensions=ref<ExtensionRow[]>([]);
async function run(){if(busy.value)return;busy.value=true;result.value=undefined;error.value='';try{const q=new URLSearchParams({caller:caller.value,dialled:dialled.value});result.value=await api<Result>('GET',`/api/numbering/check?${q}`);}catch(e){error.value=(e as Error).message;}finally{busy.value=false;}}
onMounted(async()=>{try{extensions.value=await api<ExtensionRow[]>('GET','/api/extensions');}catch{/* Свободный ввод доступен и без справочника. */}});
</script>
<style scoped>
.results{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,320px),1fr));gap:18px;margin-top:22px}.verdict{padding:16px;border:1px solid var(--border);border-radius:10px}.verdict h3{margin-top:0}.yes{color:var(--ok)}.no{color:var(--err)}ol{padding-left:20px}li{margin:12px 0}li span{display:block;color:var(--muted);margin-top:4px}summary{cursor:pointer}
</style>
