import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import NumberplanTab from "./views/NumberplanTab.vue";
import { session } from "./session";

const RULES = [
  { code: "bad_number", title: "Несуществующий номер", enabled: true, window_seconds: null, threshold: null, params: { foreign_policy: "pass" } },
  { code: "wave", title: "Волна", enabled: true, window_seconds: 600, threshold: 15, params: { min_callees: 10, reject: false } },
];
function mockApi() {
  const calls: { m: string; u: string; b?: unknown }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const raw = init?.body;
    calls.push({ m: init?.method ?? "GET", u: url, b: typeof raw === "string" ? JSON.parse(raw) : raw });
    let body: unknown = {};
    if (url === "/api/antifraud/numberplan") body = { builtin_codes: 150, loaded: false, codes: 0, ranges: 0, loaded_at: null };
    else if (url === "/api/antifraud/rules") body = RULES;
    else if (url.startsWith("/api/antifraud/numberplan/check"))
      body = { e164: "+71902491488", kind: "bad", valid: false, reason: "в России нет номеров на «1»", country: "RU" };
    else if (url.startsWith("/api/antifraud/cdr-review"))
      body = { total: 3, skipped: 0, counts: { "мошенник вероятно": 1 }, bad_numbers: 1, waves: 0, top_callers: [],
        rows: [{ time: "2026-09-30 10:00:00", caller: "1902491488", callee: "7179", name: "", answered: false, talk: "", record: "", flags: ["несуществующий номер"], verdict: "мошенник вероятно", reason: "" }] };
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  return calls;
}
beforeEach(() => { session.permissions = ["antifraud.view", "antifraud.manage"]; });

describe("NumberplanTab", () => {
  it("saves rule settings", async () => {
    const calls = mockApi();
    const w = mount(NumberplanTab);
    await flushPromises();
    await w.find("select").setValue("signal");
    await w.findAll("button").find((b) => b.text() === "Сохранить")!.trigger("click");
    await flushPromises();
    const put = calls.find((c) => c.m === "PUT" && c.u.endsWith("/bad_number"));
    expect(put?.b).toMatchObject({ enabled: true, params: { foreign_policy: "signal" } });
  });
  it("checks a number", async () => {
    mockApi();
    const w = mount(NumberplanTab);
    await flushPromises();
    await w.find('input[aria-label="Номер для проверки"]').setValue("1902491488");
    await w.findAll("form")[0].trigger("submit");
    await flushPromises();
    expect(w.text()).toContain("несуществующий");
  });
  it("asks for a file before reviewing the journal", async () => {
    const calls = mockApi();
    const w = mount(NumberplanTab);
    await flushPromises();
    await w.findAll("button").find((b) => b.text() === "Разобрать")!.trigger("click");
    await flushPromises();
    expect(w.text()).toContain("Выберите файл журнала звонков");
    expect(calls.some((c) => c.u.startsWith("/api/antifraud/cdr-review"))).toBe(false);
  });
  it("hides management controls without the permission", async () => {
    session.permissions = ["antifraud.view"];
    mockApi();
    const w = mount(NumberplanTab);
    await flushPromises();
    expect(w.text()).not.toContain("Загрузить");
    expect(w.findAll("button").some((b) => b.text() === "Сохранить")).toBe(false);
  });
});
