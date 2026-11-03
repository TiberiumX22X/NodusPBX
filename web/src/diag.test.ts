import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ServicesTab from "./views/ServicesTab.vue";
import AsteriskTab from "./views/AsteriskTab.vue";
import { session } from "./session";

const SVC = {
  services: [
    { id: "nodus", title: "Портал и API", work: true, available: true, active: "active", sub: "running", since: "x", restarts: 1 },
    { id: "keepalived", title: "keepalived", work: false, available: false, state: "нет такой службы" },
  ],
  helper: true, job: { state: "none", action: null, at: null, message: null }, ha_role: null,
};

function mockApi(svc: unknown = SVC) {
  const calls: string[] = [];
  vi.stubGlobal("confirm", () => true);
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    let body: unknown = {};
    if (url === "/api/maintenance/services") body = svc;
    else if (url === "/api/maintenance/asterisk/versions")
      body = { running: "22.5.2", switch: { state: "none" }, wait: null, calls: 0, phones: 0, phones_before: null, installed: [], helper: true, log: "", known: [], blocked: [], job: { state: "none", percent: null, stage: null, version: null } };
    else if (url === "/api/maintenance/cores")
      body = { enabled: false, gdb: false, keep: 5, items: [], helper: true, job: { state: "none", action: null, at: null, message: null } };
    else if (url === "/api/maintenance/asterisk/queries")
      body = [{ id: "version", title: "Версия", needs_arg: false, arg_hint: "" }, { id: "endpoint", title: "Один абонент", needs_arg: true, arg_hint: "Номер" }];
    else if (url === "/api/maintenance/asterisk/query") body = { command: "core show version", output: "Asterisk 22", truncated: false };
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  return calls;
}
beforeEach(() => { session.permissions = ["nodes.manage"]; });

describe("службы", () => {
  it("показывает состояние и перезапускает", async () => {
    const calls = mockApi();
    const w = mount(ServicesTab);
    await flushPromises();
    expect(w.text()).toContain("работает (running)");
    expect(w.text()).toContain("нет такой службы");
    const btns = w.findAll("button").filter((b) => b.text() === "Перезапустить");
    expect(btns[1].attributes("disabled")).toBeDefined(); // недоступная служба
    await btns[0].trigger("click");
    await flushPromises();
    expect(calls).toContain("POST /api/maintenance/services/nodus/restart");
  });

  it("на резервном узле рабочие службы не перезапускаются", async () => {
    mockApi({ ...SVC, ha_role: "standby" });
    const w = mount(ServicesTab);
    await flushPromises();
    expect(w.text()).toContain("резервный узел");
    expect(w.findAll("button").filter((b) => b.text() === "Перезапустить")[0].attributes("disabled")).toBeDefined();
  });
});

describe("запросы Asterisk", () => {
  it("выполняет выбранный запрос и показывает вывод", async () => {
    const calls = mockApi();
    const w = mount(AsteriskTab);
    await flushPromises();
    await w.findAll("button").find((b) => b.text() === "Показать")!.trigger("click");
    await flushPromises();
    expect(calls).toContain("POST /api/maintenance/asterisk/query");
    expect(w.text()).toContain("Asterisk 22");
  });
});
