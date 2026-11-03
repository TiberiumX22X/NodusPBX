import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App.vue";
import { session } from "./session";

type Reply = { status: number; body: unknown };

function mockFetch(routes: Record<string, Reply[] | Reply>) {
  const calls: { method: string; url: string; body?: string }[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${url}`;
    calls.push({ method: init?.method ?? "GET", url, body: init?.body as string | undefined });
    const r = routes[key];
    const reply = Array.isArray(r) ? r.shift()! : r;
    if (!reply) return new Response(JSON.stringify({ detail: "нет маршрута " + key }), { status: 500 });
    return new Response(JSON.stringify(reply.body), { status: reply.status });
  }));
  return calls;
}

beforeEach(() => {
  session.status = "loading";
  session.passwordChangeRequired = false;
  session.permissions = [];
});

describe("вход", () => {
  it("без сессии показывает форму входа", async () => {
    mockFetch({ "GET /api/auth/me": { status: 401, body: { detail: "Нужен вход" } } });
    const w = mount(App);
    await flushPromises();
    expect(w.text()).toContain("Вход в систему");
  });

  it("неверный пароль показывает одно общее сообщение", async () => {
    mockFetch({
      "GET /api/auth/me": { status: 401, body: { detail: "Нужен вход" } },
      "POST /api/auth/login": { status: 401, body: { detail: "Неверный логин или пароль" } },
    });
    const w = mount(App);
    await flushPromises();
    await w.find("input[autocomplete=username]").setValue("petrov");
    await w.find("input[type=password]").setValue("wrong");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(w.find("[role=alert]").text()).toBe("Неверный логин или пароль");
  });

  it("после пароля у администратора просит код, затем пускает", async () => {
    const calls = mockFetch({
      "GET /api/auth/me": [
        { status: 401, body: { detail: "Нужен вход" } },
        { status: 200, body: { status: "mfa_required" } },
        { status: 200, body: { status: "ok", password_change_required: false,
          user: { id: 1, login: "admin", full_name: null, role: "administrator" },
          permissions: [], timezone: "UTC" } },
      ],
      "POST /api/auth/login": { status: 200, body: { status: "mfa_required" } },
      "POST /api/auth/totp/verify": { status: 200, body: { status: "ok" } },
    });
    const w = mount(App);
    await flushPromises();
    await w.find("input[autocomplete=username]").setValue("admin");
    await w.find("input[type=password]").setValue("secret");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(w.text()).toContain("Двухфакторный вход");
    const code = w.find("input[inputmode=numeric]");
    await code.setValue("12ab3456");
    expect((code.element as HTMLInputElement).value).toBe("123456");
    await w.find("form").trigger("submit");
    await flushPromises();
    expect(calls.some((c) => c.url === "/api/auth/totp/verify" && c.body === '{"code":"123456"}')).toBe(true);
    expect(w.text()).toContain("Администратор");
  });

  it("если нужна смена пароля, показывает только её", async () => {
    mockFetch({
      "GET /api/auth/me": { status: 200, body: { status: "ok", password_change_required: true,
        user: { id: 2, login: "petrov", full_name: null, role: "operator" },
        permissions: [], timezone: "UTC" } },
    });
    const w = mount(App);
    await flushPromises();
    expect(w.text()).toContain("Смените пароль");
  });
});
