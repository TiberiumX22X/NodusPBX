import { flushPromises, mount, type VueWrapper } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import WallboardView from './views/WallboardView.vue';

interface BoardRow { number: string; name: string; state: string; state_title: string; peer: string; peer_name?: string; seconds?: number; calls_7d: number; talk_seconds_7d?: number }
const board: BoardRow[] = [
  { number: '7000', name: 'Первый', state: 'free', state_title: 'Свободен', peer: '', calls_7d: 2, talk_seconds_7d: 120 },
  { number: '7001', name: 'Второй', state: 'talking', state_title: 'Разговаривает', peer: '7002', peer_name: 'Третий', seconds: 65, calls_7d: 5, talk_seconds_7d: 300 },
  { number: '7002', name: 'Третий', state: 'talking', state_title: 'Разговаривает', peer: '7001', peer_name: 'Второй', seconds: 65, calls_7d: 8, talk_seconds_7d: 500 },
  { number: '7003', name: 'Четвёртый', state: 'offline', state_title: 'Не в сети', peer: '', calls_7d: 0 },
];
const initial = () => ({ summary: { calls_now: 1, calls_today: 20, missed_today: 2 }, counts: { free: 1, offline: 1 }, waiting: [], alerts: [] as unknown[], board, live: true,
  connections: [{ id: 'b1', participants: [{ number: '7001', name: 'Второй' }, { number: '7002', name: 'Третий' }], seconds: 65 }] });
let w: VueWrapper | undefined;
beforeEach(() => { vi.useFakeTimers(); localStorage.clear(); });
afterEach(() => { w?.unmount(); vi.useRealTimers(); vi.restoreAllMocks(); });
async function start(data = initial()) {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify(data))));
  w = mount(WallboardView); await flushPromises(); return w;
}
const numbers = (view: VueWrapper) => view.findAll('.tn').map(n => n.text());

describe('отдельное табло', () => {
  it('по умолчанию компактно и ставит часто разговаривающих первыми', async () => {
    const v = await start();
    expect(v.get('.wb').classes()).toContain('compact');
    expect(numbers(v)).toEqual(['7002', '7001', '7000', '7003']);
    expect(v.get('.pairs').text()).toContain('Второй');
    expect(v.get('.pairs').text()).toContain('Третий');
    expect(v.get('.pairs').text()).toContain('↔');
    expect(v.findAll('.peer').map(p => p.text()).join(' ')).toContain('7002 Третий');
  });
  it('поиск находит также собеседника, фильтр скрывает офлайн', async () => {
    const v = await start();
    await v.get('input').setValue('Третий');
    expect(numbers(v)).toEqual(['7002', '7001']);
    await v.get('input').setValue('');
    await v.get('select[aria-label="Состояние номеров"]').setValue('online');
    expect(numbers(v)).not.toContain('7003');
  });
  it('закрепление и размер сохраняются после повторного открытия', async () => {
    const v = await start();
    await v.get('button[aria-label="Закрепить 7000"]').trigger('click');
    expect(numbers(v)[0]).toBe('7000');
    await v.findAll('button').find(b => b.text() === 'Крупнее')!.trigger('click');
    v.unmount(); w = mount(WallboardView); await flushPromises();
    expect(numbers(w)[0]).toBe('7000');
    expect(w.get('.wb').classes()).toContain('comfortable');
    expect(w.get('button[aria-label="Открепить 7000"]').attributes('aria-pressed')).toBe('true');
  });
  it('обновление длительности не переставляет плитки при сортировке по частоте', async () => {
    const data = initial(); const v = await start(data);
    const previous = numbers(v);
    data.board = data.board.map(b => ({ ...b, seconds: 300 }));
    await vi.advanceTimersByTimeAsync(3000); await flushPromises();
    expect(numbers(v)).toEqual(previous);
    await v.get('select[aria-label="Порядок номеров"]').setValue('number');
    expect(numbers(v)).toEqual(['7000', '7001', '7002', '7003']);
  });
  it('предупреждает при недоступности AMI и сохраняет тревоги', async () => {
    const data = initial(); data.live = false;
    data.alerts = [{ id: 1, scenario: 'Учебная тревога', kind_title: 'Оповещение', answered: 2, total: 3 }];
    const v = await start(data);
    expect(v.get('.err').text()).toContain('Нет свежего состояния');
    expect(v.get('.banner').text()).toContain('Учебная тревога');
    expect(v.get('.wb').classes()).toContain('alarm');
  });
  it('при потере портала оставляет последнее табло и помечает его устаревшим', async () => {
    const v = await start();
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline'); }));
    await vi.advanceTimersByTimeAsync(3000); await flushPromises();
    expect(v.get('.err').text()).toContain('Нет связи с порталом');
    expect(v.get('.updated').text()).toContain('Данные устарели');
    expect(numbers(v)).toHaveLength(4);
  });
});
