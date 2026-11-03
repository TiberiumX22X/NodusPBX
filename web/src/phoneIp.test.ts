import { describe, expect, it } from "vitest";
import { phoneHost, phoneUrl } from "./phoneIp";

describe("адрес телефона", () => {
  it("делает ссылку из IPv4, с портом SIP и без", () => {
    expect(phoneUrl("192.168.2.5")).toBe("http://192.168.2.5/");
    expect(phoneUrl("192.168.2.5:5060")).toBe("http://192.168.2.5/");
  });
  it("понимает IPv6", () => {
    expect(phoneUrl("fe80::1")).toBe("http://[fe80::1]/");
    expect(phoneHost("[fe80::1]:5060")).toBe("fe80::1");
  });
  it("не принимает ничего, кроме адреса", () => {
    for (const bad of ["", null, undefined, "javascript:alert(1)", "evil.com/x", "999.1.1.1", "1.2.3", "a b", "http://1.2.3.4"]) {
      expect(phoneUrl(bad as string | null)).toBeNull();
    }
  });
});
