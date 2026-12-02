import { flushPromises, mount } from "@vue/test-utils";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import LoginView from "./views/LoginView.vue";
import { session } from "./session";

beforeEach(() => { session.status = "anon"; });
afterEach(() => vi.restoreAllMocks());

async function open() {
  const w = mount(LoginView, { global: { stubs: { AuthCard: { template: "<div><slot /></div>" } } } });
  await w.get("button[type=button]").trigger("click");
  return w;
}

describe("восстановление пароля", () => {
  it("показывает получение кода и позволяет отменить без запроса", async () => {
    const fetch = vi.fn(); vi.stubGlobal("fetch", fetch);
    const w = await open();
    expect(w.text()).toContain("Восстановление пароля");
    expect(w.text()).toContain("15 минут");
    await w.get("button[type=button]").trigger("click");
    expect(w.text()).toContain("Забыли пароль?");
    expect(fetch).not.toHaveBeenCalled(); w.unmount();
  });
  it("не отправляет разные пароли и после восстановления возвращает ко входу", async () => {
    const fetch = vi.fn(async (_url: string, _init?: RequestInit) => new Response('{"status":"ok"}'));
    vi.stubGlobal("fetch", fetch);
    const w = await open();
    await w.get("input[autocomplete=username]").setValue("petrov");
    await w.get("input[autocomplete=off]").setValue("one-use-code");
    const passwords = w.findAll("input[autocomplete=new-password]");
    await passwords[0]!.setValue("Fresh-Password-929");
    await passwords[1]!.setValue("different");
    await w.get("form").trigger("submit");
    expect(w.text()).toContain("Пароли не совпадают"); expect(fetch).not.toHaveBeenCalled();
    await passwords[1]!.setValue("Fresh-Password-929");
    await w.get("form").trigger("submit"); await flushPromises();
    expect(fetch.mock.calls[0]![0]).toBe("/api/auth/recover-password");
    expect(w.get('[role="status"]').text()).toContain("Второй фактор сохранён");
    expect((w.get("input[autocomplete=current-password]").element as HTMLInputElement).value).toBe("");
    expect(session.status).toBe("anon"); w.unmount();
  });
  it("показывает ошибку просроченного кода без автоматического входа", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response('{"detail":"Неверный или недействительный код восстановления"}', { status: 400 })));
    const w = await open();
    await w.get("input[autocomplete=username]").setValue("petrov");
    await w.get("input[autocomplete=off]").setValue("expired");
    for (const p of w.findAll("input[autocomplete=new-password]")) await p.setValue("Fresh-Password-929");
    await w.get("form").trigger("submit"); await flushPromises();
    expect(w.get('[role="alert"]').text()).toContain("недействительный код"); w.unmount();
  });
});
