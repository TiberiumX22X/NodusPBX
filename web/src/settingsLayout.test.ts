import {afterEach,beforeEach,describe,expect,it,vi} from 'vitest';
import {mount,shallowMount,flushPromises} from '@vue/test-utils';
import SettingsView from './views/SettingsView.vue';
import SectionSettings from './components/SectionSettings.vue';
import SettingsForm from './components/SettingsForm.vue';
import UsersView from './views/UsersView.vue';
import Shell from './views/Shell.vue';
import {menuGroups,visibleMenu} from './navigation';
const perms=vi.hoisted(()=>new Set<string>());
vi.mock('./session',()=>({can:(p:string)=>perms.has(p),refresh:vi.fn(),session:{role:'operator',login:'demo'},logout:vi.fn()}));
const wrappers:any[]=[];
let writes:{url:string;body:any}[],failure:boolean,rows:{key:string;value:any}[];
const keep=<T,>(w:T):T=>{wrappers.push(w);return w;};
const button=(w:any,text:string)=>w.findAll('button').find((b:any)=>b.text()===text)!;
const settings=async(section?:string)=>{const w=keep(mount(SettingsView,{props:{section},global:{stubs:{ApplyBar:true,BrandingPanel:true}}}));await flushPromises();return w;};
beforeEach(()=>{
  writes=[];failure=false;perms.clear();perms.add('settings.edit');history.replaceState(null,'','#/settings');
  rows=Object.entries({'station.name':'Станция','station.timezone':'Asia/Yekaterinburg','auth.idle_timeout_minutes':30,'auth.totp_allow_skip':true,'provisioning.enabled':true,'provisioning.sip_server':'192.0.2.1','provisioning.sip_port':5060,'provisioning.ntp_server':'','provisioning.base_url':'http://192.0.2.1:8000','provisioning.http_port':8000,'recordings.retention_days':30,'recordings.sync_seconds':60}).map(([key,value])=>({key,value}));
  vi.stubGlobal('confirm',vi.fn(()=>false));
  vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit={})=>{
    if(init.method==='PUT'||init.method==='POST'){
      const body=JSON.parse(String(init.body));writes.push({url,body});if(failure)return new Response(JSON.stringify({detail:'Не удалось сохранить'}),{status:409});
      if(url==='/api/settings')for(const [key,value] of Object.entries(body.values)){const row=rows.find(r=>r.key===key);if(row)row.value=value;}
    }
    const data=url==='/api/settings'?rows:url==='/api/recording-policy'?{enabled:true,internal_mode:'all',external_mode:'all',trunks:[],extensions:[]}:[];
    return new Response(JSON.stringify(data),{status:200});
  }));
});
afterEach(()=>{wrappers.splice(0).forEach(w=>w.unmount());vi.unstubAllGlobals();});
describe('Настройки рядом с рабочими разделами',()=>{
  it('в общих настройках остались только параметры станции, а перенесённые имеют ссылки',async()=>{
    const w=await settings();expect(w.findAll('[role="tab"]').map(b=>b.text())).toEqual(['Общие','Ёмкость','Сеть','SIP','Диск']);
    expect(w.find('a[href="#/settings?section=phones"]').exists()).toBe(true);expect(w.find('a[href="#/users?tab=login"]').exists()).toBe(true);
  });
  it('локальный редактор показывает только свою секцию и сохраняет без применения/рестарта',async()=>{
    const w=await settings('phones');expect(w.findAll('[role="tab"]')).toHaveLength(0);expect(w.find('input[aria-label="Название станции"]').exists()).toBe(false);
    await w.get('input[aria-label="Адрес SIP-сервера"]').setValue('192.0.2.2');expect(writes).toHaveLength(0);
    await w.get('form').trigger('submit');await flushPromises();expect(writes).toEqual([{url:'/api/settings',body:{values:{'provisioning.sip_server':'192.0.2.2'}}}]);expect(w.text()).not.toContain('Есть несохранённые изменения');
  });
  it('смена вкладки не стирает введённое при отказе',async()=>{
    const w=await settings();await w.get('input[aria-label="Название станции"]').setValue('Черновик');await button(w,'Ёмкость').trigger('click');
    expect(confirm).toHaveBeenCalledOnce();expect((w.get('input[aria-label="Название станции"]').element as HTMLInputElement).value).toBe('Черновик');expect(writes).toHaveLength(0);
    vi.mocked(confirm).mockReturnValue(true);await button(w,'Ёмкость').trigger('click');expect(w.find('input[aria-label="Название станции"]').exists()).toBe(false);
  });
  it('отказ от ухода восстанавливает URL до обработчика Shell; закрытие окна защищено',async()=>{
    const w=await settings();await w.get('input[aria-label="Название станции"]').setValue('Черновик');
    const callback=vi.fn();window.addEventListener('hashchange',callback);history.replaceState(null,'','#/calls');window.dispatchEvent(new HashChangeEvent('hashchange',{oldURL:'http://localhost/#/settings',newURL:'http://localhost/#/calls'}));
    expect(location.hash).toBe('#/settings');expect(callback).not.toHaveBeenCalled();window.removeEventListener('hashchange',callback);
    const event=new Event('beforeunload',{cancelable:true});window.dispatchEvent(event);expect(event.defaultPrevented).toBe(true);
  });
  it('ошибка сохранения оставляет черновик и предупреждение',async()=>{
    const w=await settings('phones');await w.get('input[aria-label="Адрес SIP-сервера"]').setValue('192.0.2.3');failure=true;await w.get('form').trigger('submit');await flushPromises();
    expect(w.text()).toContain('Не удалось сохранить');expect(w.text()).toContain('Есть несохранённые изменения');expect((w.get('input[aria-label="Адрес SIP-сервера"]').element as HTMLInputElement).value).toBe('192.0.2.3');
  });
  it('настройки записи сразу загружают политику и учитывают её черновик',async()=>{
    const w=await settings('rec');expect(w.find('select[aria-label="Внутренние звонки"]').exists()).toBe(true);await w.get('select[aria-label="Внутренние звонки"]').setValue('none');
    const event=new Event('beforeunload',{cancelable:true});window.dispatchEvent(event);expect(event.defaultPrevented).toBe(true);expect(writes).toHaveLength(0);
    await button(w,'Сохранить политику').trigger('click');await flushPromises();expect(writes[0].url).toBe('/api/recording-policy');expect(w.text()).not.toContain('Есть несохранённые изменения');
  });
  it('панель скрыта без settings.edit; закрытие панели с черновиком требует подтверждения',async()=>{
    perms.clear();const hidden=keep(mount(SectionSettings,{props:{section:'phones',title:'Телефоны'}}));expect(hidden.find('button').exists()).toBe(false);hidden.unmount();wrappers.pop();
    perms.add('settings.edit');const w=keep(mount(SectionSettings,{props:{section:'phones',title:'Телефоны'},global:{stubs:{ApplyBar:true,BrandingPanel:true}}}));await w.get('button').trigger('click');await flushPromises();await w.get('input[aria-label="Адрес SIP-сервера"]').setValue('192.0.2.9');await w.findAll('button')[0].trigger('click');expect(w.find('input').exists()).toBe(true);
  });
  it('общая форма защищает несколько черновиков одним подтверждением',async()=>{
    const fields=[{key:'station.name',label:'Название',hint:'Имя станции'}];const a=keep(mount(SettingsForm,{props:{fields}})),b=keep(mount(SettingsForm,{props:{fields}}));await flushPromises();await a.get('input').setValue('A');await b.get('input').setValue('B');
    history.replaceState(null,'','#/calls');window.dispatchEvent(new HashChangeEvent('hashchange',{oldURL:'http://localhost/#/settings'}));expect(confirm).toHaveBeenCalledOnce();
  });
  it('только settings.edit открывает настройки входа без управления пользователями',async()=>{
    history.replaceState(null,'','#/users?tab=login');const w=keep(shallowMount(UsersView));expect(w.findAll('[role="tab"]').map(t=>t.text())).toEqual(['Политика паролей','Вход в портал']);expect(w.findComponent({name:'SettingsView'}).exists()).toBe(true);
  });
  it('журнал действий доступен аудитору отдельно; сертификаты требуют nodes.manage',async()=>{
    perms.clear();perms.add('audit.view');history.replaceState(null,'','#/audit');const w=keep(shallowMount(Shell));await flushPromises();expect(w.findComponent({name:'SystemToolView'}).props('kind')).toBe('audit');
    history.replaceState(null,'','#/certs');window.dispatchEvent(new HashChangeEvent('hashchange'));await flushPromises();expect(w.findComponent({name:'SystemToolView'}).exists()).toBe(false);expect(visibleMenu(p=>perms.has(p)).flatMap(g=>g.items).some(i=>i.id==='audit')).toBe(true);
  });
  it('старые адреса системных вкладок сохраняют назначение',async()=>{
    perms.clear();perms.add('nodes.manage');history.replaceState(null,'','#/maintenance?tab=certs');const w=keep(shallowMount(Shell));await flushPromises();expect(location.hash).toBe('#/certs');expect(w.findComponent({name:'SystemToolView'}).props('kind')).toBe('certs');
  });
  it('аудитор без заданной страницы попадает в свой журнал',async()=>{
    perms.clear();perms.add('audit.view');history.replaceState(null,'',location.pathname);const w=keep(shallowMount(Shell));await flushPromises();expect(w.findComponent({name:'SystemToolView'}).props('kind')).toBe('audit');
  });
  it('переадресация открывается отдельно без расширения прав на номера',async()=>{
    perms.clear();perms.add('forwarding.edit');history.replaceState(null,'','#/extensions?tab=forwarding');const w=keep(shallowMount(Shell));await flushPromises();
    expect(location.hash).toBe('#/forwarding');expect(w.findComponent({name:'ForwardingView'}).exists()).toBe(true);expect(w.findComponent({name:'ExtensionsView'}).exists()).toBe(false);
    expect(visibleMenu(p=>perms.has(p)).flatMap(g=>g.items).map(i=>i.id)).toEqual(['forwarding']);
  });
});
