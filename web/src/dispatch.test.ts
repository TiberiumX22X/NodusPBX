import { flushPromises, mount, type VueWrapper } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import DispatchView from "./views/DispatchView.vue";

const board = [
  { number: "7000", name: "Первый", state: "talking", state_title: "Разговаривает", peer: "7001", peer_name: "Второй", seconds: 30 },
  { number: "7001", name: "Второй", state: "free", state_title: "Свободен", peer: "", peer_name: "", seconds: 0 },
  { number: "7002", name: "Третий", state: "offline", state_title: "Не в сети", peer: "", peer_name: "", seconds: 0 },
];
const call = (id: string, peer: string) => ({ id, channel: `PJSIP/7000-${id}`, peer, peer_name: peer, ringing: false, can_transfer: true, incoming: true, seconds: 30 });
let wrapper: VueWrapper | undefined;
beforeEach(() => { vi.useFakeTimers(); localStorage.clear(); localStorage.setItem("nodus.dispatch.ext", "7000"); });
afterEach(() => { wrapper?.unmount(); vi.useRealTimers(); vi.restoreAllMocks(); });

async function start(calls = [call("00000001", "7001")], live = true, tiles = board, favorites: string[] = []) {
  const posts: Record<string, unknown>[] = [];
  const writes: { method: string; url: string }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method && init.method !== 'GET') writes.push({ method: init.method, url });
    if (init?.method === "POST") { posts.push(JSON.parse(init.body as string)); return new Response('{"message":"Вызов переведён"}'); }
    if (url.includes("/state")) return new Response(JSON.stringify({ board: tiles, calls, live, connections: [{ id: 'b1', participants: [{ number: '7000', name: 'Первый' }, { number: '7001', name: 'Второй' }], seconds: 30 }] }));
    if (url.endsWith('/favorites')) return new Response(JSON.stringify(favorites));
    return new Response("[]");
  }));
  wrapper = mount(DispatchView, { global: { stubs: { SoftphonePanel: true } } });
  await flushPromises(); return { w: wrapper, posts, writes };
}

describe("диспетчер", () => {
  it("при нескольких разговорах требует выбрать конкретный и отправляет его канал", async () => {
    const { w, posts } = await start([call("00000001", "7001"), call("00000002", "7002")]);
    expect(w.findAll("button").filter(b => b.text() === "Перевести сюда").every(b => (b.element as HTMLButtonElement).disabled)).toBe(true);
    await w.get('select[title^="Выберите разговор"]').setValue("00000002");
    await w.findAll("button").find(b => b.text() === "Перевести сюда")!.trigger("click");
    await w.findAll("button").find(b => b.text() === "Перевести")!.trigger("click"); await flushPromises();
    expect(posts[0]).toEqual({ ext: "7000", target: "7001", channel: "PJSIP/7000-00000002" });
  });
  it("при потере AMI предупреждает и не разрешает перевод", async () => {
    const { w } = await start(undefined, false);
    expect(w.text()).toContain("Нет актуальной связи с Asterisk");
    expect(w.findAll("button").some(b => b.text() === "Перевести сюда" && !(b.element as HTMLButtonElement).disabled)).toBe(false);
  });
  it("фильтр «В сети» убирает отключённые номера", async () => {
    const { w } = await start();
    expect(w.findAll(".tile")).toHaveLength(3);
    await w.get('select[title^="Скрыть отключённые"]').setValue("online");
    expect(w.findAll(".tile")).toHaveLength(2);
    expect(w.findAll(".tile").map(t => t.text()).join(" ")).not.toContain("7002");
  });
  it("компактное табло показывает собеседников и ставит частые номера первыми", async () => {
    const tiles = board.map((b, i) => ({ ...b, calls_7d: i * 10 }));
    const { w } = await start(undefined, true, tiles);
    expect(w.get('.board-panel').classes()).toContain('compact');
    expect(w.findAll('.tile .top > .strong').map(n => n.text())).toEqual(['7002', '7001', '7000']);
    expect(w.get('.pairs').text()).toContain('Второй');
    expect(w.get('.tile.talking .peer').text()).toContain('7001 Второй');
    const headings = w.findAll('h2').map(h => h.text());
    expect(headings.findIndex(h => h.startsWith('Табло добавочных'))).toBeLessThan(headings.indexOf('Справочник'));
  });
  it("поиск на табло находит также текущего собеседника", async () => {
    const { w } = await start();
    await w.get('input[placeholder="номер, имя или собеседник"]').setValue('Второй');
    expect(w.findAll('.tile .top > .strong').map(n => n.text())).toEqual(['7000', '7001']);
  });
  it("избранные закрепляются в начале и сохраняются прежним API пользователя", async () => {
    const { w, writes } = await start();
    await w.get('button[aria-label="Добавить 7002 в избранное"]').trigger('click');
    await flushPromises();
    expect(w.findAll('.tile .top > .strong')[0]!.text()).toBe('7002');
    expect(writes).toContainEqual({ method: 'PUT', url: '/api/dispatch/favorites/7002' });
    await w.findAll('button').find(b => b.text() === 'Крупнее')!.trigger('click');
    expect(w.get('.board-panel').classes()).toContain('comfortable');
    expect(JSON.parse(localStorage.getItem('nodus.dispatch.board.preferences.v1')!).density).toBe('comfortable');
  });
  it("кнопка перехвата остаётся доступна на компактной плитке", async () => {
    const tiles = board.map(b => b.number === '7001' ? { ...b, state: 'ringing', state_title: 'Звонит' } : b);
    const { w, posts } = await start([], true, tiles);
    await w.findAll('button').find(b => b.text() === 'Перехватить')!.trigger('click'); await flushPromises();
    expect(posts[0]).toEqual({ ext: '7000', target: '7001' });
  });
});
