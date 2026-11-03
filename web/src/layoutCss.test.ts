import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// Общие правила вёрстки, без которых экраны ломались (проверка владельца 21.10.2026):
// слипшийся текст, «скрытый» выбор файла на виду, панели фильтров, уехавшие вправо.
const css = readFileSync(resolve(process.cwd(), "src", "style.css"), "utf-8");
const views = (name: string) => readFileSync(resolve(process.cwd(), "src", "views", name), "utf-8");

describe("общие правила вёрстки", () => {
  it("скрытый выбор файла остаётся скрытым", () => {
    expect(css).toContain('input[type="file"][hidden] { display: none; }');
  });
  it("подпись и пояснение под ней разнесены по строкам", () => {
    expect(css).toMatch(/\.lbl \{ display: flex; flex-direction: column;/);
  });
  it("карточка фильтров: отступ, колонка, выравнивание от левого края", () => {
    expect(css).toMatch(/\.card\.filters \{ padding: 16px; flex-direction: column; align-items: stretch;/);
  });
  it("одиночная кнопка в карточке не растягивается", () => {
    expect(css).toContain(".card.pad > button, .card.panel > button { align-self: flex-start; }");
  });
  it("кнопка в строке фильтров уходит вправо", () => {
    expect(css).toContain(".head > .end, .bar > .end, .row > .end, .pager > .end { margin-left: auto; }");
  });
  it("плитки состояния имеют общий вид", () => {
    expect(css).toMatch(/\.stats \{ display: grid;/);
    expect(css).toMatch(/\.card\.stat \{ padding: 16px;/);
  });
  it("экраны не переопределяют общую карточку фильтров", () => {
    for (const v of ["CallsView.vue", "RecordingsView.vue"]) {
      expect(views(v)).not.toMatch(/\n\.filters \{/);
    }
  });
  it("панели настроек одной ширины с остальными карточками", () => {
    expect(css).not.toMatch(/\.panel \{[^}]*max-width/);
  });
  it("метка роли не рвётся на строки", () => {
    expect(css).toMatch(/\.pill \{[^}]*white-space: nowrap/);
  });
  it("имя служебной переменной не показывается в подсказке копий", () => {
    expect(readFileSync(resolve(process.cwd(), "src", "settingsFields.ts"), "utf8")).not.toContain("NODUS_ARCHIVE_PASSWORD");
  });
  it("длинные подробности аудита переносятся, опасная кнопка читается", () => {
    expect(css).toContain("td.wrap {");
    expect(css).toContain("button.primary.danger {");
  });
});
