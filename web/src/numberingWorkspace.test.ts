import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {mount,flushPromises} from '@vue/test-utils';
import DirectionsTab from './views/DirectionsTab.vue';
import LevelsTab from './views/LevelsTab.vue';
import CheckTab from './views/CheckTab.vue';
import {clone,moveDirection,prefixIssues} from './numbering';

let writes:{url:string;body:any}[],state:any,conflict:boolean;
const wrappers:any[]=[];
const render=async(component:any)=>{const w=mount(component);wrappers.push(w);await flushPromises();return w;};
const button=(w:any,label:string)=>w.findAll('button').find((b:any)=>b.text()===label)!;
beforeEach(()=>{
  writes=[];conflict=false;
  state={directions:[{id:1,name:'Внутренние',kind:'internal',prefixes:[],sort_order:1},{id:2,name:'Город',kind:'prefix',prefixes:['8'],sort_order:2},{id:3,name:'Международные',kind:'prefix',prefixes:['810'],sort_order:3}],profiles:[{id:1,name:'Офис',description:null,max_call_seconds:600,cells:{1:true,2:true,3:false},extensions:0,groups:0,assigned_extensions:[],assigned_groups:[]}],exceptions:[],direction_version:'d1',matrix_version:'m1',issues:[]};
  vi.stubGlobal('confirm',vi.fn(()=>true));
  vi.stubGlobal('fetch',vi.fn(async(url:string,options:any)=>{
    if(options?.method&&options.method!=='GET'){
      const body=JSON.parse(options.body);writes.push({url,body});
      if(conflict)return new Response(JSON.stringify({detail:'Профили изменились. Обновите данные'}),{status:409});
      if(url.endsWith('/directions'))state.directions=body.directions;
      if(url.endsWith('/matrix'))state.profiles[0].cells=body.profiles[0].cells;
    }
    const data=url.includes('/check?')?{access:{allowed:true,reason:'Разрешено профилем',trace:[{title:'Направление',detail:'Самый длинный префикс 810'}]},internal:false,target:null,max_duration_seconds:600,routing:{route:null,note:'Нет маршрута'}}:url.endsWith('/workspace')||options?.method==='PUT'?state:[];
    return new Response(JSON.stringify(clone(data)),{status:200});
  }));
});
afterEach(()=>{wrappers.splice(0).forEach(w=>w.unmount());vi.unstubAllGlobals();});
describe('Черновики нумерации',()=>{
  it('переставляет стрелкой без автосохранения и отправляет полный порядок по кнопке',async()=>{
    const w=await render(DirectionsTab);
    await w.get('button[title="Переместить Город вверх"]').trigger('click');
    expect(writes).toHaveLength(0);
    expect(w.findAll('input[aria-label="Название направления"]').map((x:any)=>x.element.value)).toEqual(['Город','Внутренние','Международные']);
    await button(w,'Сохранить изменения').trigger('click');await flushPromises();
    expect(writes[0].body.version).toBe('d1');
    expect(writes[0].body.directions.map((d:any)=>d.id)).toEqual([2,1,3]);
  });
  it('перетаскивает строки и предупреждает о пересечениях',async()=>{
    const w=await render(DirectionsTab);
    await w.get('button[title="Перетащить направление Международные"]').trigger('dragstart');
    await w.findAll('tbody tr')[0].trigger('drop');
    expect((w.findAll('input[aria-label="Название направления"]')[0].element as HTMLInputElement).value).toBe('Международные');
    expect(w.text()).toContain('побеждает 810');expect(writes).toHaveLength(0);
    await w.findAll('input[aria-label="Префиксы направления"]')[0].setValue('8');
    expect(button(w,'Сохранить изменения').attributes('disabled')).toBeDefined();
  });
  it('отменяет изменения с повторной загрузкой сохранённых данных',async()=>{
    const w=await render(DirectionsTab);await w.findAll('input')[0].setValue('Черновик');
    await button(w,'Отменить изменения').trigger('click');await flushPromises();
    expect(w.findAll('input')[0].element.value).toBe('Внутренние');expect(writes).toHaveLength(0);
  });
  it('сохраняет матрицу только по кнопке',async()=>{
    const w=await render(LevelsTab);await w.findAll('input[type="checkbox"]')[2].setValue(true);
    expect(writes).toHaveLength(0);await button(w,'Сохранить права').trigger('click');await flushPromises();
    expect(writes[0].body).toEqual({version:'m1',profiles:[{id:1,cells:{1:true,2:true,3:true}}]});
  });
  it('сохраняет черновик матрицы при конфликте версии',async()=>{
    const w=await render(LevelsTab);await w.findAll('input[type="checkbox"]')[2].setValue(true);conflict=true;
    await button(w,'Сохранить права').trigger('click');await flushPromises();
    expect(w.text()).toContain('Обновите данные');expect((w.findAll('input[type="checkbox"]')[2].element as HTMLInputElement).checked).toBe(true);
    expect(button(w,'Сохранить права').attributes('disabled')).toBeUndefined();
  });
  it('разделяет права и отсутствие маршрута без вызова',async()=>{
    const w=await render(CheckTab);const inputs=w.findAll('input');await inputs[0].setValue('7000');await inputs[1].setValue('810123');
    await w.get('form').trigger('submit');await flushPromises();
    expect(w.text()).toContain('Права: разрешено');expect(w.text()).toContain('Подходящего внешнего маршрута нет');expect(w.text()).toContain('Самый длинный префикс 810');expect(writes).toHaveLength(0);
  });
  it('перестановка не меняет исходный массив, пересечения различаются',()=>{
    const rows=[1,2,3];expect(moveDirection(rows,2,0)).toEqual([3,1,2]);expect(rows).toEqual([1,2,3]);
    expect(prefixIssues(state.directions)[0].kind).toBe('overlap');state.directions[2].prefixes=['8'];expect(prefixIssues(state.directions)[0].kind).toBe('duplicate');
  });
});
