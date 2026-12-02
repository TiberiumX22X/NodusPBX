import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import CertsTab from "./views/CertsTab.vue";
import { session } from "./session";
import { portalNavigation, portalUrl } from "./portalNavigation";

const BASE = {
  has_cert: false, subject: null, issuer: null, sans: [], not_after: null, days_left: null, fingerprint: null,
  source: null, https_enabled: false, pending_csr: false, self_signed: false, expired: false, helper: true,
  job: { state: "none", action: null, at: null, message: null },
  suggest: { cn: "pbx", sans: ["10.0.0.1"] }, cookie_secure: false,
};
const CERT = {
  has_cert: true, subject: "CN=pbx", issuer: "CN=pbx", sans: ["pbx", "10.0.0.1"], not_after: "2027-01-01T00:00:00Z",
  days_left: 90, fingerprint: "AA:BB", source: "selfsigned", self_signed: true,
};

function mockApi(over: Record<string, unknown>) {
  const calls: string[] = [];
  vi.stubGlobal("confirm", () => true);
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    return new Response(JSON.stringify({ ...BASE, ...over }), { status: 200 });
  }));
  return calls;
}
beforeEach(() => { session.permissions = ["nodes.manage"]; });
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

describe("вкладка «Сертификаты»", () => {
  it("без сертификата предлагает создать, включить HTTPS нельзя", async () => {
    mockApi({});
    const w = mount(CertsTab);
    await flushPromises();
    expect(w.text()).toContain("Сертификата пока нет");
    expect(w.text()).not.toContain("Включить HTTPS");
    expect((w.find("input[title^='Имя, по которому']").element as HTMLInputElement).value).toBe("pbx");
  });

  it("с сертификатом показывает срок и включает HTTPS", async () => {
    const calls = mockApi(CERT);
    const w = mount(CertsTab);
    await flushPromises();
    expect(w.text()).toContain("осталось 90 дн.");
    expect(w.text()).toContain("самоподписанный");
    await w.findAll("button").find((b) => b.text() === "Включить HTTPS")!.trigger("click");
    await flushPromises();
    expect(calls).toContain("POST /api/tls/enable");
    w.unmount();
  });

  it("при включённом HTTPS предлагает cookie только по HTTPS и выключение", async () => {
    mockApi({ ...CERT, https_enabled: true, cookie_secure: false });
    const w = mount(CertsTab);
    await flushPromises();
    const names = w.findAll("button").map((b) => b.text());
    expect(names).toContain("Cookie только по HTTPS");
    expect(names).toContain("Выключить HTTPS");
    expect(names).not.toContain("Удалить сертификат");
  });

  it("показывает ошибку неудачного включения", async () => {
    mockApi({ ...CERT, job: { state: "failed", action: "tls-apply", at: null, message: "портал не ответил" } });
    const w = mount(CertsTab);
    await flushPromises();
    expect(w.text()).toContain("портал не ответил");
  });

  it.each([true, false])("меняет протокол, сохраняя путь, порт и вкладку (%s)", (enable) => {
    expect(portalUrl(enable, "http://192.168.2.150:8000/?view=1#/certs"))
      .toBe(`${enable ? "https" : "http"}://192.168.2.150:8000/?view=1#/certs`);
  });

  it("использует отдельный порт портала при переходе", () => {
    expect(portalUrl(true, "http://192.168.2.150:8000/?view=1#/certs", 8443))
      .toBe("https://192.168.2.150:8443/?view=1#/certs");
  });

  it.each([true, false])("после разрыва соединения переходит на нужный протокол (%s)", async (enable) => {
    vi.useFakeTimers();
    let submitted = false, readsAfterPost = 0;
    const open = vi.spyOn(portalNavigation, "open").mockImplementation(() => {});
    vi.stubGlobal("confirm", () => true);
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "POST") { submitted = true; return new Response("{}", { status: 202 }); }
      if (submitted && readsAfterPost++ > 0) throw new TypeError("Failed to fetch");
      // The helper has not yet picked up the request: the first GET is stale.
      return new Response(JSON.stringify({ ...BASE, ...CERT, https_enabled: !enable }), { status: 200 });
    }));
    const w = mount(CertsTab);
    await flushPromises();
    const button = enable ? "Включить HTTPS" : "Выключить HTTPS";
    await w.findAll("button").find(b => b.text() === button)!.trigger("click");
    await flushPromises();
    expect(w.get('a[title="Открыть портал по новому протоколу вручную"]').attributes("href"))
      .toBe(portalUrl(enable));
    await vi.advanceTimersByTimeAsync(10000);
    expect(open).toHaveBeenCalledExactlyOnceWith(portalUrl(enable));
    w.unmount();
  });

  it("при откате HTTPS прекращает переход и показывает причину", async () => {
    vi.useFakeTimers();
    let submitted = false;
    const open = vi.spyOn(portalNavigation, "open").mockImplementation(() => {});
    vi.stubGlobal("confirm", () => true);
    vi.stubGlobal("fetch", vi.fn(async (_url: string, init?: RequestInit) => {
      if (init?.method === "POST") { submitted = true; return new Response("{}", { status: 202 }); }
      return new Response(JSON.stringify({ ...BASE, ...CERT, ...(submitted ? {
        job: { state: "failed", action: "tls-apply", at: "new-job", message: "Прежнее состояние возвращено" },
      } : {}) }), { status: 200 });
    }));
    const w = mount(CertsTab);
    await flushPromises();
    await w.findAll("button").find(b => b.text() === "Включить HTTPS")!.trigger("click");
    await flushPromises();
    await vi.advanceTimersByTimeAsync(15000);
    expect(open).not.toHaveBeenCalled();
    expect(w.text()).toContain("Прежнее состояние возвращено");
    w.unmount();
  });

  it("после ухода со страницы отменяет отложенный переход", async () => {
    vi.useFakeTimers();
    mockApi(CERT);
    const open = vi.spyOn(portalNavigation, "open").mockImplementation(() => {});
    const w = mount(CertsTab);
    await flushPromises();
    await w.findAll("button").find(b => b.text() === "Включить HTTPS")!.trigger("click");
    await flushPromises();
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    await vi.advanceTimersByTimeAsync(3000);
    w.unmount();
    await vi.advanceTimersByTimeAsync(15000);
    expect(open).not.toHaveBeenCalled();
  });
});
