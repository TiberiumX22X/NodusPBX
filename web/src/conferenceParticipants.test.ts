import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import Participants from './components/ConferenceParticipants.vue';
import Operator from './views/ConferenceOperatorView.vue';
import Groups from './views/ConferencesView.vue';
import { session } from './session';

let wrapper:VueWrapper|undefined;
const people=Array.from({length:50},(_,i)=>({number:String(7000+i),name:i===49?'Последний сотрудник':`Сотрудник ${i+1}`,channel:`PJSIP/${7000+i}-leg`,moderator:i===0,muted:i%2===0,seconds:60+i,since:null}));
beforeEach(()=>{session.permissions=['conferences.operate'];vi.useFakeTimers();});
afterEach(()=>{wrapper?.unmount();vi.useRealTimers();vi.restoreAllMocks();vi.unstubAllGlobals();Reflect.deleteProperty(HTMLDialogElement.prototype,'showModal');Reflect.deleteProperty(HTMLDialogElement.prototype,'close');});

it('показывает 50 компактных карточек и ищет человека по имени',async()=>{
  wrapper=mount(Participants,{props:{people,blocked:false}});
  expect(wrapper.findAll('.participant-card')).toHaveLength(50);
  await wrapper.get('input').setValue('Последний');expect(wrapper.findAll('.participant-card')).toHaveLength(1);expect(wrapper.text()).toContain('7049');
  await wrapper.get('input').setValue('');await wrapper.get('select').setValue('muted');expect(wrapper.findAll('.participant-card')).toHaveLength(25);
});
it('разворачивает список и закрывает по Escape, сохраняя поиск',async()=>{
  wrapper=mount(Participants,{props:{people,blocked:false},attachTo:document.body});
  await wrapper.get('input').setValue('7000');await wrapper.get('header button').trigger('click');
  expect(wrapper.attributes('role')).toBe('dialog');expect(wrapper.classes()).toContain('expanded');
  await wrapper.trigger('keydown',{key:'Escape'});expect(wrapper.classes()).not.toContain('expanded');expect(wrapper.get('input').element.value).toBe('7000');
});
it('явно различает включение и выключение и отправляет нужный канал',async()=>{
  wrapper=mount(Participants,{props:{people,blocked:false}});
  const muted=wrapper.findAll('.participant-card')[0]!;expect(muted.get('.mic-enable').text()).toBe('Включить');
  const open=wrapper.findAll('.participant-card')[1]!;expect(open.get('.mic-disable').text()).toBe('Выключить');
  await muted.get('.mic-enable').trigger('click');expect(wrapper.emitted('mute')![0]![0]).toMatchObject({channel:'PJSIP/7000-leg'});
  await wrapper.setProps({blocked:true});expect(wrapper.findAll('.person-actions button').every(b=>(b.element as HTMLButtonElement).disabled)).toBe(true);
});

const directory=[{id:1,number:'7000',name:'Первый',start_muted:true},{id:2,number:'7002',name:'Второй',start_muted:false}];
function mockPortal(){const posts:{url:string;body:unknown}[]=[];vi.stubGlobal('fetch',vi.fn(async(url:string,init?:RequestInit)=>{
  if(init?.method&&init.method!=='GET'){posts.push({url,body:JSON.parse(init.body as string)});return new Response('{"called":1,"already_in":0,"failed":0}');}
  let data:unknown=[];
  if(url.endsWith('/conference-rooms'))data=[{id:1,number:'6000',name:'Планёрка',enabled:true,max_participants:50,record:false,moderators:[]}];
  if(url.endsWith('/conference-directory'))data=directory;
  if(url.endsWith('/conference-groups'))data=[{id:1,name:'Группа',members:directory}];
  if(url.endsWith('/live'))data={participants:[],absent:[]};
  return new Response(JSON.stringify(data));}));return posts;}
it('приглашает один внутренний номер с выбранным начальным микрофоном',async()=>{
  const posts=mockPortal();wrapper=mount(Operator);await flushPromises();
  await wrapper.get('.single-invite input[inputmode="numeric"]').setValue('9999');expect((wrapper.get('.single-invite button').element as HTMLButtonElement).disabled).toBe(true);
  await wrapper.get('.single-invite input[inputmode="numeric"]').setValue('7002');await wrapper.get('.single-invite input[type="checkbox"]').setValue(true);await wrapper.get('.single-invite').trigger('submit');await flushPromises();
  expect(posts[0]).toEqual({url:'/api/conference-rooms/1/call',body:{number:'7002',start_muted:true}});
});
it('редактирует начальный микрофон каждого участника группы',async()=>{
  const posts=mockPortal();Object.defineProperty(HTMLDialogElement.prototype,'showModal',{configurable:true,value:function(this:HTMLDialogElement){this.open=true;}});Object.defineProperty(HTMLDialogElement.prototype,'close',{configurable:true,value:function(this:HTMLDialogElement){this.open=false;}});
  wrapper=mount(Groups,{props:{section:'groups'}});await flushPromises();await wrapper.findAll('button').find(b=>b.text()==='Изменить')!.trigger('click');
  const dialog=wrapper.get('dialog[open]');expect((dialog.findAll('.mode-list select')[0]!.element as HTMLSelectElement).value).toBe('muted');
  await dialog.findAll('.mode-list select')[1]!.setValue('muted');await dialog.get('form').trigger('submit');await flushPromises();
  expect(posts[0]).toEqual({url:'/api/conference-groups/1',body:{name:'Группа',member_ids:[1,2],muted_member_ids:[1,2]}});
});
