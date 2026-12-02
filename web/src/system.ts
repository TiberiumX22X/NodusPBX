// Состояние обновления/восстановления: общий опрос для экранов «Обслуживание» и «Копии».
import { onBeforeUnmount, ref } from "vue";
import { api } from "./api";

export interface JobStep { percent: number; stage: string }
export interface Job { state: string; action: string | null; at: string | null; message: string | null; progress?: JobStep | null }
export interface Kept { version: string | null; build: string | null; size: number; sha256: string; has_signature: boolean }
export interface Staged {
  version: string | null; build: string | null; migration: string | null; sha256: string; size: number;
  has_signature?: boolean; same_build?: boolean;
}
export interface StagedRestore {
  name: string; size: number; version: string | null; migration: string | null;
  created_at: string | null; has_key: boolean; check: RestoreCheck;
}
export interface RestoreCheck {
  known: boolean; same_station: boolean | null; same_nodes: boolean | null; same_network: boolean | null;
  blockers: string[]; warnings: string[];
  copy: { source_node: string | null; source_role: string | null; nodes: { name: string; address: string }[] } | null;
}
export interface SysInfo {
  version: string; build: string | null; migration: string | null; helper: boolean; job: Job;
  signature_required: boolean; max_upload_mb: number;
  versions: { stamp: string; version: string | null; build: string | null; complete: boolean }[];
  history: string[]; staged_update: Staged | null; kept_update: Kept | null; staged_restore: StagedRestore | null;
}

export const ACTION_TITLES: Record<string, string> = {
  "vip-save": "Сохранение параметров общего IP", "vip-activate": "Включение общего IP",
  "vip-deactivate": "Выключение общего IP", "vip-confirm": "Подтверждение общего IP", "vip-revert": "Откат общего IP",
  update: "Обновление", rollback: "Откат", restore: "Восстановление из копии",
  "apply-network": "Применение сети", list: "Обновление списка версий",
  "tls-apply": "Применение сертификата и HTTPS", "service-restart": "Перезапуск службы", reboot: "Перезагрузка сервера", "os-network": "Смена сетевых настроек", "os-system": "Имя, пояс и время ОС", "os-confirm": "Подтверждение сети", "os-revert": "Откат сетевых настроек", "archive-mount": "Подключение хранилища архива", "archive-unmount": "Отключение хранилища архива",
  "ha-create": "Настройка пары узлов", "ha-join": "Подключение резервного узла",
  "ha-start": "Включение общего адреса", "ha-switchover": "Плановое переключение",
  "ha-follow": "Переход в резерв за новым главным", "ha-rejoin": "Возврат узла в резерв",
  "cores-on": "Включение сбора дампов Asterisk", "cores-off": "Выключение сбора дампов Asterisk",
  "ast-build": "Сборка новой версии Asterisk", "ast-drop": "Удаление версии Asterisk", "ast-switch": "Включение версии Asterisk", "ast-confirm": "Подтверждение версии Asterisk", "ast-revert": "Откат версии Asterisk", "ast-prepare": "Подготовка версии Asterisk", "peer-ast": "Команда соседнему узлу",
};

export function useSystem() {
  const info = ref<SysInfo | null>(null);
  const offline = ref(false); // портал перезапускается во время обновления
  const error = ref("");
  let timer: number | undefined;
  let alive = true;

  async function load() {
    window.clearTimeout(timer);
    try {
      info.value = await api<SysInfo>("GET", "/api/system/info");
      offline.value = false;
      error.value = "";
    } catch (e) {
      const status = (e as { status?: number }).status;
      if (status === undefined || status >= 502) offline.value = true;
      else error.value = (e as Error).message;
    }
    // пока идёт операция или портал недоступен, спрашиваем чаще
    if (alive && (offline.value || info.value?.job.state === "running")) timer = window.setTimeout(load, 3000);
  }
  onBeforeUnmount(() => { alive = false; window.clearTimeout(timer); });
  return { info, offline, error, load };
}
