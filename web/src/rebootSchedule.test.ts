import { mount, flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import RebootSchedule from "./components/RebootSchedule.vue";

const sched = { enabled: true, days: ["пн", "пт"], time: "03:30", batch_size: 4, pause_seconds: 30, last_run: "2026-10-23" };
function respond(fetchMock: ReturnType<typeof vi.fn>) {
  fetchMock.mockImplementation(async (_u: string, init?: RequestInit) => ({
    ok: true, status: 200, headers: new Headers({ "content-type": "application/json" }),
    json: async () => (init?.body ? JSON.parse(init.body as string) : sched), text: async () => "",
  }));
}

describe("RebootSchedule", () => {
  beforeEach(() => {
    HTMLDialogElement.prototype.showModal = vi.fn();
    HTMLDialogElement.prototype.close = vi.fn();
  });

  it("загружает расписание и сохраняет изменённое", async () => {
    const fetchMock = vi.fn();
    respond(fetchMock);
    vi.stubGlobal("fetch", fetchMock);
    const w = mount(RebootSchedule);
    await (w.vm as unknown as { open: () => Promise<void> }).open();
    await flushPromises();
    expect(w.text()).toContain("Последний запуск по расписанию: 2026-10-23");
    const days = w.findAll(".days input").filter((i) => (i.element as HTMLInputElement).checked);
    expect(days).toHaveLength(2);
    await w.find('input[type="number"]').setValue(7);
    await w.find("form").trigger("submit");
    await flushPromises();
    const put = fetchMock.mock.calls.find((c) => c[1]?.method === "PUT");
    const body = JSON.parse(put![1].body);
    expect(body).toMatchObject({ enabled: true, days: ["пн", "пт"], time: "03:30", batch_size: 7, pause_seconds: 30 });
    expect(w.text()).toContain("Расписание сохранено");
  });

  it("не даёт включить расписание без дней и у каждого поля есть подсказка", async () => {
    const fetchMock = vi.fn();
    respond(fetchMock);
    vi.stubGlobal("fetch", fetchMock);
    const w = mount(RebootSchedule);
    await (w.vm as unknown as { open: () => Promise<void> }).open();
    await flushPromises();
    for (const el of w.findAll("input, button")) expect(el.attributes("title")).toBeTruthy();
    for (const i of w.findAll(".days input")) await i.setValue(false);
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(w.text()).toContain("Выберите хотя бы один день недели");
    expect(fetchMock.mock.calls.some((c) => c[1]?.method === "PUT")).toBe(false);
  });
});
