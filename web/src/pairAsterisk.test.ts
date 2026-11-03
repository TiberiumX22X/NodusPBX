import { describe, expect, it } from "vitest";
import { pairJobText, pairSwitchText, pairVersions } from "./pairAsterisk";

describe("pairAsterisk", () => {
  it("versions", () => {
    expect(pairVersions([])).toBe("—");
    expect(pairVersions([{ version: "22.5.2", ok: true, current: true }, { version: "22.10.1", ok: false, current: false }]))
      .toBe("22.5.2 (в работе), 22.10.1 (не прошла проверку)");
  });
  it("switch and job", () => {
    expect(pairSwitchText({ state: "prepared", active: "22.10.1" })).toContain("при переключении узлов");
    expect(pairSwitchText(null)).toBe("—");
    expect(pairJobText({ state: "running", version: "22.10.1", percent: 40 })).toBe("идёт: 22.10.1 40%");
    expect(pairJobText(undefined)).toBe("—");
  });
});
