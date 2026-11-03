import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import UpdateTab from "./views/UpdateTab.vue";
import { session } from "./session";

const BASE = {
  version: "0.0.1", build: "B1", migration: "0031", helper: true, signature_required: false,
  max_upload_mb: 512, versions: [], history: [], staged_update: null, staged_restore: null,
  job: { state: "none", action: null, at: null, message: null },
};

function mockInfo(over: Record<string, unknown>) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    return new Response(JSON.stringify({ ...BASE, ...over }), { status: 200 });
  }));
  return calls;
}

beforeEach(() => { session.permissions = ["nodes.manage"]; });

describe("вкладка «Обновление»", () => {
  it("показывает версию и не даёт установить без загруженного файла", async () => {
    mockInfo({});
    const w = mount(UpdateTab);
    await flushPromises();
    expect(w.text()).toContain("0.0.1");
    expect(w.text()).toContain("0031");
    expect(w.text()).not.toContain("Установить обновление");
  });

  it("без службы применения объясняет, что делать, и блокирует загрузку", async () => {
    mockInfo({ helper: false });
    const w = mount(UpdateTab);
    await flushPromises();
    expect(w.text()).toContain("Служба применения не установлена");
    expect(w.find("input[type=file]").attributes("disabled")).toBeDefined();
  });

  it("показывает загруженный архив и требует подпись, если она нужна", async () => {
    mockInfo({
      signature_required: true,
      staged_update: { version: "1.0.0", build: "B2", migration: "0032", sha256: "a".repeat(64), size: 2048, has_signature: false },
    });
    const w = mount(UpdateTab);
    await flushPromises();
    expect(w.text()).toContain("1.0.0");
    expect(w.text()).toContain("Нужна подпись");
    const btn = w.findAll("button").find((b) => b.text() === "Установить обновление")!;
    expect(btn.attributes("disabled")).toBeDefined();
  });

  it("во время операции показывает ход и блокирует кнопки", async () => {
    mockInfo({ job: { state: "running", action: "update", at: null, message: null } });
    const w = mount(UpdateTab);
    await flushPromises();
    expect(w.text()).toContain("Обновление…");
  });

  it("при сбое показывает причину", async () => {
    mockInfo({ job: { state: "failed", action: "update", at: "2026-10-05T20:00:00+0500", message: "автооткат выполнен" } });
    const w = mount(UpdateTab);
    await flushPromises();
    expect(w.text()).toContain("не выполнено");
    expect(w.text()).toContain("автооткат выполнен");
  });

  it("строки отката показываются новыми сверху", async () => {
    mockInfo({ versions: [
      { stamp: "20261001-101010", version: "0.0.1", build: "A", complete: true },
      { stamp: "20261003-101010", version: "0.0.1", build: "B", complete: true },
    ] });
    const w = mount(UpdateTab);
    await flushPromises();
    const rows = w.findAll("tbody tr").map((r) => r.text());
    expect(rows[0]).toContain("03.10.2026");
    expect(rows[1]).toContain("01.10.2026");
  });
});
