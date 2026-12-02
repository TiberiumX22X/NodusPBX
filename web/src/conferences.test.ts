import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import Workspace from './views/ConferenceWorkspaceView.vue';
import Operator from './views/ConferenceOperatorView.vue';
import Planner from './views/ConferencePlannerView.vue';
import History from './views/ConferenceHistoryView.vue';
import { session } from './session';

const members=[{id:1,number:'7000',name:'Анна'},{id:2,number:'7001',name:'Борис'},{id:3,number:'7002',name:'Виктор'}];
const rooms=[{id:1,number:'6000',name:'Планёрка',enabled:true,max_participants:20,record:true,pin:null,moderator_pin:null,moderators:[]},{id:2,number:'6001',name:'Совещание',enabled:true,max_participants:20,record:false,pin:null,moderator_pin:null,moderators:[]}];
const template={id:1,name:'Утро',room_id:1,member_ids:[1,2]};
let wrapper:VueWrapper|undefined;
let writes:{method:string;url:string;body:Record<string,unknown>}[];
let liveFail=false;
function mocks(){
  writes=[];
  vi.stubGlobal('fetch',vi.fn(async(url:string,init?:RequestInit)=>{
    const method=init?.method??'GET';
    if(method!=='GET'){writes.push({method,url,body:init?.body?JSON.parse(init.body as string):{}});return new Response(JSON.stringify({called:1,already_in:1,failed:0,kicked:1,changed:1}));}
    if(url.endsWith('/live')){
      if(liveFail)return new Response('{"detail":"Нет AMI"}',{status:503});
      return new Response(JSON.stringify(url.includes('/2/')?{participants:[{channel:'PJSIP/7000-1',number:'7000',name:'Анна',moderator:true,muted:false,seconds:32,since:null}],absent:[]}:{participants:[],absent:[{number:'7001',name:'Борис',status:'вызов идёт'}]}));
    }
    if(url.includes('/conference-history'))return new Response(JSON.stringify({total:1,items:[{id:1,room_number:'6000',room_name:'Планёрка',title:'Утро',source:'schedule',started_at:'2026-11-09T05:00:00Z',state:'sent',note:'Отправлено: 1',calls:[{id:1,caller:'6000',callee:'7001',disposition:'answered',answered_at:'2026-11-09T05:00:10Z',ended_at:'2026-11-09T05:10:00Z',billsec:590,recording_id:5}]}]}));
    const data:Record<string,unknown>={'/api/conference-rooms':rooms,'/api/conference-directory':members,'/api/conference-groups':[{id:1,name:'Группа',members:members.slice(0,2)}],'/api/conference-templates':[template],'/api/conference-schedules':[]};
    return new Response(JSON.stringify(data[url]??[]));
  }));
}
const button=(w:VueWrapper,text:string)=>w.findAll('button').find(b=>b.text()===text)!;
beforeEach(()=>{vi.useFakeTimers();vi.stubGlobal('confirm',vi.fn(()=>true));session.permissions=['conferences.operate'];session.timezone='Asia/Yekaterinburg';liveFail=false;mocks();});
afterEach(()=>{wrapper?.unmount();wrapper=undefined;vi.useRealTimers();vi.restoreAllMocks();vi.unstubAllGlobals();});

