import { describe, expect, it } from "vitest";
import { BACKUP_FIELDS } from "./settingsFields";
import { roleLabel } from "./labels";

const field = (key: string) => BACKUP_FIELDS.find((f) => f.key === key)!;

describe("расписание копий: зависимость полей", () => {
  it("«День недели» доступен только при «Раз в неделю»", () => {
    for (const [mode, off] of [["daily", true], ["weekly", false], ["days", true]] as const)
      expect(field("backup.weekday").off!({ "backup.schedule": mode })).toBe(off);
  });
  it("«Дни недели» доступны только при «По выбранным дням»", () => {
    for (const [mode, off] of [["daily", true], ["weekly", true], ["days", false]] as const)
      expect(field("backup.days").off!({ "backup.schedule": mode })).toBe(off);
  });
});

describe("названия ролей", () => {
  it("оператор конференций по-русски", () => {
    expect(roleLabel("conference_operator")).toBe("Оператор конференций");
  });
});
