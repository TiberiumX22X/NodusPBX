// Тексты раздела «Пара узлов: версия Asterisk».
export interface PairStatus {
  running?: string | null;
  installed?: { version: string; ok: boolean | null; current: boolean }[];
  build?: { state?: string | null; version?: string | null; stage?: string | null; percent?: number | null } | null;
  switch?: { state?: string | null; active?: string | null; previous?: string | null } | null;
  job?: { state?: string | null } | null;
}

export const ROLE_NAMES: Record<string, string> = { primary: "главный", standby: "резервный" };

export function pairVersions(list: PairStatus["installed"]): string {
  const l = (list ?? []).map((i) => i.version + (i.current ? " (в работе)" : i.ok === false ? " (не прошла проверку)" : ""));
  return l.length ? l.join(", ") : "—";
}

export function pairSwitchText(s: PairStatus["switch"]): string {
  switch (s?.state) {
    case "pending": return `ждёт подтверждения: ${s.active}`;
    case "prepared": return `подготовлена ${s.active}, вступит при переключении узлов`;
    case "confirmed": return s.active ? `подтверждена ${s.active}` : "—";
    case "rolled_back": return "возвращена прежняя";
    case "failed": return "последнее переключение не удалось";
    default: return "—";
  }
}

export function pairJobText(b: PairStatus["build"]): string {
  if (b?.state === "running") return `идёт: ${b.version ?? ""} ${b.percent ?? 0}%`;
  if (b?.state === "failed") return `не удалась: ${b.version ?? ""}`;
  if (b?.state === "ok") return `готово: ${b.version ?? ""}`;
  return "—";
}
