import { mount, flushPromises } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import NumberplanTab from "./views/NumberplanTab.vue";

const rows = [
  { time: "2026-10-01 10:00", caller: "+79040000001", callee: "1001", name: "А", answered: true, talk: "0:10", record: "", flags: [], verdict: "прослушать запись", reason: "" },
  { time: "2026-10-01 09:00", caller: "+79040000002", callee: "1002", name: "Б", answered: false, talk: "", record: "", flags: ["волна"], verdict: "подозрительно (волна)", reason: "" },
  { time: "2026-10-01 11:00", caller: "+79040000003", callee: "1003", name: "В", answered: false, talk: "", record: "", flags: [], verdict: "мошенник вероятно", reason: "" },
];

vi.mock("./session", () => ({ can: () => true, session: {} }));
vi.mock("./api", () => ({
  api: vi.fn(async (_m: string, path: string) => {
    if (path.startsWith("/api/antifraud/numberplan")) return { loaded: false, builtin_codes: 100, files: [] };
    if (path.startsWith("/api/antifraud/rules")) return [];
    return {};
  }),
  upload: vi.fn(async () => ({
    total: 3, skipped: 0, counts: { "прослушать запись": 1, "подозрительно (волна)": 1, "мошенник вероятно": 1 },
    bad_numbers: 0, waves: 1, top_callers: [], rows,
  })),
}));

async function open() {
  const w = mount(NumberplanTab);
  await flushPromises();
  const input = w.find('input[aria-label="Файл журнала звонков"]');
  Object.defineProperty(input.element, "files", { value: [new File(["x"], "a.csv")] });
  await w.findAll("button").find((b) => b.text() === "Разобрать")!.trigger("click");
  await flushPromises();
  return w;
}
const callers = (w: ReturnType<typeof mount>) => w.findAll("tbody tr td:nth-child(2)").map((t) => t.text());

describe("разбор журнала звонков", () => {
  it("фильтр по выводу и номеру", async () => {
    const w = await open();
    expect(callers(w)).toHaveLength(3);
    const sel = w.findAll("select").find((s) => s.text().includes("мошенник вероятно"))!;
    await sel.setValue("мошенник вероятно");
    expect(callers(w)).toEqual(["+79040000003"]);
    await sel.setValue("");
    await w.find('input[placeholder="часть номера"]').setValue("0002");
    expect(callers(w)).toEqual(["+79040000002"]);
  });

  it("сортировка по времени меняет направление", async () => {
    const w = await open();
    const head = w.findAll("th button").find((b) => b.text().startsWith("Время"))!;
    await head.trigger("click");
    expect(callers(w)).toEqual(["+79040000002", "+79040000001", "+79040000003"]);
    await head.trigger("click");
    expect(callers(w)).toEqual(["+79040000003", "+79040000001", "+79040000002"]);
  });

  it("кнопка «Заблокировать» отправляет номер в чёрный список", async () => {
    const { api } = await import("./api");
    const w = await open();
    await w.findAll("button").find((b) => b.text() === "Заблокировать")!.trigger("click");
    await flushPromises();
    expect(api).toHaveBeenCalledWith("POST", "/api/number-lists",
      expect.objectContaining({ list_kind: "black", pattern: "+79040000001" }));
    expect(w.text()).toContain("В чёрном списке");
  });
});
