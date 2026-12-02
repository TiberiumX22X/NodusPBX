import {mount,flushPromises} from '@vue/test-utils';
import {afterEach,beforeEach,expect,it,vi} from 'vitest';
import SoundLibraryTab from './views/SoundLibraryTab.vue';
const writes=vi.hoisted(()=>[] as any[]);
vi.mock('./api',()=>({api:vi.fn(async(method:string,url:string,body:any)=>{
 if(method==='PUT')writes.push(JSON.parse(JSON.stringify(body)));
 return {events:[{key:'conf.muted',label:'Микрофон выключен',category:'Конференции',default:'conf-muted',optional:true}],items:[{value:'pack:conf-muted',name:'conf-muted',description:'Микрофон выключен',category:'Конференции',source:'Пакет Asterisk',formats:['wav'],used_by:[]}],assignments:method==='PUT'?JSON.parse(JSON.stringify(body.assignments)):{},missing:[]};
})}));
let w:any;
beforeEach(()=>{writes.length=0;HTMLDialogElement.prototype.showModal=function(){this.open=true;};HTMLDialogElement.prototype.close=function(){this.open=false;};});
afterEach(()=>w?.unmount());
const button=(s:string)=>w.findAll('button').find((b:any)=>b.text()===s)!;
it('предложение соответствий не сохраняет до явного действия',async()=>{w=mount(SoundLibraryTab);await flushPromises();await button('Предложить соответствия').trigger('click');expect(writes).toHaveLength(0);expect(w.text()).toContain('Есть несохранённые изменения');await button('Сохранить назначения').trigger('click');await flushPromises();expect(writes[0].assignments['conf.muted']).toBe('pack:conf-muted');});
it('выбор отключения и возврат стандарта остаются черновиком',async()=>{w=mount(SoundLibraryTab);await flushPromises();await button('Выбрать').trigger('click');await button('Не проигрывать сообщение').trigger('click');expect(w.text()).toContain('Не проигрывать');await button('Сбросить').trigger('click');expect(writes).toHaveLength(0);expect(w.text()).toContain('По умолчанию Asterisk');});
it('каталог ищет по описанию и не инициирует проверочный звонок',async()=>{w=mount(SoundLibraryTab);await flushPromises();await button('Каталог звуков (1)').trigger('click');await w.get('input[aria-label="Поиск звука"]').setValue('несуществующий');expect(w.findAll('tbody tr')).toHaveLength(1);expect(w.text()).toContain('Файлы не найдены');expect(writes).toHaveLength(0);});
