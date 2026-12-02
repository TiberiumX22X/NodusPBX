// Единое оформление дат и времени в интерфейсе.

/** Краткая дата и время: «10.10.26, 21:41». */
export const when = (iso: string): string =>
  new Date(iso).toLocaleString("ru-RU", { dateStyle: "short", timeStyle: "short" });

/** Полная дата и время; пустое значение — пустая строка. */
export const whenFull = (iso: string | null | undefined): string =>
  (iso ? new Date(iso).toLocaleString("ru-RU") : "");

/** Календарная дата без преобразования часового пояса: YYYY-MM-DD → DD.MM.YYYY. */
export const dateOnly = (iso: string): string => iso.split("-").reverse().join(".");
