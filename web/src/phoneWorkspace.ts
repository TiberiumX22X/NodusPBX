import type { DeviceRow } from "./api";
export interface PhoneProfile {
  id: number;
  name: string;
  description: string | null;
  params: Record<string, unknown>;
  key_template_id: number | null;
  devices: number;
}
export interface PhoneOptions {
  employees: {
    id: number;
    name: string;
    extension_id: number | null;
    department: string | null;
  }[];
  extensions: { id: number; name: string; number: string }[];
  can_create_extension: boolean;
}
export interface PhoneOverview {
  device: DeviceRow;
  employees: { id: number; name: string; department: string | null }[];
  effective_params: Record<string, unknown>;
  model_params: Record<string, unknown>;
  profile_params: Record<string, unknown>;
  checks: { code: string; ok: boolean; message: string }[];
  registration: string;
  registrations: number;
  config_server: string;
  checked_at: string;
}
export function queryParam(name: string): string {
  return new URLSearchParams(location.hash.split("?")[1] ?? "").get(name) ?? "";
}
export const PARAM_FIELDS = [
  { key: "timezone", label: "Часовой пояс", kind: "text" },
  { key: "language", label: "Язык (две буквы)", kind: "text" },
  { key: "date_format", label: "Формат даты (0–5)", kind: "number" },
  {
    key: "time_format",
    label: "Формат времени (0 — 12 ч, 1 — 24 ч)",
    kind: "number",
  },
  { key: "vlan_dhcp", label: "VLAN по DHCP (0/1)", kind: "number" },
  { key: "vlan_manual", label: "VLAN вручную (0/1)", kind: "number" },
  { key: "vlan_tag", label: "Метка VLAN (0–4094)", kind: "number" },
  { key: "vlan_priority", label: "Приоритет VLAN (0–7)", kind: "number" },
  { key: "brightness", label: "Яркость (0–100)", kind: "number" },
  { key: "auto_answer", label: "Автоответ", kind: "bool" },
  { key: "bluetooth", label: "Bluetooth", kind: "bool" },
  { key: "screensaver", label: "Заставка", kind: "bool" },
];
