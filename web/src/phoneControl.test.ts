import { mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import PhoneControl from "./components/PhoneControl.vue";
import { PHONE_COMMANDS } from "./phoneCommands";
import type { DeviceRow } from "./api";

const dev = { id: 5, mac: "00:15:65:AA:00:05", number: "7000" } as unknown as DeviceRow;

describe("phoneCommands", () => {
  it("у каждой команды есть название и подсказка, опасные требуют подтверждения", () => {
    for (const c of PHONE_COMMANDS) {
      expect(c.label.length).toBeGreaterThan(3);
      expect(c.title.length).toBeGreaterThan(10);
    }
    expect(PHONE_COMMANDS.find((c) => c.id === "reset")?.confirm).toBeTruthy();
    expect(PHONE_COMMANDS.find((c) => c.id === "reset")?.bulk).toBe(false);
  });
});

describe("PhoneControl", () => {
  beforeEach(() => {
    HTMLDialogElement.prototype.showModal = vi.fn();
    HTMLDialogElement.prototype.close = vi.fn();
  });

  it("отправляет команду и показывает ответ телефона", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true, status: 200, headers: new Headers({ "content-type": "application/json" }),
      json: async () => ({ command: "status", results: [{ device_id: 5, mac: dev.mac, ok: true, error: null, text: "line1 idle" }] }),
      text: async () => "",
    });
    vi.stubGlobal("fetch", fetchMock);
    const w = mount(PhoneControl);
    (w.vm as unknown as { open: (d: DeviceRow) => void }).open(dev);
    await w.vm.$nextTick();
    await w.findAll("button").find((b) => b.text() === "Показать линии")!.trigger("click");
    await vi.waitFor(() => expect(w.text()).toContain("line1 idle"));
    const body = JSON.parse(fetchMock.mock.calls[0][1].body);
    expect(body).toEqual({ ids: [5], command: "status" });
    expect(w.findAll("button, input").filter((e) => !e.attributes("title"))).toHaveLength(0);
  });
});


it("провижен требует подтверждения возможной перезагрузки", async () => {
  const fetchMock = vi.fn().mockResolvedValue({ ok: true, status: 200, headers: new Headers({"content-type":"application/json"}), json: async () => ({results:[{device_id:5,mac:dev.mac,ok:true}]}), text: async () => "" });
  vi.stubGlobal("fetch", fetchMock);
  const confirm = vi.spyOn(window, "confirm").mockReturnValue(false);
  const w = mount(PhoneControl);
  (w.vm as unknown as {open:(d:DeviceRow)=>void}).open(dev);
  await w.vm.$nextTick();
  const button = w.findAll("button").find(b=>b.text()==="Обновить настройку")!;
  await button.trigger("click");
  expect(fetchMock).not.toHaveBeenCalled();
  expect(confirm).toHaveBeenCalledWith(expect.stringContaining("перезагружаются"));
  confirm.mockReturnValue(true);
  await button.trigger("click");
  await vi.waitFor(()=>expect(fetchMock).toHaveBeenCalled());
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ids:[5],command:"sync",confirm:true});
  confirm.mockRestore();
});
