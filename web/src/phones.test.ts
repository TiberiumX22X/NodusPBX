import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import PhonesView from "./views/PhonesView.vue";

describe("PhonesView", () => {
  it("одна страница с вкладками: устройства, модели, прошивки", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("[]", { status: 200 })));
    const w = mount(PhonesView, { props: { tab: "models" } });
    await flushPromises();
    expect(w.find("h1").text()).toBe("Автонастройка телефонов");
    const tabs = w.findAll("nav a");
    expect(tabs.map((t) => t.text())).toEqual(["Устройства", "Профили аппаратов", "Клавиши", "Модели и шаблоны", "Прошивки"]);
    expect(tabs.map((t) => t.attributes("href"))).toEqual(["#/devices", "#/phoneprofiles", "#/keytemplates", "#/models", "#/firmware"]);
    expect(tabs[3].attributes("aria-current")).toBe("page");
    expect(tabs[0].attributes("aria-current")).toBeUndefined();
    expect(w.text()).toContain("Моделей нет");
  });
});
