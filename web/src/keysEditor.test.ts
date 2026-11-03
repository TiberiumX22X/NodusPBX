import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import KeysEditor from "./components/KeysEditor.vue";
import type { DeviceRow } from "./api";

const dev = {
  id: 7, mac: "00:15:65:AA:00:01", number: "7000", modules: 1,
  keys: [{ position: 1, number: "7001", label: "Шеф", mode: "blf" }, { position: 3, number: "7002", label: null, mode: "line" }],
} as unknown as DeviceRow;

function setup() {
  HTMLDialogElement.prototype.showModal = vi.fn();
  HTMLDialogElement.prototype.close = vi.fn();
  const w = mount(KeysEditor);
  (w.vm as unknown as { open: (d: DeviceRow, n: number) => void }).open(dev, 6);
  return w;
}

describe("KeysEditor", () => {
  it("показывает зоны: аппарат и одну панель EXT", async () => {
    const w = setup();
    await w.vm.$nextTick();
    const titles = w.findAll("summary").map((s) => s.text());
    expect(titles[0]).toContain("На аппарате (клавиши 1–6)");
    expect(titles[1]).toContain("EXT 1 (клавиши 7–46)");
    expect(w.findAll(".krow")).toHaveLength(46);
  });

  it("кнопка ↓ переставляет клавишу и она уходит в сохранение на новое место", async () => {
    const w = setup();
    await w.vm.$nextTick();
    await w.findAll(".krow")[0].find("button[aria-label='Ниже']").trigger("click");
    const inputs = w.findAll(".krow input.mono");
    expect((inputs[0].element as HTMLInputElement).value).toBe("");
    expect((inputs[1].element as HTMLInputElement).value).toBe("7001");
  });

  it("у каждого элемента есть подсказка", async () => {
    const w = setup();
    await w.vm.$nextTick();
    const bare = w.findAll("button, input, select, a").filter((e) => !e.attributes("title"));
    expect(bare).toHaveLength(0);
  });
});

describe("KeysEditor: число панелей", () => {
  it("смена числа панелей не ломает окно", async () => {
    const w = setup();
    await w.vm.$nextTick();
    const errors: unknown[] = [];
    w.vm.$.appContext.config.errorHandler = (e) => errors.push(e);
    const sel = w.find("select");
    await sel.setValue(3);
    expect(errors).toEqual([]);
    expect(w.findAll(".krow")).toHaveLength(6 + 120);
    await sel.setValue(0);
    expect(w.findAll(".krow")).toHaveLength(6);
    expect(errors).toEqual([]);
  });
});
