import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {flushPromises,mount,shallowMount} from '@vue/test-utils';
import ReadinessView from './views/ReadinessView.vue';
import Shell from './views/Shell.vue';
import {visibleMenu} from './navigation';
const permissions=vi.hoisted(()=>new Set<string>());
vi.mock('./session',()=>({can:(p:string)=>permissions.has(p),session:{role:'operator',login:'demo'},logout:vi.fn()}));
const wrappers:any[]=[];
let requests:{url:string;method:string}[],failure:boolean;
const sample=()=>({checked_at:'2026-11-11T06:00:00Z',status:'warning',control:null,counts:{error:1,warning:1,unknown:1,pass:1,unused:1},limits:['Реальные звонки не проверялись'],checks:[
  {id:'bad',area:'routing',title:'Маршрут',status:'error',detail:'Транк выключен',items:['Маршрут #1'],omitted:0,href:'#/routing'},
  {id:'prefix',area:'directions',title:'Префиксы',status:'warning',detail:'Есть пересечение',items:[],omitted:0,href:null},
  {id:'disk',area:'disk',title:'Диск',status:'unknown',detail:'Недоступен',items:[],omitted:0,href:'#/settings?section=disk'},
  {id:'tls',area:'tls',title:'HTTPS',status:'pass',detail:'Срок проверен',items:[],omitted:0,href:'#/certs'},
  {id:'unused',area:'callflow',title:'Очереди',status:'unused',detail:'Не используются',items:[],omitted:0,href:null},
]});
beforeEach(()=>{permissions.clear();requests=[];failure=false;history.replaceState(null,'','#/readiness');
  vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit={})=>{requests.push({url,method:init.method??'GET'});return new Response(JSON.stringify(failure?{detail:'Временно недоступно'}:sample()),{status:failure?503:200});}));
});
afterEach(()=>{wrappers.splice(0).forEach(w=>w.unmount());vi.unstubAllGlobals();});
async function render(){const w=mount(ReadinessView);wrappers.push(w);await flushPromises();return w;}
describe('Проверка готовности АТС',()=>{
  it('загружает отчёт GET, показывает границы проверки и доступные переходы',async()=>{
    const w=await render();expect(requests).toEqual([{url:'/api/readiness',method:'GET'}]);expect(w.findAll('article')).toHaveLength(5);expect(w.text()).toContain('Реальные звонки не проверялись');expect(w.get('a[href="#/routing"]').text()).toContain('Открыть раздел');expect(w.text()).toContain('недоступен вашей роли');
  });
  it('фильтрует проблемы, сохраняя полный итог отчёта',async()=>{
    const w=await render();await w.get('select').setValue('attention');expect(w.findAll('article')).toHaveLength(3);await w.get('select').setValue('unused');expect(w.findAll('article')).toHaveLength(1);expect(w.get('article').text()).toContain('Не используются');
  });
  it('не отправляет неполную контрольную пару и не выполняет POST',async()=>{
    const w=await render();await w.findAll('input')[0].setValue('7000');await w.get('form').trigger('submit');expect(w.text()).toContain('вместе');expect(requests).toHaveLength(1);
    await w.findAll('input')[1].setValue('7001');await w.get('form').trigger('submit');await flushPromises();expect(requests[1]).toEqual({url:'/api/readiness?caller=7000&dialled=7001',method:'GET'});expect(requests.every(r=>r.method==='GET')).toBe(true);
  });
  it('отмечает, что ввод изменился после проверки',async()=>{
    const w=await render();await w.findAll('input')[0].setValue('7000');expect(w.text()).toContain('Номера в форме изменены');expect(requests).toHaveLength(1);
  });
  it('ошибка обновления сохраняет старый результат с явной отметкой',async()=>{
    const w=await render();failure=true;await w.get('form').trigger('submit');await flushPromises();expect(w.text()).toContain('Временно недоступно');expect(w.text()).toContain('предыдущий отчёт');expect(w.findAll('article')).toHaveLength(5);
  });
  it('не показывает выдуманный успешный результат при первом сбое',async()=>{
    failure=true;const w=await render();expect(w.find('article').exists()).toBe(false);expect(w.text()).toContain('Временно недоступно');
  });
  it('скачивает тот же отчёт без нового запроса',async()=>{
    const create=vi.fn(()=>'blob:report'),revoke=vi.fn();vi.stubGlobal('URL',class extends URL {static createObjectURL=create;static revokeObjectURL=revoke;});
    const click=vi.spyOn(HTMLAnchorElement.prototype,'click').mockImplementation(()=>{});const w=await render();await w.findAll('button').find(b=>b.text()==='Скачать отчёт')!.trigger('click');expect(create).toHaveBeenCalledOnce();expect(revoke).toHaveBeenCalledWith('blob:report');expect(requests).toHaveLength(1);click.mockRestore();
  });
  it('страница и меню доступны только с nodes.manage',async()=>{
    const w=shallowMount(Shell);wrappers.push(w);await flushPromises();expect(w.findComponent({name:'ReadinessView'}).exists()).toBe(false);expect(visibleMenu(()=>false)).toHaveLength(0);
    w.unmount();wrappers.pop();permissions.add('nodes.manage');const allowed=shallowMount(Shell);wrappers.push(allowed);await flushPromises();expect(allowed.findComponent({name:'ReadinessView'}).exists()).toBe(true);expect(visibleMenu(p=>permissions.has(p)).flatMap(g=>g.items).some(i=>i.id==='readiness')).toBe(true);
  });
});
