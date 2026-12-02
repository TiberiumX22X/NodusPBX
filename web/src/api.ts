export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = unknown>(
  method: string, url: string, body?: unknown, headers: Record<string, string> = {},
): Promise<T> {
  const res = await fetch(url, {
    method,
    credentials: "same-origin",
    headers: body === undefined ? headers : { "Content-Type": "application/json", ...headers },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    let message = `Ошибка ${res.status}`;
    try {
      const data = await res.json();
      const d = data.detail;
      if (typeof d === "string") message = d;
      else if (Array.isArray(d)) message = d.map((x: { msg?: string }) => x.msg).join("; ");
    } catch {
      /* тело не JSON */
    }
    throw new ApiError(res.status, message);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export async function upload<T = unknown>(url: string, file: Blob, method = "PUT"): Promise<T> {
  const res = await fetch(url, { method, credentials: "same-origin", body: file });
  if (!res.ok) {
    let message = `Ошибка ${res.status}`;
    try {
      const d = (await res.json()).detail;
      if (typeof d === "string") message = d;
    } catch {
      /* тело не JSON */
    }
    throw new ApiError(res.status, message);
  }
  return (await res.json()) as T;
}

export interface UserRow {
  id: number; login: string; full_name: string | null; role_id: number; role: string;
  is_active: boolean; locked: boolean; has_totp: boolean; must_change_password: boolean;
  last_login: string | null;
}
export interface RoleRow {
  id: number; name: string; description: string | null; is_system: boolean; permissions: string[];
}
export interface PermissionRow { code: string; description: string | null }
export interface SettingRow { key: string; value: unknown; description: string | null }
export interface AuditItem {
  id: number; at: string; login: string | null; action: string;
  object_type: string | null; object_id: string | null; details: Record<string, unknown> | null;
}

export interface RangeRow {
  id: number; range_start: string; range_end: string; purpose: string | null; comment: string | null;
  size: number; used: number; free: number; next_free: string | null;
}
export interface DirectionRow { id: number; name: string; kind: string; prefixes: string[]; sort_order: number }
export interface ProfileRow {
  id: number; name: string; description: string | null; max_call_seconds: number | null;
  cells: Record<string, boolean>; extensions: number; groups: number;
}
export interface ExceptionRow { id: number; profile_id: number | null; pattern: string; allow: boolean }
export interface GroupRow {
  id: number; name: string; parent_id: number | null; profile_id: number | null;
  paging_priority: number; members: number;
}
export interface ExtensionRow {
  id: number; number: string; name: string; profile_id: number | null; profile: string | null;
  inherited_profiles: string[]; group_ids: number[]; max_registrations: number;
  srtp_mode: string; tls_mode: string; webrtc: boolean; status: string; sip_password?: string;
}
export interface CheckResult {
  allowed: boolean; reason: string; direction?: string | null;
}

export interface ModelParams {
  timezone: string; language: string; date_format: number; time_format: number;
  vlan_dhcp: number; vlan_manual: number; vlan_tag: number; vlan_priority: number;
  auto_answer: boolean; bluetooth: boolean; screensaver: boolean; brightness: number;
  has_admin_password?: boolean; admin_password?: string;
}
export interface PhoneModelRow {
  id: number; name: string; vendor: string | null; description: string | null;
  firmware: string | null; file_name_pattern: string; content_type: string;
  key_layout?: import("./keyGrid").KeyLayout;
  template_body: string; key_count: number; devices: number; note?: string;
  params?: ModelParams; firmware_file?: string | null;
}
export interface TimezoneRow { value: string; label: string }
export interface DeviceKeyRow { position: number; number: string; label: string | null; mode: "blf" | "line" }
export interface DeviceRow {
  key_layout?: import("./keyGrid").KeyLayout;
  profile_id?: number | null; profile?: string | null; params?: Record<string, unknown>;
  id: number; mac: string; model_id: number; model: string | null; extension_id: number | null;
  number: string | null; name: string | null; state: "assigned" | "pending"; note: string | null;
  last_fetch_at: string | null; last_ip: string | null; firmware: string | null; keys: DeviceKeyRow[];
  extension2_id: number | null; number2: string | null;
  key_template_id: number | null; key_template: string | null; modules: number;
}
export interface ForwardRow {
  starts_at?:string|null; ends_at?:string|null; timeout_seconds?:number|null;
  temporary_active?:boolean; temporary?:{ends_at:string}|null; effective_target?:{number:string|null;name:string|null};
  id: number; extension_id: number; number: string; name: string; condition: string;
  condition_label: string; dest_type: "extension" | "ring_group" | "external"; dest_id: number | null;
  dest_number: string | null; target: { number: string | null; name: string | null };
  starts_on: string | null; ends_on: string | null; enabled: boolean;
  status: "active" | "scheduled" | "ended" | "off"; status_label: string; external: boolean;
  note: string | null;
}
export interface KeyTemplateRow {
  id: number; name: string; description: string | null; devices: number; items: DeviceKeyRow[];
}
export interface ImportRow { line: number; mac: string; status: "ok" | "warning" | "error"; message: string; action?: string }
export interface ImportResult {
  dry_run: boolean; created: number; updated: number; errors: number; rows: ImportRow[];
}
export interface CommandResult {
  command: string;
  results: { device_id: number; mac: string; ok: boolean; error: string | null; text: string }[];
}
export interface RebootSchedule {
  enabled: boolean; days: string[]; time: string; batch_size: number; pause_seconds: number; last_run: string | null;
}
export interface RebootResult {
  queued: number; seconds: number; batch: number; pause: number; skipped: { device_id: number; mac: string; reason: string }[];
}
export interface DirectoryRow {
  id: number; full_name: string; position: string | null; department: string | null;
  number: string | null; mobile: string | null; substitute_id: number | null;
  substitute: string | null; show_on_phones: boolean;
  email: string | null; status: "active" | "dismissed"; dismissed_at: string | null; external: boolean;
}

export interface TrunkRow {
  id: number; name: string; description: string | null; host: string; port: number;
  transport: "udp" | "tcp" | "tls"; codecs: string[]; max_channels: number;
  auth_user: string | null; has_password: boolean; register: boolean; enabled: boolean;
  last_check_at: string | null; last_check_ok: boolean | null; last_check_note: string | null;
}
export interface InboundRow {
  id: number; position: number; pattern: string; trunk_id: number | null; trunk: string | null;
  dest_type: "extension" | "group" | "ring_group" | "schedule" | "conference" | "queue" | "ivr"; extension_id: number | null;
  group_id: number | null; dest_id: number | null;
  destination: string; kind: "mask" | "number"; enabled: boolean; comment: string | null;
}
export interface OutboundRow {
  id: number; prefix: string; strip_digits: number; add_prefix: string; trunk_id: number;
  trunk: string | null; backup_trunk_id: number | null; backup_trunk: string | null;
  direction: string | null; enabled: boolean; comment: string | null;
}

export interface FraudSummary {
  mode: "observe" | "enforce"; observe_days: number; started_at: string; days_left: number | null;
  suspicious_24h: number; marked_24h: number; complaints_24h: number; list_entries: number;
  proposals: number;
}
export interface FraudRuleRow {
  code: string; title: string; enabled: boolean; window_seconds: number | null;
  threshold: number | null;
  params: {
    patterns?: string[]; hour_from?: number; hour_to?: number; max_duration?: number;
    foreign_policy?: "pass" | "signal"; min_callees?: number; reject?: boolean;
    scope?: "international" | "intl_premium" | "paid"; exempt?: string[];
  };
}
export interface FraudEventRow {
  id: number; occurred_at: string; caller: string; callee: string; callee_name: string | null;
  signals: { code: string; title: string }[]; action: "observed" | "marked" | "rejected";
  resolution: "blacklisted" | "whitelisted" | null; recording_id?: number | null;
}
export interface FraudProposal {
  caller: string; complaints: number; extensions: string[]; last: string; window_days: number;
}
export interface ListEntry {
  id: number; list_kind: "black" | "white"; pattern: string; type: "exact" | "prefix" | "mask";
  source: "manual" | "file" | "complaint" | "event"; scope_group_id: number | null; scope: string;
  valid_until: string | null; comment: string | null;
}

export interface RingGroupRow {
  id: number; number: string; name: string; strategy: "ringall" | "linear" | "memory";
  timeout_seconds: number; fallback_type: "none" | "extension" | "ring_group";
  fallback_id: number | null; fallback: string; members: { id: number; number: string; name: string }[];
}
export interface ScheduleRow {
  id: number; name: string; timezone: string | null; hours: Record<string, string[][]>;
  holidays: { day: string; name: string }[]; main_type: string; main_id: number | null; main: string;
  alt_type: string; alt_id: number | null; alt: string;
}
export interface ScheduleState {
  open: boolean; reason: string; local_time: string; destination: string;
}
export interface RoomRow {
  id: number; number: string; name: string; pin: string | null; moderator_pin: string | null;
  max_participants: number; enabled: boolean; record: boolean;
  moderators: { id: number; number: string; name: string }[];
}
export interface ConfPerson {
  channel: string; number: string; name: string; moderator: boolean; muted: boolean;
  seconds: number; since: string | null;
}
export interface ConfGroupRow {
  id: number; name: string; members: { id: number; number: string; name: string; start_muted?: boolean }[];
}
export interface CallRow {
  id: number; started_at: string; direction: "internal" | "inbound" | "outbound";
  caller: string; callee: string; caller_country?: string; callee_country?: string;
  answered_by: string | null; trunk: string | null;
  duration_seconds: number; billsec: number; disposition: string; reason: string | null;
  suspicious: boolean; recording_id: number | null; transcript?: "queued" | "done" | "failed" | null;
}
export interface MonitorExt {
  number: string; name: string; state: "online" | "busy" | "offline" | "disabled";
  registrations: number; user_agent: string | null; address: string | null;
  contacts: { uri: string; address: string | null; user_agent: string | null; expires_in: number }[];
}
export interface MonitorData {
  summary: {
    extensions: number; online: number; busy: number; offline: number; disabled: number;
    registrations: number; calls_now: number; calls_today: number; missed_today: number; rejected_today: number;
    missed_share_today: number; calls_week: number; missed_week: number;
    top_week: { number: string; name: string; calls: number }[];
    hours_today: number[]; peak_today: number; peak_today_at: string | null;
    abroad_today: number; premium_today: number; mobile_today: number;
    fraud_today: number; fraud_blocked_today: number;
  };
  extensions: MonitorExt[];
  calls: { id: number; caller: string; callee: string; direction: string; since: string; seconds: number }[];
}

export interface QueueRow {
  id: number; number: string; name: string; strategy: string; agent_timeout: number;
  wrapup_seconds: number; max_wait: number; max_length: number; announce_position: boolean;
  announce_seconds: number; join_empty: boolean; fallback_type: "none" | "extension" | "ring_group";
  fallback_id: number | null; fallback: string;
  members: { id: number; number: string; name: string; penalty: number }[];
}
export interface SoundRow { id: number; name: string; size_bytes: number; duration_ms: number; used_by: number }
export interface IvrRow {
  id: number; number: string; name: string; sound_id: number | null; sound: string | null;
  wait_seconds: number; retries: number; allow_extension_dial: boolean;
  fail_type: string; fail_id: number | null; fail: string;
  options: { digit: string; dest_type: string; dest_id: number | null; destination: string }[];
}

export interface PagingAudience {
  all: { total: number; online: number };
  groups: { id: number; name: string; total: number; online: number }[];
  multicast: string;
}
export interface PageJobRow {
  id: number; created_at: string; sound: string; mode: "sip" | "multicast";
  status: "queued" | "running" | "done" | "cancelled" | "failed"; total: number; answered: number;
  busy: number; no_answer: number; failed: number; started_at: string | null;
  finished_at: string | null; error: string | null;
  audience: { kind?: string; offline?: number; duration_ms?: number };
  items?: { number: string; result: string | null }[];
}

export interface ReportSpec {
  fields: string[]; date_from?: string; date_to?: string; extension?: string;
  group_id?: number; direction?: string; disposition?: string; trunk_id?: number;
}
export interface ReportRun { columns: { id: string; title: string }[]; rows: (string | number)[][]; total: number }
export interface ReportKpi {
  summary: {
    total: number; answered: number; missed: number; busy: number; failed: number; answer_rate: number;
    talk_seconds: number; avg_talk_seconds: number; avg_wait_seconds: number; inbound: number;
    service_level_20: number | null;
  };
  by_direction: Record<string, number>;
  by_day: { day: string; total: number; answered: number; missed: number }[];
  by_hour: number[];
  top_answerers: { number: string; name: string; calls: number; talk_seconds: number }[];
}
export interface SavedReportRow { id: number; name: string; spec: ReportSpec; updated_at: string }

export interface NodesInfo {
  enabled: boolean;
  ha: {
    node: string; address: string; peer_address: string; vip: string; local: string; peer: string | null;
    vip_held: boolean; age_seconds: number; stale: boolean; watch: boolean | null; fenced: string | null; services?: Record<string, boolean>;
    replication: { application_name: string; client_addr: string | null; state: string; replay_lag_s: number | null; lag_bytes: number | null }[];
    receiver: { status: string; sender_host: string; since_msg_s: number | null } | null;
  } | null;
  nodes: { id: number; name: string; address: string; role: string; version: string | null; updated_at: string }[];
  alerts: { id: number; at: string; level: string; code: string; message: string | null; resolved: boolean }[];
  recordings: { pending: number; missing: number; last: { at: number; ok: boolean; pushed?: number; pulled?: number; error?: string } | null };
}

export interface BackupItem { name: string; size: number; kind: "auto" | "manual"; created_at: string }
export interface BackupList { items: BackupItem[]; dir: string; enabled: boolean }

export interface EventItem {
  id: number; at: string; last_at: string; level: "info" | "warning" | "error"; source: string;
  code: string; title: string; details: Record<string, unknown>; node: string | null; count: number;
  acknowledged: boolean; resolved: boolean; notified: boolean;
}
export interface EventList { total: number; items: EventItem[] }
export interface EventSummary { open: number; error: number; warning: number; info: number }
export type StationLevel = "ok" | "off" | "info" | "warning" | "error";
export interface StationItem { key: string; title: string; level: StationLevel; text: string; link: string }
export interface StationOverview { level: StationLevel; items: StationItem[]; open: number }
export interface ChannelItem {
  id: number; name: string; kind: "email" | "webhook"; enabled: boolean;
  min_level: "info" | "warning" | "error"; config: Record<string, unknown>;
  has_secret: boolean; last_ok_at: string | null; last_error: string | null;
}

export interface ArchiveState {
  enabled: boolean; mode: "path" | "rsync" | "smb" | "nfs"; target: string; pending: number; archived: number;
  share: string; mounted: boolean | null; mount_point: string; has_password: boolean; helper: boolean;
  last: { at: number; ok: boolean; sent?: number; pending?: number; error?: string } | null;
}

export interface TokenItem {
  id: number; name: string; prefix: string; permissions: string[]; networks: string[];
  expires_at: string | null; last_used_at: string | null; last_used_ip: string | null;
  revoked: boolean; expired: boolean;
}

export interface DiskPartition {
  code: string; name: string; path: string; device: number | null; available: boolean;
  total: number; used: number; free: number; percent: number; level: "warning" | "error" | null;
}
export interface DiskState {
  partitions: DiskPartition[]; warn_percent: number; critical_percent: number;
  autoclean_enabled: boolean; autoclean_percent: number; autoclean_target_percent: number;
  min_keep_days: number;
}

export type RecMode = "all" | "none" | "selected" | "except";
export interface RecPolicy {
  enabled: boolean; internal_mode: RecMode; external_mode: RecMode;
  extensions: { id: number; number: string; name: string; listed: boolean }[];
  trunks: { id: number; name: string; listed: boolean }[];
}

export interface TraceState {
  on: boolean; seconds_left: number; host?: string; until?: string;
}
export interface SipMsg {
  time: string; direction: "in" | "out"; kind: "request" | "response"; bytes: number;
  peer: string; summary: string; text: string; call_id: string;
}

export interface NumberplanStatus {
  builtin_codes: number; loaded: boolean; codes: number; ranges: number; loaded_at: string | null;
  files: { name: string; rows: number; skipped: number; at: string; codes: string }[];
}
export interface NumberCheck { e164: string; kind: string; valid: boolean; reason: string; country: string }
export interface CdrReviewRow {
  time: string; caller: string; callee: string; name: string; answered: boolean; talk: string;
  record: string; flags: string[]; verdict: string; reason: string;
}
export interface CdrReview {
  total: number; skipped: number; counts: Record<string, number>; bad_numbers: number; waves: number;
  top_callers: { caller: string; calls: number }[]; rows: CdrReviewRow[];
}

/** Загрузка файла с ходом передачи (fetch его не показывает): onProgress(отправлено, всего). */
export function uploadWithProgress<T = unknown>(
  url: string, file: Blob, method: string, onProgress: (loaded: number, total: number) => void,
  headers: Record<string, string> = {},
): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open(method, url);
    x.withCredentials = true;
    for (const [k, v] of Object.entries(headers)) x.setRequestHeader(k, v);
    x.upload.onprogress = (e) => { if (e.lengthComputable) onProgress(e.loaded, e.total); };
    x.onerror = () => reject(new ApiError(0, "Нет связи с порталом: передача прервана"));
    x.ontimeout = () => reject(new ApiError(0, "Станция не ответила вовремя"));
    x.onload = () => {
      let data: unknown;
      try { data = JSON.parse(x.responseText); } catch { data = undefined; }
      if (x.status >= 200 && x.status < 300) { resolve(data as T); return; }
      const d = (data as { detail?: unknown } | undefined)?.detail;
      reject(new ApiError(x.status, typeof d === "string" ? d : x.status === 413 ? "Файл слишком большой для станции" : `Ошибка ${x.status}`));
    };
    x.send(file);
  });
}
