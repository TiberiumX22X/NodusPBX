import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import CertsTab from "./views/CertsTab.vue";
import { session } from "./session";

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
});
