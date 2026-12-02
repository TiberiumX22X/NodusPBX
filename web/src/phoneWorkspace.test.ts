import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PhoneConnect from "./components/PhoneConnect.vue";
import PhoneAssignment from "./components/PhoneAssignment.vue";
import PhoneParams from "./components/PhoneParams.vue";
import GlobalSearch from "./components/GlobalSearch.vue";
vi.mock("./session", () => ({ can: (p: string) => p === "devices.edit" }));
const options = { employees: [], extensions: [{ id: 10, number: "1001", name: "Иванов" }], can_create_extension: false };
let requests: { url: string; body: any }[];
beforeEach(() => {
  requests = [];
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLDialogElement.prototype.close = function () { this.removeAttribute("open"); this.dispatchEvent(new Event("close")); };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    requests.push({ url, body });
    const result = url === "/api/phone-models" ? [{ id: 1, name: "Тест", key_count: 3 }]
      : url === "/api/phone-workspace/options" ? options
      : url === "/api/phone-workspace/connect" ? { id: 3, number: "1001" }
      : url === "/api/phone-workspace/assign" ? { token: "preview-token", rows: [] }
      : [];
    return new Response(JSON.stringify(result), { status: 200 });
  }));
});
describe("Подключение и пакетное назначение", () => {
  it("мастер сохраняет MAC, модель и номер только после третьего шага", async () => {
    const w = mount(PhoneConnect); (w.vm as any).open(); await flushPromises();
    await w.find("input").setValue("00:15:65:AA:00:01"); await w.find("select").setValue("1");
    await w.find("form").trigger("submit");
    await w.find("select").setValue("10"); await w.find("form").trigger("submit");
    expect(requests.some(r => r.url.endsWith("/connect"))).toBe(false);
    await w.find("form").trigger("submit"); await flushPromises();
    expect(requests.find(r => r.url.endsWith("/connect"))?.body).toMatchObject({ model_id: 1, extension_id: 10, mac: "00:15:65:AA:00:01" });
    expect(w.emitted("connected")).toHaveLength(1); w.unmount();
  });
  it("после редактирования строки повторно требует предпросмотр", async () => {
    const w = mount(PhoneAssignment); (w.vm as any).open([]); await flushPromises();
    await w.get('input[aria-label="MAC строки 1"]').setValue("001565aa0001");
    await w.get('select[aria-label="Модель строки 1"]').setValue("1");
    const btn = (name: string) => w.findAll("button").find(b => b.text() === name)!;
    expect(btn("Применить назначения").attributes("disabled")).toBeDefined();
    await btn("Предпросмотр").trigger("click"); await flushPromises();
    expect(btn("Применить назначения").attributes("disabled")).toBeUndefined();
    await w.get('input[aria-label="MAC строки 1"]').setValue("001565aa0002");
    expect(btn("Применить назначения").attributes("disabled")).toBeDefined(); w.unmount();
  });
  it("снятие исключения возвращает наследование, а не отправляет пустое значение", async () => {
    const w = mount(PhoneParams, { props: { modelValue: { brightness: 40 }, inherited: { brightness: 70 } } });
    const label = w.findAll("label").find(l => l.text().includes("Яркость"))!;
    await label.find('input[type="checkbox"]').setValue(false);
    expect(w.emitted("update:modelValue")?.[0]?.[0]).toEqual({}); w.unmount();
  });
  it("общий поиск не предлагает разделы без права", async () => {
    const w = mount(GlobalSearch); await w.get('input[type="search"]').setValue("Профили"); await w.find("form").trigger("submit"); await flushPromises();
    expect(w.text()).toContain("Профили аппаратов");
    expect(w.find('a[href="#/settings"]').exists()).toBe(false);
    await w.get('input[type="search"]').setValue("Настройки"); await w.find("form").trigger("submit"); await flushPromises();
    expect(w.find('a[href="#/settings"]').exists()).toBe(false); w.unmount();
  });
});
