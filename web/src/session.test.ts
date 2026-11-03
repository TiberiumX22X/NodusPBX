import { describe, expect, it } from "vitest";
import { formatTime, session } from "./session";

describe("formatTime", () => {
  it("показывает время в часовом поясе станции", () => {
    session.timezone = "Asia/Yekaterinburg";
    expect(formatTime("2026-10-03T03:12:00Z")).toBe("03.10.2026 08:12:00");
  });
  it("прочерк для пустого значения", () => {
    expect(formatTime(null)).toBe("—");
  });
});
