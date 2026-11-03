// Проверка файла до отправки и подписи этапов загрузки (общие для модели расшифровки и прошивок).
export const MB = 1024 * 1024;

export const sizeText = (b: number): string =>
  b >= MB ? `${(b / MB).toFixed(b >= 10 * MB ? 0 : 1)} МБ` : `${Math.max(1, Math.round(b / 1024))} КБ`;

export interface Rule { maxBytes: number; ext?: string; what: string; hint?: string }

/** Вернуть текст ошибки или пустую строку, если файл подходит. */
export function checkFile(f: { name: string; size: number }, r: Rule): string {
  if (f.size === 0) return "Файл пустой";
  if (r.ext && !f.name.toLowerCase().endsWith(r.ext)) {
    return `${r.what}: нужен файл ${r.ext}, выбран «${f.name}»`;
  }
  if (f.size > r.maxBytes) {
    return `${r.what}: файл ${sizeText(f.size)}, а предел ${sizeText(r.maxBytes)}.${r.hint ? " " + r.hint : ""}`;
  }
  return "";
}

/** Безопасное имя файла прошивки: латиница, цифры, точка, дефис, подчёркивание. */
export const safeName = (n: string): string => {
  const s = n.replace(/[^A-Za-z0-9._-]/g, "_").replace(/^[._-]+/, "");
  return s || "firmware.bin";
};

export interface Stage { percent: number; stage: string }

/** Этап по ходу передачи: после 100 % файл ещё обрабатывается на станции. */
export function stageOf(loaded: number, total: number, after: string): Stage {
  if (total <= 0) return { percent: 0, stage: "Передача файла" };
  const p = Math.min(100, Math.floor((loaded / total) * 100));
  if (p >= 100) return { percent: 100, stage: after };
  return { percent: p, stage: `Передача файла: ${sizeText(loaded)} из ${sizeText(total)}` };
}
