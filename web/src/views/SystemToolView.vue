<template>
  <header class="head"><div><h1>{{ tool.title }}</h1><p class="muted">{{ tool.description }}</p></div></header>
  <component :is="tool.component" />
</template>
<script setup lang="ts">
import {computed} from 'vue';
import AuditTab from './AuditTab.vue';
import CertsTab from './CertsTab.vue';
import UpdateTab from './UpdateTab.vue';
import OsTab from './OsTab.vue';
import ConfigTab from './ConfigTab.vue';
const props=defineProps<{kind:'audit'|'certs'|'update'|'os'|'config'}>();
const tools={
  audit:{title:'Журнал действий',description:'Кто и когда изменял настройки станции',component:AuditTab},
  certs:{title:'Сертификаты HTTPS',description:'Сертификат портала и HTTPS. Автонастройка телефонов остаётся по HTTP.',component:CertsTab},
  update:{title:'Обновление станции',description:'Загрузка пакета, состояние установки и откат',component:UpdateTab},
  os:{title:'Сеть и время',description:'Сетевая карта ОС, имя узла, часовой пояс и синхронизация времени',component:OsTab},
  config:{title:'Перенос настроек',description:'Экспорт и импорт конфигурации. Этот файл не заменяет резервную копию: пользователи, звуки и записи в него не входят.',component:ConfigTab},
};
const tool=computed(()=>tools[props.kind]);
</script>
