// Команды управления телефоном из портала (совпадают с POST /api/devices/command).
export interface PhoneCommand {
  id: string; label: string; title: string; danger?: boolean; confirm?: string; bulk: boolean;
}

export const PHONE_COMMANDS: PhoneCommand[] = [
  { id: "sync", label: "Обновить настройку", bulk: true,
    confirm: "Обновить настройку выбранных телефонов? Некоторые модели, в том числе Fanvil J6, перезагружаются при применении и могут прервать разговор.",
    title: "Запросить настройку через SIP NOTIFY check-sync; телефон может перезагрузиться" },
  { id: "endcall", label: "Завершить вызов", bulk: true,
    confirm: "Завершить текущий вызов на выбранных телефонах?",
    title: "Положить трубку на аппарате: текущий разговор будет завершён" },
  { id: "dnd", label: "Не беспокоить: переключить", bulk: true,
    title: "Включить или выключить режим «Не беспокоить» на аппарате (как нажатие клавиши DND)" },
  { id: "lock", label: "Заблокировать клавиатуру", bulk: true,
    title: "Заблокировать клавиатуру телефона, как кнопкой блокировки" },
  { id: "unlock", label: "Разблокировать клавиатуру", bulk: true,
    title: "Снять блокировку клавиатуры телефона" },
  { id: "status", label: "Показать линии", bulk: false,
    title: "Спросить у телефона состояние линий и собеседника" },
  { id: "reset", label: "Сброс до заводских", bulk: false, danger: true,
    confirm: "Сбросить телефон до заводских настроек? Он потеряет всю свою настройку и заново возьмёт её со станции.",
    title: "Вернуть телефон к заводским настройкам; нужен пароль администратора модели" },
];

export const COMMAND_LABEL = Object.fromEntries(PHONE_COMMANDS.map((c) => [c.id, c.label]));
COMMAND_LABEL.dial = "Позвонить с аппарата";
COMMAND_LABEL.reboot = "Перезагрузить";
