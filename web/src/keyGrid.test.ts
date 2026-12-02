import { describe, expect, it } from "vitest";
import { applyImport, emptySlot, fromSlots, insertGap, occupiedBeyond, removeShift, resize, swap, toSlots, zonesOf } from "./keyGrid";

const k = (position: number, number: string, label: string | null = null) => ({ position, number, label, mode: "blf" as const });

describe("keyGrid", () => {
  it("делит клавиши на аппарат и панели EXT", () => {
    const z = zonesOf(24, 2);
    expect(z.map((x) => [x.id, x.from, x.to])).toEqual([["phone", 1, 24], ["ext1", 25, 64], ["ext2", 65, 104]]);
    expect(zonesOf(0, 2)).toEqual([]);
  });

  it("туда и обратно сохраняет только занятые клавиши", () => {
    const s = toSlots([k(2, "7001", "Шеф"), k(5, "7002")], 6);
    expect(s).toHaveLength(6);
    expect(fromSlots(s)).toEqual([k(2, "7001", "Шеф"), k(5, "7002")]);
  });

  it("swap меняет местами и перемещает в пустую", () => {
    const s = toSlots([k(1, "a"), k(2, "b")], 4);
    expect(fromSlots(swap(s, 0, 1)).map((x) => x.number)).toEqual(["b", "a"]);
    expect(fromSlots(swap(s, 1, 3))).toEqual([k(1, "a"), k(4, "b")]);
    expect(fromSlots(swap(s, 0, 99))).toEqual(fromSlots(s));
  });

  it("insertGap сдвигает вниз, если есть место", () => {
    const s = toSlots([k(1, "a"), k(2, "b")], 3);
    expect(fromSlots(insertGap(s, 0)!)).toEqual([k(2, "a"), k(3, "b")]);
    expect(insertGap(toSlots([k(3, "c")], 3), 0)).toBeNull();
  });

  it("removeShift поднимает остальные", () => {
    const s = toSlots([k(1, "a"), k(2, "b"), k(3, "c")], 3);
    expect(fromSlots(removeShift(s, 0))).toEqual([k(1, "b"), k(2, "c")]);
  });

  it("resize и occupiedBeyond защищают занятые клавиши", () => {
    const s = toSlots([k(5, "x")], 6);
    expect(occupiedBeyond(s, 4)).toBe(true);
    expect(occupiedBeyond(s, 5)).toBe(false);
    expect(resize(s, 8)).toHaveLength(8);
    expect(resize([emptySlot()], 3)).toHaveLength(3);
  });

  it("импорт: заменить или дополнить, лишнее считается", () => {
    const s = toSlots([k(1, "old"), k(2, "keep")], 3);
    const merged = applyImport(s, [k(1, "new"), k(9, "far")], false);
    expect(fromSlots(merged.slots)).toEqual([k(1, "new"), k(2, "keep")]);
    expect(merged.skipped).toBe(1);
    expect(fromSlots(applyImport(s, [k(3, "z")], true).slots)).toEqual([k(3, "z")]);
  });
});


it("Fanvil: 2 страницы аппарата и 3 страницы одной EXT без потери последней клавиши", () => {
  const layout = { phone_page_size: 9, module_page_size: 20, module_pages: 3, max_modules: 1 };
  const zones = zonesOf(18, 1, layout);
  expect(zones.map(z => [z.from, z.to])).toEqual([[1,9],[10,18],[19,38],[39,58],[59,78]]);
  expect(zones[4].title).toContain("страница 3");
  expect(fromSlots(toSlots([k(78, "7000")], 78))).toEqual([k(78, "7000")]);
});
