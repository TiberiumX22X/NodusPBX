import { describe, expect, it } from "vitest";
import { isListed, NEIGHBORS, offsetText, RUSSIA, zoneLabel } from "./timezones";

describe("timezones", () => {
  it("Россия по городам, от запада к востоку", () => {
    expect(RUSSIA.length).toBeGreaterThanOrEqual(25);
    expect(RUSSIA[0].id).toBe("Europe/Kaliningrad");
    expect(RUSSIA.find((z) => z.id === "Europe/Moscow")?.label).toContain("UTC+3");
    expect(RUSSIA.some((z) => z.id === "Asia/Yekaterinburg")).toBe(true);
  });
  it("подписи и смещения", () => {
    expect(offsetText(0)).toBe("UTC");
    expect(offsetText(5.5)).toBe("UTC+5:30");
    expect(zoneLabel("Asia/Omsk")).toContain("Омск");
    expect(zoneLabel("Pacific/Fiji")).toBe("Pacific/Fiji");
  });
  it("известные и чужие пояса", () => {
    expect(isListed("UTC")).toBe(true);
    expect(NEIGHBORS.some((z) => z.id === "Europe/Minsk")).toBe(true);
    expect(isListed("Pacific/Fiji")).toBe(false);
  });
});
