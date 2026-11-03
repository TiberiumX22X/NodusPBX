import { describe, expect, it } from "vitest";
import { MB, checkFile, safeName, sizeText, stageOf } from "./uploadCheck";

const rule = { maxBytes: 300 * MB, ext: ".zip", what: "Модель", hint: "Нужна vosk-model-small-ru." };

describe("uploadCheck", () => {
  it("accepts a normal archive", () => {
    expect(checkFile({ name: "vosk-model-small-ru-0.22.zip", size: 45 * MB }, rule)).toBe("");
  });
  it("rejects huge, empty and wrong type", () => {
    expect(checkFile({ name: "vosk-model-ru-0.22.zip", size: 1500 * MB }, rule)).toMatch(/1500 МБ.*300 МБ.*small/);
    expect(checkFile({ name: "a.zip", size: 0 }, rule)).toBe("Файл пустой");
    expect(checkFile({ name: "model.tar.gz", size: MB }, rule)).toMatch(/нужен файл \.zip/);
  });
  it("extension check is case-insensitive", () => {
    expect(checkFile({ name: "MODEL.ZIP", size: MB }, rule)).toBe("");
  });
  it("sizes and names", () => {
    expect(sizeText(2048)).toBe("2 КБ");
    expect(sizeText(1.5 * MB)).toBe("1.5 МБ");
    expect(safeName("Фирмварь 1.0.bin")).toBe("1.0.bin");
    expect(safeName("--bad name!.bin")).toBe("bad_name_.bin");
    expect(safeName("прошивка")).toBe("firmware.bin");
  });
  it("stages", () => {
    expect(stageOf(0, 0, "x")).toEqual({ percent: 0, stage: "Передача файла" });
    expect(stageOf(5 * MB, 10 * MB, "x").percent).toBe(50);
    expect(stageOf(10 * MB, 10 * MB, "Распаковка")).toEqual({ percent: 100, stage: "Распаковка" });
  });
});
