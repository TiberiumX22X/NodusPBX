// Часовые пояса для выбора в интерфейсе. Список один на портал и телефоны: server/nodus/timezones.json
// (сервер берёт из него пояса для телефонов, интерфейс — подписи). Россия идёт по городам,
// остальное — соседние страны и UTC; «другой» — любой пояс IANA вручную.
import raw from "../../server/nodus/timezones.json";

export interface Zone { id: string; label: string; offset: number }
interface Row { id: string; city: string; offset: number; group: string }

export function offsetText(h: number): string {
  if (h === 0) return "UTC";
  const sign = h < 0 ? "−" : "+";
  const a = Math.abs(h);
  const whole = Math.floor(a);
  const min = Math.round((a - whole) * 60);
  return `UTC${sign}${whole}${min ? ":" + String(min).padStart(2, "0") : ""}`;
}

const zone = (r: Row): Zone => ({ id: r.id, offset: r.offset, label: `${r.city} (${offsetText(r.offset)})` });

const rows = raw as Row[];
export const RUSSIA: Zone[] = rows.filter((r) => r.group === "ru").map(zone);
export const NEIGHBORS: Zone[] = rows.filter((r) => r.group !== "ru").map(zone);

export const OTHER = "__other";

export const isListed = (id: string): boolean => [...RUSSIA, ...NEIGHBORS].some((z) => z.id === id);

/** Подпись пояса для показа пользователю: город и смещение, а для чужого пояса — сам идентификатор. */
export function zoneLabel(id: string): string {
  const z = [...RUSSIA, ...NEIGHBORS].find((x) => x.id === id);
  return z ? z.label : id;
}
