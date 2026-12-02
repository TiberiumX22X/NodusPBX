import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {mount,flushPromises} from '@vue/test-utils';
import ForwardingView from './views/ForwardingView.vue';
const state=vi.hoisted(()=>({rows:[] as any[],ok:true,calls:[] as any[]}));
vi.mock('./api',()=>({api:vi.fn(async(method:string,url:string,body?:any)=>{
  state.calls.push({method,url,body});
  if(url==='/api/forwards/catalog')return {extensions:[{id:1,number:'7000',name:'Иванов'},{id:2,number:'7001',name:'Петров'}],groups:[]};
  if(url==='/api/forwards'&&method==='GET')return state.rows;
  if(url==='/api/forwards/preview')return {ok:state.ok,note:'Без звонка',items:body.extension_ids.map((id:number)=>({extension_id:id,number:id===1?'7000':'7001',replace:state.rows.some(r=>r.extension_id===id&&r.condition===body.condition),previous:state.rows.find(r=>r.extension_id===id&&r.condition===body.condition)??null,errors:state.ok?[]:['Нет маршрута'],warnings:[]}))};
  return {};
})}));
const row=(condition='always')=>({id:10,extension_id:1,number:'7000',name:'Иванов',condition,condition_label:condition==='always'?'Всегда':'Занято',dest_type:'extension',dest_id:2,dest_number:null,target:{number:'7001',name:'Петров'},starts_on:null,ends_on:null,enabled:true,status:'active',status_label:'Действует',external:false,note:'Отпуск'});
let w:ReturnType<typeof mount>;
const button=(text:string)=>w.findAll('button').find(b=>b.text()===text)!;
const writes=()=>state.calls.filter(c=>c.method!=='GET'&&c.url!=='/api/forwards/preview');
async function start(){w=mount(ForwardingView);await flushPromises();return w;}
beforeEach(()=>{state.calls=[];state.rows=[row(),{...row('busy'),id:11}];state.ok=true;history.replaceState(null,'','#/forwarding');vi.stubGlobal('confirm',vi.fn(()=>true));HTMLDialogElement.prototype.showModal=function(){this.open=true;};HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new Event('close'));};});
afterEach(()=>{w?.unmount();vi.unstubAllGlobals();});
describe('Рабочее меню переадресации',()=>{
  it('объединяет условия сотрудника и использует только свой справочник',async()=>{
    await start();expect(w.findAll('tbody tr')).toHaveLength(1);expect(w.text()).toContain('Есть правило «Все звонки»');expect(state.calls.some(c=>c.url==='/api/extensions')).toBe(false);
  });
  it('открывает номер по прямой ссылке и показывает прежнее правило до замены',async()=>{
    history.replaceState(null,'','#/forwarding?extension=1');await start();expect(w.get('dialog').element.open).toBe(true);expect(w.get('dialog').text()).toContain('7000 · Иванов');
    await w.get('form').trigger('submit');await flushPromises();expect(writes()).toHaveLength(0);expect(w.text()).toContain('будет заменено');
    vi.mocked(confirm).mockReturnValue(false);await w.get('form').trigger('submit');await flushPromises();expect(writes()).toHaveLength(0);
    vi.mocked(confirm).mockReturnValue(true);await w.get('form').trigger('submit');await flushPromises();expect(writes()[0]).toMatchObject({method:'PUT',url:'/api/forwards/10'});
  });
  it('ошибка проверки блокирует сохранение; изменение черновика сбрасывает проверку',async()=>{
    await start();await button('Настроить').trigger('click');state.ok=false;await w.get('form').trigger('submit');await flushPromises();expect(w.text()).toContain('Нет маршрута');await w.get('form').trigger('submit');await flushPromises();expect(writes()).toHaveLength(0);
    await w.get('input[maxlength="255"]').setValue('Замещение');expect(w.find('[aria-label="Результат проверки"]').exists()).toBe(false);
  });
  it('массовое назначение показывает каждую замену до одной записи набора',async()=>{
    await start();await button('Добавить переадресацию').trigger('click');
    for(const checkbox of w.findAll('.pick input[type="checkbox"]'))await checkbox.setValue(true);
    await w.findAll('select')[2].setValue('external');
    await w.get('input[inputmode="tel"]').setValue('89001112233');
    await w.get('form').trigger('submit');await flushPromises();expect(writes()).toHaveLength(0);
    expect(w.get('[aria-label="Результат проверки"]').text()).toContain('новое правило');
    await w.get('form').trigger('submit');await flushPromises();expect(writes()).toHaveLength(1);
    expect(writes()[0]).toMatchObject({method:'POST',url:'/api/forwards',body:{extension_ids:[1,2],dest_type:'external'}});
  });
  it('отключает правило без удаления и с сохранением назначения',async()=>{
    await start();await button('Настроить').trigger('click');await button('Отключить правило').trigger('click');await flushPromises();expect(writes()[0]).toMatchObject({method:'PUT',body:{dest_id:2,note:'Отпуск',enabled:false}});
  });
  it('отключение всех условий вызывает одну атомарную операцию',async()=>{
    await start();await button('Отключить все').trigger('click');await flushPromises();expect(writes()).toEqual([{method:'POST',url:'/api/forwards/extension/1/disable',body:{}}]);
  });
  it('отказ от закрытия сохраняет черновик и защищает смену условия',async()=>{
    await start();await button('Настроить').trigger('click');await w.get('input[maxlength="255"]').setValue('Черновик');vi.mocked(confirm).mockReturnValue(false);await button('Закрыть').trigger('click');expect(w.get('dialog').element.open).toBe(true);await button('Если занят').trigger('click');expect((w.get('input[maxlength="255"]').element as HTMLInputElement).value).toBe('Черновик');expect(writes()).toHaveLength(0);
  });
});
