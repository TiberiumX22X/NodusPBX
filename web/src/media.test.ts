import { flushPromises, mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import MediaTab from "./views/MediaTab.vue";

function mockApi(sounds: unknown[]) {
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    let body: unknown = {};
    if (url === "/api/sounds") body = sounds;
    else if (url === "/api/moh") body = { sound_ids: [] };
    else if (url === "/api/system-messages") body = { invalid_number: 0, busy: 0, error: 0 };
    if (url === "/api/sound-pack/sounds") body = { installed: false, names: [], suggest: {}, chosen: {} };
    if (url === "/api/extensions") body = [];
    return new Response(JSON.stringify(body), { status: 200 });
  }));
}

describe("MediaTab", () => {
  it("без своих файлов объясняет причину и ведёт на вкладку «Файлы»", async () => {
    mockApi([]);
    const w = mount(MediaTab);
    await flushPromises();
    expect(w.text()).toContain("Своих файлов пока нет");
    expect(w.text()).toContain("Нет файлов: загрузите на вкладке «Файлы»");
    expect(w.findAll("select")[0].attributes("disabled")).toBeDefined();
    await w.findAll("button").find((b) => b.text() === "Загрузить файл")!.trigger("click");
    expect(w.emitted("goto")?.[0]).toEqual(["files"]);
  });
  it("звуки языкового пакета выбираются и подставляются по смыслу", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: string) => {
      let body: unknown = {};
      if (url === "/api/sounds") body = [];
      else if (url === "/api/moh") body = { sound_ids: [] };
      else if (url === "/api/system-messages") body = { invalid_number: 0, busy: 0, error: 0 };
      else if (url === "/api/sound-pack/sounds") body = { installed: true, names: ["pbx-invalid", "pbx-busy", "pls-wait-connect-call"], wav_names: ["pls-wait-connect-call"], suggest_moh: ["pls-wait-connect-call"], suggest: { invalid_number: "pbx-invalid", busy: "pbx-busy", error: "" }, chosen: { invalid_number: "", busy: "", error: "" } };
      else if (url === "/api/extensions") body = [{ id: 1, number: "1001", name: "Иван" }];
      return new Response(JSON.stringify(body), { status: 200 });
    }));
    const w = mount(MediaTab);
    await flushPromises();
    expect(w.text()).toContain("pbx-invalid — рекомендуется");
    expect(w.text()).toContain("Проверить звук");
    expect(w.text()).toContain("pls-wait-connect-call (языковой пакет)");  // удержание: подставлен звук пакета
    expect(w.text()).toContain("подставлен подходящий звук");
    expect(w.text()).toContain("1001 · Иван");
    expect((w.find('select[aria-label="Неверный номер"]').element as HTMLSelectElement).value).toBe("pack:pbx-invalid");
  });
  it("с файлами списки доступны и подсказка скрыта", async () => {
    mockApi([{ id: 1, name: "Привет", duration_ms: 3000, size_bytes: 10, used_by: "" }]);
    const w = mount(MediaTab);
    await flushPromises();
    expect(w.text()).not.toContain("Своих файлов пока нет");
    expect(w.findAll("select").every((s) => s.attributes("disabled") === undefined)).toBe(true);
    expect(w.text()).toContain("Привет");
  });
});
