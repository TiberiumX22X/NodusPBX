import { describe, expect, it } from "vitest";
import { levelColor, levelTitle } from "./stationStatus";

describe("светофор состояния", () => {
  it("подписи уровней по-русски, цвет не единственный признак", () => {
    expect(levelTitle("ok")).toBe("Норма");
    expect(levelTitle("warning")).toBe("Внимание");
    expect(levelTitle("error")).toBe("Неисправность");
    expect(levelTitle("off")).toBe("Выключено");
  });
  it("цвета для каждого уровня", () => {
    expect(levelColor("error")).toContain("--err");
    expect(levelColor("ok")).toContain("--ok");
    expect(levelColor("off")).toContain("--muted");
  });
});
