import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import ScanDialog from "./components/ScanDialog.vue";

const ROWS = [
  { ip: "192.168.5.10", mac: "00:0B:82:AA:BB:01", vendor: "Grandstream", model: "GXP2170", is_phone: true, web: true, registered: false, number: null, model_id: 7 },
  { ip: "192.168.5.11", mac: "00:15:65:00:00:01", vendor: "Yealink", model: "", is_phone: true, web: true, registered: true, number: "1001", model_id: null },
  { ip: "192.168.5.12", mac: null, vendor: "", model: "", is_phone: false, web: true, registered: false, number: null, model_id: null },
];
function mockApi() {
  const calls: { m: string; u: string; b?: unknown }[] = [];
  HTMLDialogElement.prototype.showModal = function () {};
  HTMLDialogElement.prototype.close = function () {};
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ m: init?.method ?? "GET", u: url, b: typeof init?.body === "string" ? JSON.parse(init.body) : undefined });
    let body: unknown = {};
    if (url.endsWith("/suggest")) body = { cidr: "192.168.5.0/24" };
    else if (url === "/api/network-scan") body = init?.method === "POST" ? { cidr: "192.168.5.0/24", total: 254 } : { state: "done", done: 254, total: 254, rows: ROWS };
    return new Response(JSON.stringify(body), { status: init?.method === "POST" && url === "/api/network-scan" ? 202 : 200 });
  }));
  return calls;
}
const MODELS = [{ id: 7, name: "GXP2170" }] as never;

describe("ScanDialog", () => {
  it("scans, shows phones and adds the chosen one", async () => {
    const calls = mockApi();
    const w = mount(ScanDialog, { props: { models: MODELS } });
    await (w.vm as unknown as { open: () => Promise<void> }).open();
    await flushPromises();
    expect((w.find('input[aria-label="Подсеть"]').element as HTMLInputElement).value).toBe("192.168.5.0/24");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(calls.some((c) => c.m === "POST" && c.u === "/api/network-scan")).toBe(true);
    expect(w.text()).toContain("00:0B:82:AA:BB:01");
    expect(w.text()).toContain("В реестре, номер 1001");
    expect(w.text()).not.toContain("192.168.5.12"); // не телефон скрыт
    await w.find('input[aria-label="Выбрать 192.168.5.10"]').setValue(true);
    await w.findAll("button").find((b) => b.text().startsWith("Добавить в реестр"))!.trigger("click");
    await flushPromises();
    const post = calls.find((c) => c.m === "POST" && c.u === "/api/devices");
    expect(post?.b).toMatchObject({ mac: "00:0B:82:AA:BB:01", model_id: 7 });
    expect(w.emitted("added")?.[0]).toEqual([1]);
  });
  it("does not offer registered phones for adding", async () => {
    mockApi();
    const w = mount(ScanDialog, { props: { models: MODELS } });
    await (w.vm as unknown as { open: () => Promise<void> }).open();
    await flushPromises();
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(w.find('input[aria-label="Выбрать 192.168.5.11"]').attributes("disabled")).toBeDefined();
  });
});
