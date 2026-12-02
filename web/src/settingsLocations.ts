export const settingsLocations = [
  {id:'login',title:'Вход в портал',owner:'Пользователи и доступ',href:'#/users?tab=login',permission:'settings.edit'},
  {id:'phones',title:'Автонастройка телефонов',owner:'Телефоны',href:'#/devices?settings=phones',permission:'devices.edit'},
  {id:'page',title:'Оповещение',owner:'Оповещение',href:'#/paging?settings=page',permission:'paging.send'},
  {id:'rec',title:'Записи и хранение',owner:'Записи разговоров',href:'#/recordings?settings=rec',permission:'recordings.listen'},
  {id:'vm',title:'Голосовая почта',owner:'Голосовая почта',href:'#/voicemail?settings=vm',permission:'voicemail.listen'},
  {id:'queues',title:'Очереди и SLA',owner:'Очереди и SLA',href:'#/queuereports?settings=queues',permission:'reports.view'},
  {id:'quality',title:'Качество связи',owner:'Качество связи',href:'#/quality?settings=quality',permission:'reports.view'},
  {id:'events',title:'Контроль и уведомления',owner:'События',href:'#/events?settings=events',permission:'settings.edit'},
];
