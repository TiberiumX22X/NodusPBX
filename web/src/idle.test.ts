import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, describe, expect, it, vi } from "vitest";
import IdleLogout from "./components/IdleLogout.vue";
import EnrollView from "./views/EnrollView.vue";
import { session } from "./session";

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("автовыход", () => {
  it("предупреждает за минуту и завершает сеанс при бездействии", async () => {
    vi.useFakeTimers();
    const calls: string[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
      calls.push(`${init?.method ?? "GET"} ${url}`);
      return new Response("{}", { status: 200 });
    }));
    session.status = "ok";
    session.idleMinutes = 2;
    const w = mount(IdleLogout);
    vi.advanceTimersByTime(30_000);
    await flushPromises();
    expect(w.text()).not.toContain("Сеанс завершится");
    vi.advanceTimersByTime(40_000); // осталось меньше минуты
    await flushPromises();
    expect(w.text()).toContain("Сеанс завершится");
    vi.advanceTimersByTime(60_000);
    await flushPromises();
    expect(calls).toContain("POST /api/auth/logout");
    expect(session.status).toBe("anon");
  });

  it("действие пользователя откладывает выход, 0 — выключено", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 200 })));
    session.status = "ok";
    session.idleMinutes = 0;
    mount(IdleLogout);
    vi.advanceTimersByTime(3_600_000);
    await flushPromises();
    expect(session.status).toBe("ok");
  });
});

describe("второй фактор", () => {
  it("кнопка «Пропустить» показывается, только если станция разрешает", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ secret: "ABC", uri: "otpauth://totp/x?secret=ABC" }), { status: 200 })));
    session.canSkip = false;
    let w = mount(EnrollView);
    await flushPromises();
    expect(w.text()).not.toContain("Пропустить");
    session.canSkip = true;
    w = mount(EnrollView);
    await flushPromises();
    expect(w.text()).toContain("Пропустить");
  });
});
