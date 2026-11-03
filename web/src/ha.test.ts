import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import HaSetup from "./components/HaSetup.vue";

const BASE = {
  helper: true, job: { state: "none", action: null, at: null, message: null }, configured: false,
  local: null, peer: null, conf: null, package_min_phrase: 8,
  interfaces: [{ name: "eth0", address: "10.0.0.1" }],
  suggest: { node_name: "pbx1", interface: "eth0", self_address: "10.0.0.1" },
};
const CONF = { node_name: "pbx1", self_address: "10.0.0.1", peer_address: "10.0.0.2", vip: "10.0.0.10", interface: "eth0", vip_prefix: 24 };

function mockApi(over: Record<string, unknown>) {
  const calls: string[] = [];
  vi.stubGlobal("confirm", () => true);
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    return new Response(JSON.stringify({ ...BASE, ...over }), { status: init?.method === "POST" ? 202 : 200 });
  }));
  return calls;
}
beforeEach(() => vi.useRealTimers());

describe("управление парой узлов", () => {
  it("без пары предлагает создать её или подключить узел как резервный", async () => {
    mockApi({});
    const w = mount(HaSetup);
    await flushPromises();
    expect(w.text()).toContain("создать пару");
    expect(w.text()).toContain("подключить как резервный");
    const join = w.findAll("button").find((b) => b.text() === "Подключить как резервный")!;
    expect(join.attributes("disabled")).toBeDefined(); // пока нет пакета и фразы
  });

  it("создание пары отправляет параметры", async () => {
    const calls = mockApi({});
    const w = mount(HaSetup);
    await flushPromises();
    await w.findAll("input").find((i) => i.attributes("title")?.includes("Свободный адрес"))!.setValue("10.0.0.10");
    await w.findAll("button").find((b) => b.text() === "Настроить пару")!.trigger("click");
    await flushPromises();
    expect(calls).toContain("POST /api/nodes/ha/create");
  });

  it("переключение доступно только главному при готовом резерве", async () => {
    mockApi({ configured: true, conf: CONF, local: "standby", peer: "primary" });
    let w = mount(HaSetup);
    await flushPromises();
    const sw = () => w.findAll("button").find((b) => b.text() === "Плановое переключение")!;
    expect(sw().attributes("disabled")).toBeDefined();
    mockApi({ configured: true, conf: CONF, local: "primary", peer: "standby" });
    w = mount(HaSetup);
    await flushPromises();
    expect(sw().attributes("disabled")).toBeUndefined();
  });

  it("показывает ход и итог операции с узлами", async () => {
    mockApi({ configured: true, conf: CONF, job: { state: "failed", action: "ha-rejoin", at: null, message: "нет связи" } });
    const w = mount(HaSetup);
    await flushPromises();
    expect(w.text()).toContain("Возврат узла в резерв: не удалось");
    expect(w.text()).toContain("нет связи");
  });
});

describe("предупреждение о службах главного узла", () => {
  it("показывает, какие службы не работают на главном узле", async () => {
    mockApi({ configured: true, conf: CONF, local: "primary", peer: "standby", services_down: ["asterisk", "nodus-agi"] });
    const w = mount(HaSetup);
    await flushPromises();
    expect(w.text()).toContain("не работают службы: asterisk, nodus-agi");
  });

  it("без неработающих служб предупреждения нет", async () => {
    mockApi({ configured: true, conf: CONF, local: "primary", peer: "standby", services_down: [] });
    const w = mount(HaSetup);
    await flushPromises();
    expect(w.text()).not.toContain("не работают службы");
  });

  it("кнопка «Вернуть соседа в резерв» только у главного при остановленном соседе", async () => {
    mockApi({ configured: true, conf: CONF, local: "primary", peer: "down" });
    let w = mount(HaSetup);
    await flushPromises();
    const btn = () => w.findAll("button").find((b) => b.text() === "Вернуть соседа в резерв");
    expect(btn()).toBeTruthy();
    expect(btn()!.attributes("title")).toBeTruthy();
    mockApi({ configured: true, conf: CONF, local: "primary", peer: "standby" });
    w = mount(HaSetup);
    await flushPromises();
    expect(btn()).toBeUndefined();
  });
});

describe("предупреждения на странице пары", () => {
  it("«Включить общий адрес» при остановленных службах спрашивает про них", async () => {
    mockApi({ configured: true, conf: CONF, local: "primary", peer: "standby", services_down: ["asterisk"] });
    const ask = vi.spyOn(window, "confirm").mockReturnValue(false);
    const w = mount(HaSetup);
    await flushPromises();
    await w.findAll("button").find((b) => b.text() === "Включить общий адрес")!.trigger("click");
    expect(ask).toHaveBeenCalledWith(expect.stringContaining("Не работают службы: asterisk"));
    ask.mockRestore();
  });

  it("показывает предупреждение об адресе SIP", async () => {
    mockApi({ configured: true, conf: CONF, local: "primary", peer: "standby", sip_bind_warning: "Адрес SIP на станции сейчас 10.0.0.1" });
    const w = mount(HaSetup);
    await flushPromises();
    expect(w.text()).toContain("Адрес SIP на станции сейчас 10.0.0.1");
  });
});
