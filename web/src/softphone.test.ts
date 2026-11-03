import { describe, expect, it } from "vitest";
import { cleanNumber, clock, sipUri, wsUrl } from "./softphone";

describe("softphone helpers", () => {
  it("строит адрес WebSocket по схеме страницы", () => {
    expect(wsUrl({ protocol: "https:", host: "pbx.local" })).toBe("wss://pbx.local/api/softphone/ws");
    expect(wsUrl({ protocol: "http:", host: "10.0.0.5:8000" })).toBe("ws://10.0.0.5:8000/api/softphone/ws");
  });
  it("собирает SIP-адрес", () => {
    expect(sipUri("7000", "pbx.local")).toBe("sip:7000@pbx.local");
  });
  it("очищает набранный номер", () => {
    expect(cleanNumber("+7 (900) 111-22-33")).toBe("+79001112233");
    expect(cleanNumber("12ab")).toBe("");
    expect(cleanNumber("")).toBe("");
  });
  it("показывает время", () => {
    expect(clock(65)).toBe("1:05");
  });
});
