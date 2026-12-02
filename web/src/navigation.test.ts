import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {flushPromises,mount,shallowMount} from '@vue/test-utils';
import {itemActive,menuGroupFor,menuGroups,visibleMenu} from './navigation';
import SidebarNavigation from './components/SidebarNavigation.vue';
import Shell from './views/Shell.vue';
import ExtensionsView from './views/ExtensionsView.vue';
import NumberingView from './views/NumberingView.vue';
import PhonesView from './views/PhonesView.vue';
import GlobalSearch from './components/GlobalSearch.vue';
const permissions=vi.hoisted(()=>new Set<string>());
vi.mock('./session',()=>({can:(p:string)=>permissions.has(p),session:{role:'operator',fullName:'Тест',login:'test'},logout:vi.fn()}));
const wrappers:any[]=[];
const keep=<T,>(w:T):T=>{wrappers.push(w);return w;};
beforeEach(()=>{permissions.clear();localStorage.clear();history.replaceState(null,'','#/extensions');vi.stubGlobal('fetch',vi.fn(async()=>new Response('[]',{status:200})));vi.stubGlobal('confirm',vi.fn(()=>false));});
afterEach(()=>{wrappers.splice(0).forEach(w=>w.unmount());vi.unstubAllGlobals();});
describe('Перестройка меню',()=>{
  it('все прежние страницы имеют единственный пункт; звуки отдельно, права в маршрутизации',()=>{
    const items=menuGroups.flatMap(g=>g.items);expect(items).toHaveLength(36);expect(new Set(items.map(i=>i.id)).size).toBe(36);
    expect(items.find(i=>i.id==='forwarding')?.title).toBe('Переадресация');
    expect(menuGroups.find(g=>g.items.some(i=>i.id==='sounds'))?.title).toBe('');
    expect(menuGroups.find(g=>g.items.some(i=>i.id==='numbering'))?.title).toBe('Маршрутизация');
    expect(menuGroups.find(g=>g.items.some(i=>i.id==='reports'))?.title).toBe('Журнал и отчёты');
    expect(menuGroups.find(g=>g.items.some(i=>i.id==='conferences'))?.title).toBe('Работа');
  });
  it('каждый пункт открывает экран при своих правах; отказ объясняется',async()=>{
    const items=menuGroups.flatMap(g=>g.items);
    for(const item of items){
      permissions.clear();item.permissions.forEach(p=>permissions.add(p));history.replaceState(null,'',`#/${item.id}`);
      const w=shallowMount(Shell);await flushPromises();expect(w.text(),item.id).not.toContain('Раздел недоступен');w.unmount();
    }
    permissions.clear();history.replaceState(null,'','#/update');const w=keep(shallowMount(Shell));await flushPromises();expect(w.text()).toContain('Раздел недоступен');
  });
  it('системные действия имеют разные иконки и содержательные подсказки',()=>{
    const items=menuGroups.flatMap(g=>g.items).filter(i=>['update','os','config','certs','audit'].includes(i.id));
    expect(new Set(items.map(i=>i.icon)).size).toBe(5);expect(items.every(i=>!i.tip.startsWith('Открыть раздел'))).toBe(true);
  });
  it('отдельное право диспетчера или переадресации не скрывается родительской группой',()=>{
    for(const [permission,id] of [['dispatcher.use','dispatch'],['forwarding.edit','forwarding']]){
      const groups=visibleMenu(p=>p===permission);expect(groups.flatMap(g=>g.items).map(i=>i.id)).toEqual([id]);
    }
    expect(visibleMenu(()=>false)).toEqual([]);
  });
  it('одна ссылка не получает пустой спойлер и открывается по прежнему адресу',()=>{
    permissions.add('dispatcher.use');const w=keep(mount(SidebarNavigation,{props:{page:'dispatch',openEvents:0}}));
    expect(w.findAll('a')).toHaveLength(1);expect(w.get('a').attributes('href')).toBe('#/dispatch');expect(w.get('a').attributes('aria-current')).toBe('page');expect(w.find('button.group').exists()).toBe(false);
  });
  it('группа телефонов считает видимый пункт, все телефонные подстраницы подсвечивают его',()=>{
    permissions.add('devices.edit');const w=keep(mount(SidebarNavigation,{props:{page:'keytemplates',openEvents:0}}));
    expect(w.findAll('a')).toHaveLength(1);expect(w.get('a').attributes('aria-current')).toBe('page');expect(w.find('button.group').exists()).toBe(false);
    const phone=menuGroups.flatMap(g=>g.items).find(i=>i.id==='devices')!;
    expect(itemActive(phone,'phoneprofiles')).toBe(true);expect(menuGroupFor('confop')).toBe(menuGroupFor('conferences'));
  });
  it('переключение страницы раскрывает её группу; табло сохраняет отдельную вкладку',async()=>{
    permissions.add('reports.view');const group=menuGroupFor('calls')!;localStorage.setItem('nodus.menu.v2',JSON.stringify({[group]:false}));const w=keep(mount(SidebarNavigation,{props:{page:'calls',openEvents:0}}));
    expect(w.findAll('button').find(b=>b.text().includes('Журнал и отчёты'))!.attributes('aria-expanded')).toBe('true');
    await w.setProps({page:'monitor'});
    await w.setProps({page:'calls'});const reportButton=w.findAll('button').find(b=>b.text().includes('Журнал и отчёты'))!;
    expect(reportButton.attributes('aria-expanded')).toBe('true');await reportButton.trigger('click');expect(reportButton.attributes('aria-expanded')).toBe('false');
    expect(w.get('a[href="#/wallboard"]').attributes('target')).toBe('_blank');expect(w.get('a[href="#/wallboard"]').attributes('rel')).toBe('noopener');
  });
  it('диапазоны открываются в Добавочных по ссылке, фильтр q сохраняется',async()=>{
    permissions.add('extensions.edit');history.replaceState(null,'','#/extensions?tab=ranges&q=7000');const w=keep(shallowMount(ExtensionsView));expect(w.findComponent({name:'RangesTab'}).exists()).toBe(true);
    await w.findAll('[role="tab"]').find(b=>b.text()==='Номера')!.trigger('click');expect(w.findComponent({name:'ExtensionsTab'}).exists()).toBe(true);expect(location.hash).toContain('q=7000');expect(location.hash).toContain('tab=numbers');
  });
  it('Права звонков начинают с направлений и не дублируют диапазоны; защита черновика сохранена',async()=>{
    const w=keep(shallowMount(NumberingView));expect(w.findAll('[role="tab"]').map(t=>t.text())).toEqual(['Направления','Профили звонков','Исключения','Проверка']);
    w.findComponent({name:'DirectionsTab'}).vm.$emit('dirty',true);await flushPromises();await w.findAll('[role="tab"]')[1].trigger('click');expect(confirm).toHaveBeenCalled();expect(w.findComponent({name:'DirectionsTab'}).exists()).toBe(true);
  });
  it('старый адрес диапазонов перенаправляется в Добавочные, прямые страницы сохраняются',async()=>{
    permissions.add('extensions.edit');history.replaceState(null,'','#/numbering?tab=ranges');const w=keep(shallowMount(Shell));await flushPromises();expect(location.hash).toBe('#/extensions?tab=ranges');expect(w.findComponent({name:'ExtensionsView'}).exists()).toBe(true);
    history.replaceState(null,'','#/numbering');window.dispatchEvent(new HashChangeEvent('hashchange'));await flushPromises();expect(w.findComponent({name:'NumberingView'}).exists()).toBe(true);
  });
  it('экран недоступен при одном постороннем разрешении',async()=>{
    permissions.add('dispatcher.use');history.replaceState(null,'','#/numbering');const w=keep(shallowMount(Shell));await flushPromises();expect(w.findComponent({name:'NumberingView'}).exists()).toBe(false);
  });
  it('Клавиши доступны как вкладка; общий поиск использует новые названия и права',async()=>{
    const phones=keep(shallowMount(PhonesView,{props:{tab:'keytemplates'}}));expect(phones.get('a[href="#/keytemplates"]').text()).toBe('Клавиши');expect(phones.findComponent({name:'KeyTemplatesView'}).exists()).toBe(true);
    permissions.add('extensions.edit');const search=keep(mount(GlobalSearch));await search.get('input').setValue('Диапазоны');expect(search.get('a[href="#/extensions?tab=ranges"]').text()).toContain('Диапазоны');
    await search.get('input').setValue('Звуки');expect(search.find('a[href="#/sounds"]').exists()).toBe(false);
  });
});
