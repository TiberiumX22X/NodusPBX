import { reactive } from "vue";
import { api, ApiError } from "./api";

export type Status = "loading" | "anon" | "mfa_required" | "mfa_enroll_required" | "ok";

interface MeResponse {
  status: string;
  password_change_required?: boolean;
  user?: { id: number; login: string; full_name: string | null; role: string };
  permissions?: string[];
  timezone?: string;
  idle_timeout_minutes?: number;
  can_skip?: boolean;
}

export const session = reactive({
  status: "loading" as Status,
  passwordChangeRequired: false,
  login: "",
  fullName: "" as string | null,
  role: "",
  permissions: [] as string[],
  timezone: "UTC",
  idleMinutes: 0,
  canSkip: false,
});

export function can(code: string): boolean {
  return session.permissions.includes(code);
}

function apply(me: MeResponse): void {
  session.status = me.status as Status;
  session.passwordChangeRequired = !!me.password_change_required;
  if (me.user) {
    session.login = me.user.login;
    session.fullName = me.user.full_name;
    session.role = me.user.role;
  }
  session.permissions = me.permissions ?? [];
  session.timezone = me.timezone ?? session.timezone;
  session.idleMinutes = me.idle_timeout_minutes ?? 0;
  session.canSkip = !!me.can_skip;
}

export async function refresh(): Promise<void> {
  try {
    apply(await api<MeResponse>("GET", "/api/auth/me"));
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) {
      session.status = "anon";
      session.permissions = [];
    } else {
      throw e;
    }
  }
}

export async function logout(): Promise<void> {
  try {
    await api("POST", "/api/auth/logout");
  } finally {
    session.status = "anon";
    session.permissions = [];
  }
}

export function formatTime(iso: string | null): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat("ru-RU", {
    timeZone: session.timezone, day: "2-digit", month: "2-digit", year: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  }).format(new Date(iso)).replace(",", "");
}
