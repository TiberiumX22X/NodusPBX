import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import OsTab from "./views/OsTab.vue";
import NetChangeBar from "./components/NetChangeBar.vue";
import { session } from "./session";

const DATA = {
  hostname: "pbx1", interfaces: [{ name: "eth0", state: "UP", addresses: [{ address: "10.1.1.10", prefix: 24 }] }],
  gateway: { address: "10.1.1.1" }, dns: ["10.1.1.2"], time: { timezone: "Asia/Yekaterinburg", synchronized: true },
  ntp_servers: [], change: null, helper: true, job: { state: "none", action: null, at: null, message: null },
  ha: false, rollback_seconds: 120, sip_bind: "10.1.1.10",
};
function mockApi(data: unknown = DATA, change: unknown = { change: null, job: DATA.job }) {
  const calls: { m: string; u: string; b?: unknown }[] = [];
  vi.stubGlobal("confirm", () => true);
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ m: init?.method ?? "GET", u: url, b: init?.body ? JSON.parse(String(init.body)) : undefined });
    const body = url === "/api/os" ? data : url === "/api/os/change" ? change : {};
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  return calls;
}
beforeEach(() => { session.permissions = ["nodes.manage"]; });

describe("OsTab", () => {
  it("fills the form from the current state and sends the new network", async () => {
    const calls = mockApi();
    const w = mount(OsTab);
    await flushPromises();
    const inputs = w.findAll("input");
    expect((inputs[0].element as HTMLInputElement).value).toBe("10.1.1.10");
    await inputs[0].setValue("10.1.1.20");
    await w.findAll("form")[0].trigger("submit");
    await flushPromises();
    const post = calls.find((c) => c.m === "POST" && c.u === "/api/os/network");
    expect(post?.b).toMatchObject({ interface: "eth0", address: "10.1.1.20", prefix: 24, gateway: "10.1.1.1", dns: ["10.1.1.2"], confirm: true });
  });
  it("disables the network form in an HA pair", async () => {
    mockApi({ ...DATA, ha: true });
    const w = mount(OsTab);
    await flushPromises();
    expect(w.text()).toContain("работает в паре");
    expect(w.findAll("form")[0].find("button").attributes("disabled")).toBeDefined();
  });
  it("does not send anything when the user declines", async () => {
    const calls = mockApi();
    vi.stubGlobal("confirm", () => false);
    const w = mount(OsTab);
    await flushPromises();
    await w.findAll("form")[0].trigger("submit");
    expect(calls.some((c) => c.m === "POST")).toBe(false);
  });
  it("sends the system settings as lists", async () => {
    const calls = mockApi();
    const w = mount(OsTab);
    await flushPromises();
    const f = w.findAll("form")[1].findAll("input");
    await f[1].setValue("ntp1.example.ru, ntp2.example.ru");
    await w.findAll("form")[1].find("select").setValue("Europe/Moscow");
    await w.findAll("form")[1].trigger("submit");
    await flushPromises();
    const post = calls.find((c) => c.u === "/api/os/system");
    expect(post?.b).toMatchObject({ hostname: "pbx1", timezone: "Europe/Moscow", ntp_servers: ["ntp1.example.ru", "ntp2.example.ru"] });
  });
});

describe("NetChangeBar", () => {
  it("is hidden without a pending change", async () => {
    mockApi();
    const w = mount(NetChangeBar);
    await flushPromises();
    expect(w.find("section").exists()).toBe(false);
  });
  it("shows countdown and confirms", async () => {
    const calls = mockApi(DATA, { change: { state: "pending", seconds_left: 90, new: { address: "10.1.1.20", prefix: 24, gateway: "10.1.1.1" } }, job: DATA.job });
    const w = mount(NetChangeBar);
    await flushPromises();
    expect(w.text()).toContain("10.1.1.20");
    expect(w.text()).toContain("90 с");
    await w.find("button.primary").trigger("click");
    await flushPromises();
    expect(calls.some((c) => c.m === "POST" && c.u === "/api/os/confirm")).toBe(true);
    w.unmount();
  });
});
