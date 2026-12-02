import {onBeforeUnmount,onMounted,type Ref} from 'vue';

export function confirmDiscard():boolean{return window.confirm('Есть несохранённые изменения. Отменить их и продолжить?');}

const entries=new Map<symbol,Ref<boolean>>();
const pending=()=>[...entries.values()].some(dirty=>dirty.value);
function unload(event:BeforeUnloadEvent){if(pending()){event.preventDefault();event.returnValue='';}}
function change(event:HashChangeEvent){
  if(!pending()||confirmDiscard())return;
  event.stopImmediatePropagation();
  const previous=new URL(event.oldURL||window.location.href);
  window.history.replaceState(null,'',previous.pathname+previous.search+previous.hash);
}
// Hash-навигация портала должна быть остановлена до обработчика Shell.
export function useUnsavedChanges(dirty:Ref<boolean>){
  const id=Symbol();
  onMounted(()=>{if(!entries.size){window.addEventListener('beforeunload',unload);window.addEventListener('hashchange',change,true);}entries.set(id,dirty);});
  onBeforeUnmount(()=>{entries.delete(id);if(!entries.size){window.removeEventListener('beforeunload',unload);window.removeEventListener('hashchange',change,true);}});
}
