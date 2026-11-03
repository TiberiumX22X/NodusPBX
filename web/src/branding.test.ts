import { mount, flushPromises } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import Brand from "./components/Brand.vue";
import BrandingPanel from "./components/BrandingPanel.vue";
import { applyBrand, brand, DEFAULT_NAME, loadBrand, logoUrl } from "./branding";

function reply(body: unknown) {
  return { ok: true, status: 200, headers: new Headers({ "content-type": "application/json" }), json: async () => body, text: async () => "" };
}

describe("branding", () => {
  beforeEach(() => {
    brand.name = DEFAULT_NAME;
    brand.hasLogo = false;
    brand.version = "";
    document.head.innerHTML = '<link rel="icon" type="image/svg+xml" href="/favicon.svg">';
    document.title = "";
  });

  it("берёт название и логотип с сервера, ставит заголовок и значок вкладки", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reply({ name: "АТС Салаватстекло", has_logo: true, version: "abc123" })));
    await loadBrand();
    expect(document.title).toBe("АТС Салаватстекло");
    const icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]')!;
    expect(icon.getAttribute("href")).toBe("/api/branding/logo?v=abc123");
    expect(icon.getAttribute("type")).toBeNull();
    expect(logoUrl()).toContain("abc123");
  });

  it("без логотипа остаётся встроенный значок, без связи — прежние значения", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
    await loadBrand();
    expect(document.title).toBe(DEFAULT_NAME);
    expect(document.querySelector('link[rel="icon"]')!.getAttribute("href")).toBe("/favicon.svg");
  });

  it("шапка показывает логотип и своё название", () => {
    brand.name = "Мой офис";
    brand.hasLogo = true;
    brand.version = "v1";
    const w = mount(Brand, { props: { size: 28 } });
    expect(w.find("img").attributes("src")).toBe("/api/branding/logo?v=v1");
    expect(w.text()).toBe("Мой офис");
    brand.name = DEFAULT_NAME;
    brand.hasLogo = false;
    const w2 = mount(Brand);
    expect(w2.find("img").exists()).toBe(false);
    expect(w2.find("svg").exists()).toBe(true);
    expect(w2.text()).toBe("NodusPBX");
  });
});

describe("BrandingPanel", () => {
  it("не отправляет файл больше 512 КБ и у элементов есть подсказки", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const w = mount(BrandingPanel);
    for (const el of w.findAll("input, button")) expect(el.attributes("title")).toBeTruthy();
    const input = w.find('input[type="file"]');
    const big = new File([new Uint8Array(600 * 1024)], "big.png", { type: "image/png" });
    Object.defineProperty(input.element, "files", { value: [big], configurable: true });
    await input.trigger("change");
    await flushPromises();
    expect(w.text()).toContain("Файл больше 512 КБ");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("загружает файл и обновляет оформление", async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string) =>
      url === "/api/branding" ? reply({ name: "NodusPBX", has_logo: true, version: "zzz" }) : reply({ has_logo: true }));
    vi.stubGlobal("fetch", fetchMock);
    const w = mount(BrandingPanel);
    const input = w.find('input[type="file"]');
    const ok = new File([new Uint8Array(1000)], "logo.png", { type: "image/png" });
    Object.defineProperty(input.element, "files", { value: [ok], configurable: true });
    await input.trigger("change");
    await flushPromises();
    expect(fetchMock.mock.calls[0][0]).toBe("/api/branding/logo");
    expect(fetchMock.mock.calls[0][1].method).toBe("PUT");
    expect(w.text()).toContain("Логотип загружен");
    expect(brand.version).toBe("zzz");
    applyBrand();
  });
});
