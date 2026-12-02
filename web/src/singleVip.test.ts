import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import SingleVip from "./components/SingleVip.vue";

const config = { interface: "eth0", address: "10.1.1.50", prefix: 24 };
const props = { interfaces: [{ name: "eth0", addresses: [{ address: "10.1.1.10", prefix: 24 }] }], ha: false, disabled: false, sipBind: "0.0.0.0" };
let calls: { url: string; body: unknown }[];
beforeEach(() => {
  calls = [];
  vi.stubGlobal("confirm", () => true);
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, body: JSON.parse(String(init?.body)) });
    return new Response("{}", { status: 202 });
  }));
});
describe("SingleVip", () => {
  it("prepares settings without activating the address", async () => {
    const w = mount(SingleVip, { props });
    await w.find('input[inputmode="decimal"]').setValue(config.address);
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(calls).toEqual([{ url: "/api/os/vip", body: config }]);
    expect(w.emitted("refresh")).toHaveLength(1);
    w.unmount();
  });
  it("requires saved settings and user confirmation for activation", async () => {
    const w = mount(SingleVip, { props: { ...props, state: { draft: config } } });
    vi.stubGlobal("confirm", () => false);
    await w.find("button.primary").trigger("click");
    expect(calls).toHaveLength(0);
    vi.stubGlobal("confirm", () => true);
    await w.find("button.primary").trigger("click");
    await flushPromises();
    expect(calls).toEqual([{ url: "/api/os/vip/activate", body: { confirm: true } }]);
    w.unmount();
  });
  it("keeps edits across status polls and prevents activation of unsaved values", async () => {
    const w = mount(SingleVip, { props: { ...props, state: { draft: config } } });
    await w.find('input[inputmode="decimal"]').setValue("10.1.1.60");
    await w.setProps({ state: { draft: { ...config } } });
    expect((w.find('input[inputmode="decimal"]').element as HTMLInputElement).value).toBe("10.1.1.60");
    expect(w.find("button.primary").attributes("disabled")).toBeDefined();
    w.unmount();
  });
  it("shows countdown and lets the operator confirm or revert", async () => {
    const w = mount(SingleVip, { props: { ...props, state: { draft: config, active: config, change: { state: "pending", seconds_left: 70 } } } });
    expect(w.text()).toContain("70 с");
    expect(w.text()).toContain("сейчас отсутствует");
    await w.find("button.primary").trigger("click");
    await flushPromises();
    expect(calls[0].url).toBe("/api/os/vip/confirm");
    const revert = w.findAll("button").find(b => b.text() === "Отменить изменение")!;
    await revert.trigger("click");
    await flushPromises();
    expect(calls[1].url).toBe("/api/os/vip/revert");
    w.unmount();
  });
  it("blocks standalone controls in HA and warns about a concrete SIP bind", () => {
    const w = mount(SingleVip, { props: { ...props, ha: true, sipBind: "10.1.1.10", state: { draft: config } } });
    expect(w.text()).toContain("SIP сейчас слушает");
    expect(w.findAll("button").every(b => b.attributes("disabled") !== undefined)).toBe(true);
    w.unmount();
  });
});
