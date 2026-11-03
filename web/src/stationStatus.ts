import { ref } from "vue";
import { api, type StationLevel, type StationOverview } from "./api";

/** Общее состояние станции для индикатора в меню и карточки на дашборде. */
export const overview = ref<StationOverview | null>(null);

export async function refreshOverview(): Promise<void> {
  try {
    overview.value = await api<StationOverview>("GET", "/api/events/overview");
  } catch {
    /* индикатор не должен мешать работе */
  }
}

const TITLE: Record<StationLevel, string> = {
  ok: "Норма", off: "Выключено", info: "Сведения", warning: "Внимание", error: "Неисправность",
};
export const levelTitle = (level: StationLevel): string => TITLE[level] ?? level;

const COLOR: Record<StationLevel, string> = {
  ok: "var(--ok)", off: "var(--muted)", info: "var(--primary)", warning: "var(--amber)", error: "var(--err)",
};
export const levelColor = (level: StationLevel): string => COLOR[level] ?? "var(--muted)";