describe('рабочее место конференций',()=>{
  it('показывает активные комнаты первыми и корректно называет состояние микрофона',async()=>{
    wrapper=mount(Operator);await flushPromises();
    expect(wrapper.findAll('.room-choice')[0]!.text()).toContain('6001');
    await wrapper.findAll('.room-choice')[0]!.trigger('click');
    expect(wrapper.get('.participants').text()).toContain('Микрофон включён');
    expect(wrapper.get('.participants').text()).not.toContain('Говорит');
    expect(wrapper.text()).toContain('Анна');
  });
  it('не даёт повторно набирать уже звонящего участника',async()=>{
    wrapper=mount(Operator);await flushPromises();
    expect((button(wrapper,'Перезвонить').element as HTMLButtonElement).disabled).toBe(true);
    expect(writes).toHaveLength(0);
  });
  it('приглашает выбранных по поиску имени и очищает выбор после успеха',async()=>{
    wrapper=mount(Operator);await flushPromises();
    await wrapper.get('input[aria-label="Поиск участника"]').setValue('Виктор');
    await button(wrapper,'7002 · Виктор').trigger('click');
    await button(wrapper,'Пригласить выбранных (1)').trigger('click');await flushPromises();
    expect(writes[0]).toEqual({method:'POST',url:'/api/conference-rooms/1/invite-members',body:{member_ids:[3]}});
    expect(wrapper.text()).toContain('Пригласить выбранных (0)');
  });
  it('при потере актуального состояния блокирует команды',async()=>{
    liveFail=true;wrapper=mount(Operator);await flushPromises();
    expect(wrapper.text()).toContain('Нет актуального состояния');
    expect(wrapper.findAll('.room-detail > .toolbar button, .group-call button, .room-footer button').every(b=>(b.element as HTMLButtonElement).disabled)).toBe(true);
  });
  it('завершение комнаты требует явного подтверждения и отправляет команду один раз',async()=>{
    wrapper=mount(Operator);await flushPromises();
    await button(wrapper,'Завершить конференцию').trigger('click');await flushPromises();
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('ожидающие приглашения отменены'));
    expect(writes.filter(w=>w.url.endsWith('/end'))).toHaveLength(1);
  });
  it('после закрытия экрана не возобновляет опрос',async()=>{
    wrapper=mount(Operator);await flushPromises();wrapper.unmount();wrapper=undefined;
    const count=vi.mocked(fetch).mock.calls.length;await vi.advanceTimersByTimeAsync(10000);expect(vi.mocked(fetch).mock.calls.length).toBe(count);
  });
  it('единые вкладки отделяют группы от комнат и открывают шаблоны',async()=>{
    wrapper=mount(Workspace);await flushPromises();
    expect(wrapper.get('nav').text()).toContain('Расписание');
    await button(wrapper,'Группы').trigger('click');await flushPromises();
    expect(wrapper.text()).toContain('7000 · Анна');expect(wrapper.findAll('button').some(b=>b.text()==='Создать комнату')).toBe(false);
    await button(wrapper,'Шаблоны').trigger('click');await flushPromises();expect(wrapper.text()).toContain('Собрать участников');
  });
});
describe('шаблоны, расписание и история',()=>{
  it('сохраняет выбранных участников и комнату в шаблон',async()=>{
    wrapper=mount(Planner,{props:{mode:'templates',draft:{roomId:1,members:[1,3]}}});await flushPromises();
    await wrapper.get('input[maxlength="128"]').setValue('Ежедневная встреча');await wrapper.get('form').trigger('submit');await flushPromises();
    expect(writes[0]).toEqual({method:'POST',url:'/api/conference-templates',body:{name:'Ежедневная встреча',room_id:1,member_ids:[1,3],muted_member_ids:[]}});
  });
  it('передаёт местное время в часовом поясе станции, независимо от браузера',async()=>{
    wrapper=mount(Planner,{props:{mode:'schedule'}});await flushPromises();await button(wrapper,'Добавить расписание').trigger('click');
    await wrapper.get('input[type="datetime-local"]').setValue('2027-01-10T10:00');await wrapper.get('form').trigger('submit');await flushPromises();
    expect(writes[0]!.body).toMatchObject({next_run_at:'2027-01-10T10:00',timezone:'Asia/Yekaterinburg',recurrence:'once',template_id:1});
  });
  it('скрывает проигрыватели без права прослушивания',async()=>{
    wrapper=mount(History);await flushPromises();expect(wrapper.find('audio').exists()).toBe(false);expect(wrapper.text()).toContain('По расписанию');
    wrapper.unmount();session.permissions.push('recordings.listen');wrapper=mount(History);await flushPromises();expect(wrapper.get('audio').attributes('src')).toBe('/api/recordings/5/audio');
  });
});
