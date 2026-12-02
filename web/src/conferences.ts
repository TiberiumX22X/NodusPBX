export interface ConferenceMember { id: number; number: string; name: string; start_muted?: boolean }
export interface ConferenceTemplate { id: number; name: string; room_id: number | null; member_ids: number[]; muted_member_ids?: number[] }
export interface ConferenceSchedule {
  id: number; template_id: number; next_run_at: string; timezone: string;
  recurrence: string; enabled: boolean; last_note: string;
}
export interface ConferenceCall {
  id: number; caller: string; callee: string; started_at: string; answered_at: string | null;
  ended_at: string | null; disposition: string; billsec: number; reason: string | null; recording_id: number | null;
}
export interface ConferenceRun {
  id: number; room_id: number | null; room_number: string; room_name: string; title: string;
  source: string; started_at: string; state: string; note: string; calls: ConferenceCall[];
}
export const repeatNames: Record<string, string> = { once: 'Однократно', daily: 'Ежедневно', weekly: 'Еженедельно' };
export const sourceNames: Record<string, string> = { phone: 'Вход с телефона', group: 'Группа', manual: 'Приглашение', template: 'Шаблон', schedule: 'По расписанию', retry: 'Повторный вызов' };
export const stateNames: Record<string, string> = { starting: 'Результат запуска не подтверждён', sent: 'Приглашения отправлены', failed: 'Ошибка запуска', missed: 'Запуск пропущен' };
export const callNames: Record<string, string> = { in_progress: 'В процессе', answered: 'Участвовал', no_answer: 'Не ответил', busy: 'Занято', failed: 'Не удалось', rejected: 'Отклонён / отменён' };
