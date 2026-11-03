// Вспомогательное для софтфона: адреса и разбор номера. Без сети, чтобы проверять тестами.

export function wsUrl(loc: { protocol: string; host: string }): string {
  return `${loc.protocol === "https:" ? "wss" : "ws"}://${loc.host}/api/softphone/ws`;
}

export function sipUri(number: string, host: string): string {
  return `sip:${number}@${host}`;
}

/** Набранный номер: цифры, * # и + в начале; пробелы и скобки убираем. */
export function cleanNumber(raw: string): string {
  const s = raw.replace(/[\s()\-]/g, "");
  return /^\+?[0-9*#]{1,31}$/.test(s) ? s : "";
}

export function clock(s: number): string {
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
