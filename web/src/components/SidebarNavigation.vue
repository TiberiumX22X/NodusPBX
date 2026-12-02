<template>
  <nav id="main-nav" aria-label="Разделы">
    <section v-for="group in groups" :key="group.id" class="grp" :aria-label="group.title||undefined">
      <button v-if="group.title&&group.items.length>1" type="button" class="group" :aria-expanded="isOpen(group.id)" :aria-controls="group.id" :title="`Свернуть или раскрыть группу «${group.title}»`" @click="toggle(group.id)"><span>{{ group.title }}</span><span class="chev" aria-hidden="true">{{ isOpen(group.id)?'▾':'▸' }}</span></button>
      <div :id="group.id" v-show="group.items.length===1||isOpen(group.id)" class="links">
        <a v-for="item in group.items" :key="item.id" :href="`#/${item.id}`" :title="item.tip" :class="{on:itemActive(item,page)}" :aria-current="itemActive(item,page)?'page':undefined" :target="item.id==='wallboard'?'_blank':undefined" :rel="item.id==='wallboard'?'noopener':undefined">
          <svg class="ic" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path :d="item.icon" /></svg>
          {{ item.title }}<span v-if="item.id==='events'&&openEvents" class="badge" :aria-label="`Открытых событий: ${openEvents}`">{{ openEvents }}</span>
        </a>
      </div>
    </section>
  </nav>
</template>
<script setup lang="ts">
import {computed,reactive,watch} from 'vue';
import {can} from '../session';
import {itemActive,menuGroupFor,visibleMenu} from '../navigation';
const props=defineProps<{page:string;openEvents:number}>();
const key='nodus.menu.v2';
function saved():Record<string,boolean>{try{const value=JSON.parse(localStorage.getItem(key)||'{}');return value&&typeof value==='object'&&!Array.isArray(value)?value:{};}catch{return {};}}
const state=reactive(saved()),groups=computed(()=>visibleMenu(can));
function isOpen(id:string){return state[id]??menuGroupFor(props.page)===id;}
function toggle(id:string){state[id]=!isOpen(id);try{localStorage.setItem(key,JSON.stringify(state));}catch{/* Меню работает и без хранилища браузера. */}}
watch(()=>props.page,page=>{const id=menuGroupFor(page);if(id)state[id]=true;},{immediate:true});
</script>
<style scoped>
nav{display:flex;flex-direction:column;gap:4px;flex:1}.grp:not(:first-child){margin-top:8px}.links{display:flex;flex-direction:column;gap:4px}.group{width:100%;display:flex;justify-content:space-between;align-items:center;min-height:44px;font-size:14px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.06em;padding:0 12px;background:none;border:0;cursor:pointer;text-align:left}.group:hover{color:var(--text)}.chev{font-size:18px}a{min-height:40px;display:flex;align-items:center;gap:12px;padding:6px 12px;border-radius:8px;color:var(--text);text-decoration:none}a.on{background:var(--soft);color:var(--primary);font-weight:600}.ic{flex:none}.badge{margin-left:auto;min-width:22px;padding:1px 7px;border-radius:11px;background:var(--primary);color:var(--on-primary);font-size:12px;text-align:center}
@media(max-width:720px){a{min-height:44px}}
</style>
