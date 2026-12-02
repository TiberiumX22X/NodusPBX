import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import DevicesView from "./views/DevicesView.vue";
vi.mock("./session", () => ({ can: () => true }));

const device = {
  id: 7, mac: "00:15:65:AA:00:01", model_id: 1, extension_id: 10, number: "1001",
  state: "assigned", keys: [], params: {}, last_fetch_at: null, last_ip: null,
};

beforeEach(() => {
  HTMLDialogElement.prototype.showModal = vi.fn();
  HTMLDialogElement.prototype.close = vi.fn();
  vi.stubGlobal("confirm", vi.fn(() => true));
});
afterEach(() => { vi.restoreAllMocks(); });

describe("исправление MAC в реестре телефонов", () => {
  it("редактирует MAC и передаёт прежний MAC вместе с назначением", async () => {
    const writes: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.method === "PUT") { writes.push(JSON.parse(init.body as string)); return new Response("{}"); }
      const data = url.startsWith("/api/devices") ? [device]
        : url === "/api/phone-models" ? [{ id: 1, name: "Телефон", key_count: 3 }]
        : url === "/api/extensions" ? [{ id: 10, number: "1001", name: "Тест" }] : [];
      return new Response(JSON.stringify(data));
    }));
    const w = mount(DevicesView);
    await flushPromises();
    await w.findAll("button").find(b => b.text() === "Изменить")!.trigger("click");
    const mac = w.get('input[placeholder="00:15:65:AA:00:01"]');
    expect(mac.attributes("disabled")).toBeUndefined();
    await mac.setValue("00:15:65:AA:00:09");
    await w.findAll("form").find(f => f.element.contains(mac.element))!.trigger("submit");
    await flushPromises();
    expect(writes[0]).toMatchObject({ mac: "00:15:65:AA:00:09", expected_mac: device.mac, extension_id: 10 });
    expect(confirm).toHaveBeenCalledOnce();
    w.unmount();
  });
});
