import { flushPromises, mount } from "@vue/test-utils";
import { beforeEach, describe, expect, it, vi } from "vitest";
import BackupsView from "./views/BackupsView.vue";
import { session } from "./session";

const ARC = {
  enabled: true, mode: "smb", target: "nas.local", share: "pbx", mounted: false, mount_point: "/mnt/nodus-archive",
  has_password: true, helper: true, pending: 0, archived: 0, last: null,
};
const SYS = {
  version: "0.0.1", build: null, migration: "0032", helper: true, signature_required: false, max_upload_mb: 512,
  versions: [], history: [], staged_update: null, staged_restore: null,
  job: { state: "none", action: null, at: null, message: null },
};

function mockApi() {
  const calls: string[] = [];
  vi.stubGlobal("confirm", () => true);
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push(`${init?.method ?? "GET"} ${url}`);
    const body = url === "/api/archive" ? ARC : url === "/api/system/info" ? SYS : url === "/api/backups" ? { items: [], dir: "/x" } : {};
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  return calls;
}
beforeEach(() => { session.permissions = ["nodes.manage"]; });

describe("архив: подключение хранилища", () => {
  it("экран открывается и показывает состояние подключения SMB", async () => {
    mockApi();
    const w = mount(BackupsView);
    await flushPromises();
    expect(w.text()).toContain("не подключено");
    expect(w.text()).toContain("//nas.local/pbx");
  });

  it("кнопка «Подключить хранилище» отправляет запрос", async () => {
    const calls = mockApi();
    const w = mount(BackupsView);
    await flushPromises();
    await w.findAll("button").find((b) => b.text() === "Подключить хранилище")!.trigger("click");
    await flushPromises();
    expect(calls).toContain("POST /api/archive/mount");
  });
});
