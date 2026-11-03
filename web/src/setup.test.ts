import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App.vue";
import { session } from "./session";

type Reply = { status: number; body: unknown };

function mockFetch(routes: Record<string, Reply[] | Reply>) {
  const calls: { key: string; body?: string; token?: string }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    const h = init?.headers as Record<string, string> | undefined;
    calls.push({ key, body: init?.body as string | undefined, token: h?.["X-Setup-Token"] });
    const r = routes[key];
    const reply = Array.isArray(r) ? r.shift()! : r;
    if (!reply) return new Response(JSON.stringify({ detail: "нет маршрута " + key }), { status: 500 });
    if (reply.status === 204) return new Response(null, { status: 204 });
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  }));
  return calls;
}

const STATE = {
  detect: {
    hostname: "pbx", interfaces: [{ name: "eth0", address: "10.0.0.5", network: "10.0.0.0/24" }],
    timezone: "Asia/Yekaterinburg", timezones: ["Asia/Yekaterinburg"],
    disk: { free_gb: 50, total_gb: 100 }, asterisk: null, https: false,
  },
  values: {
    "station.name": "NodusPBX", "station.timezone": "UTC", "network.sip_bind": "0.0.0.0",
    "network.local_nets": [], "network.wan_address": "", "sip.udp_port": 5060, "sip.tcp_port": 0,
    "sip.tls_port": 5061, "network.rtp_start": 10000, "network.rtp_end": 20000,
    "calls.max_concurrent": 100, "recordings.dir": "/var/spool/nodus/recordings",
    "recordings.retention_days": 365, "auth.password_min_length": 12, "antifraud.mode": "observe",
  },
  ranges: [],
};

beforeEach(() => {
  session.status = "loading";
  session.permissions = [];
});

describe("мастер первоначальной настройки", () => {
  it("на свежей станции вместо входа просит ключ установки", async () => {
    mockFetch({
      "GET /api/auth/me": { status: 401, body: { detail: "Нужен вход" } },
      "GET /api/setup/status": { status: 200, body: { open: true } },
    });
    const w = mount(App);
    await flushPromises();
    expect(w.text()).toContain("Первоначальная настройка");
    expect(w.text()).not.toContain("Вход в систему");
  });

  it("если станция настроена, показывает обычный вход", async () => {
    mockFetch({
      "GET /api/auth/me": { status: 401, body: { detail: "Нужен вход" } },
      "GET /api/setup/status": { status: 200, body: { open: false } },
    });
    const w = mount(App);
    await flushPromises();
    expect(w.text()).toContain("Вход в систему");
  });

  it("неверный код не открывает шаги, верный — подставляет найденные значения", async () => {
    const calls = mockFetch({
      "GET /api/auth/me": { status: 401, body: { detail: "Нужен вход" } },
      "GET /api/setup/status": { status: 200, body: { open: true } },
      "POST /api/setup/check": [
        { status: 401, body: { detail: "Неверный ключ установки" } },
        { status: 204, body: null },
      ],
      "GET /api/setup/state": { status: 200, body: STATE },
    });
    const w = mount(App);
    await flushPromises();
    await w.find("input").setValue("AAAA-BBBB-CCCC-DDDD");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(w.text()).toContain("Неверный ключ установки");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(w.text()).toContain("Название станции");
    expect(calls.at(-1)!.token).toBe("AAAA-BBBB-CCCC-DDDD");
  });
});
