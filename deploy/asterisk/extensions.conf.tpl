; Диалплан NodusPBX. Вся логика маршрутизации живёт в службе NodusPBX (AGI), здесь только исполнение.
[general]
static=yes
writeprotect=yes

[from-internal]
; Подсказки BLF (по строке на добавочный) ведёт служба NodusPBX
#include nodus_hints.conf
exten => _[0-9*#+].,1,NoOp(NodusPBX внутренний ${CALLERID(num)} -> ${EXTEN})
 same => n,AGI(agi://127.0.0.1:@AGI_PORT@/internal,${CALLERID(num)},${EXTEN},${UNIQUEID},${BLINDTRANSFER})
 same => n,ExecIf($["${NODUS_CID_NUM}"!=""]?Set(CALLERID(num)=${NODUS_CID_NUM}))
 same => n,ExecIf($["${NODUS_CID_NUM}"!=""]?Set(CALLERID(name)=${NODUS_CID_NAME}))
 same => n,Goto(nodus-run,s,1)
exten => h,1,Gosub(nodus-end,s,1)

[from-trunk]
exten => _.,1,NoOp(NodusPBX входящий ${NODUS_TRUNK}: ${CALLERID(num)} -> ${EXTEN})
 same => n,AGI(agi://127.0.0.1:@AGI_PORT@/incoming,${NODUS_TRUNK},${CALLERID(num)},${EXTEN},${UNIQUEID})
 same => n,GotoIf($["${NODUS_MARK}"="1"]?mark:run)
 same => n(mark),Set(CALLERID(name)=[Подозрительный] ${CALLERID(name)})
 same => n(run),Goto(nodus-run,s,1)
exten => h,1,Gosub(nodus-end,s,1)

[nodus-run]
exten => s,1,Set(I=1)
 same => n,ExecIf($["${NODUS_LANG}"!=""]?Set(CHANNEL(language)=${NODUS_LANG}))
 same => n,ExecIf($["${NODUS_MAXDUR}"!="0"&"${NODUS_MAXDUR}"!=""]?Set(TIMEOUT(absolute)=${NODUS_MAXDUR}))
 same => n,GotoIf($["${NODUS_ACTION}"="conference"]?conf,1)
 same => n,GotoIf($["${NODUS_ACTION}"="ivr"]?ivr,1)
 same => n,GotoIf($["${NODUS_ACTION}"="queue"]?go)
 same => n,GotoIf($["${NODUS_ACTION}"!="dial"]?rej,1)
 same => n(go),NoOp()
 same => n,GotoIf($["${NODUS_REC}"=""]?run)
 same => n,MixMonitor(${NODUS_REC},b)
 same => n(run),GotoIf($["${NODUS_ACTION}"!="queue"]?loop)
 same => n,Answer()
 same => n,Queue(${NODUS_QUEUE},tT,,,${NODUS_QWAIT})
 same => n,GotoIf($["${QUEUESTATUS}"="CONTINUE"]?done,1)
 same => n(loop),GotoIf($[${I}>${NODUS_STEPS}]?nobody,1)
 same => n,GotoIf($["${NODUS_W${I}}"=""]?dial)
 same => n,GotoIf($["${NODUS_W${I}}"="+"]?cont)
 same => n,GotoIf(${REGEX("^(${NODUS_W${I}})$" "${DIALSTATUS}")}?dial:skip)
 same => n(cont),GotoIf($["${NODUS_RAN}"="$[${I}-1]"]?dial)
 same => n(skip),Set(I=$[${I}+1])
 same => n,Goto(s,loop)
 same => n(dial),Set(NODUS_RAN=${I})
 same => n,Dial(${NODUS_T${I}},${NODUS_TO${I}},U(nodus-answer^s^1(${NODUS_CDR})))
 same => n,GotoIf($["${DIALSTATUS}"="ANSWER"]?done,1)
 same => n,Set(I=$[${I}+1])
 same => n,Goto(s,loop)
exten => ivr,1,Goto(nodus-ivr,s,1)
exten => done,1,Hangup()
exten => nobody,1,GotoIf($["${NODUS_VM}"!=""&"${DIALSTATUS}"!="CANCEL"]?vm,1)
 same => n,GotoIf($["${DIALSTATUS}"="BUSY"&"${NODUS_MSG_BUSY}"!=""]?busy,1)
 same => n,Hangup()
; Голосовая почта: приветствие, сигнал, запись до тишины или предела; письмо и учёт — после отбоя.
exten => vm,1,Answer()
 same => n,Wait(0.5)
 same => n,Set(NODUS_VM_REC=1)
 same => n,GotoIf($["${NODUS_VM_GREET}"=""]?beep)
 same => n,Playback(${NODUS_VM_GREET})
 same => n(beep),Playback(beep)
 same => n,Record(${NODUS_VM_FILE}.wav,3,${NODUS_VM_MAX},k)
 same => n,Hangup()
exten => busy,1,Progress()
 same => n,Playback(${NODUS_MSG_BUSY},noanswer)
 same => n,Hangup(17)
exten => rej,1,GotoIf($["${NODUS_MSG}"=""]?hang,1)
 same => n,Progress()
 same => n,Playback(${NODUS_MSG},noanswer)
 same => n,Hangup(${NODUS_CAUSE})
exten => hang,1,Hangup(${NODUS_CAUSE})
exten => conf,1,Answer()
 same => n,Set(NODUS_TRIES=0)
 same => n,GotoIf($["${NODUS_PIN}${NODUS_MODPIN}"=""]?confgo,1)
 same => n(ask),Read(NODUS_ENTERED,agent-pass,16,,1,10)
 same => n,GotoIf($["${NODUS_MODPIN}"!=""&"${NODUS_ENTERED}"="${NODUS_MODPIN}"]?mod)
 same => n,GotoIf($["${NODUS_PIN}"!=""&"${NODUS_ENTERED}"="${NODUS_PIN}"]?confgo,1)
 same => n,GotoIf($["${NODUS_PIN}"=""&"${NODUS_ENTERED}"=""]?confgo,1)
 same => n,Set(NODUS_TRIES=$[${NODUS_TRIES}+1])
 same => n,GotoIf($[${NODUS_TRIES}<3]?ask)
 same => n,Hangup()
 same => n(mod),Set(NODUS_PROFILE=moderator_user)
 same => n,Goto(confgo,1)
; Вход в комнату (и для тех, кого вызвала кнопка «Позвонить группе»: переменные задаёт портал).
exten => confgo,1,Answer()
 same => n,Set(CONFBRIDGE(bridge,template)=default_bridge)
 same => n,GotoIf($[${NODUS_MAX}>0]?lim:rec)
 same => n(lim),Set(CONFBRIDGE(bridge,max_members)=${NODUS_MAX})
 same => n(rec),GotoIf($["${NODUS_REC}"=""]?join)
 same => n,Set(CONFBRIDGE(bridge,record_conference)=yes)
 same => n,Set(CONFBRIDGE(bridge,record_file)=${NODUS_REC})
 same => n,Set(CONFBRIDGE(bridge,record_file_timestamp)=no)
; пустое имя профиля комнаты: Asterisk берёт настройки, заданные выше через CONFBRIDGE()
 same => n(join),Set(NODUS_JOINED=1)
 same => n,ConfBridge(${NODUS_ROOM},,${IF($["${NODUS_PROFILE}"=""]?default_user:${NODUS_PROFILE})})
 same => n,Hangup()
exten => h,1,Gosub(nodus-end,s,1)

; Голосовое меню: приветствие и набор цифр; что делать с нажатием, решает служба NodusPBX.
[nodus-ivr]
exten => s,1,Answer()
 same => n,Set(NODUS_TRY=0)
 same => n(again),Read(NODUS_DIGITS,${NODUS_IVR_SOUND},${NODUS_IVR_LEN},,1,${NODUS_IVR_WAIT})
 same => n,AGI(agi://127.0.0.1:@AGI_PORT@/ivr,${NODUS_IVR},${NODUS_DIGITS},${NODUS_TRY})
 same => n,GotoIf($["${NODUS_ACTION}"="ivr_retry"]?again)
 same => n,Goto(nodus-run,s,1)
exten => h,1,Gosub(nodus-end,s,1)

; Ответ вызываемого: отмечает ответ в журнале и отправляет событие call.answered (webhook).
[nodus-answer]
exten => s,1,AGI(agi://127.0.0.1:@AGI_PORT@/ringanswer,${ARG1},${CHANNEL(endpoint)})
 same => n,Return()

; Оповещение: вызов на телефон создаёт NodusPBX через AMI, здесь только проигрывание сообщения.
[nodus-page]
exten => s,1,Answer()
 same => n,Wait(0.5)
 same => n,Playback(${NODUS_SOUND})
 same => n,Hangup()

; Итоги вызова: учёт для антифрода и «последний ответивший» для групп.
[nodus-end]
exten => s,1,AGI(agi://127.0.0.1:@AGI_PORT@/hangup,${NODUS_ATTEMPT},${CDR(billsec)},${NODUS_CDR},${CDR(duration)},${DIALSTATUS},${IF($["${DIALEDPEERNAME}"!=""]?${DIALEDPEERNAME}:${CDR(dstchannel)})},${NODUS_REC},${NODUS_JOINED},${RTPAUDIOQOS})
 same => n,GotoIf($["${NODUS_GROUP}"=""]?vmchk)
 same => n,GotoIf($["${DIALSTATUS}"!="ANSWER"]?vmchk)
 same => n,AGI(agi://127.0.0.1:@AGI_PORT@/answered,${NODUS_GROUP},${DIALEDPEERNAME})
 same => n(vmchk),GotoIf($["${NODUS_VM_REC}"!="1"]?end)
 same => n,AGI(agi://127.0.0.1:@AGI_PORT@/voicemail,${NODUS_VM},${NODUS_VM_FILE}.wav,${CALLERID(num)},${CALLERID(name)})
 same => n(end),Return()

; Самопроверка после смены версии Asterisk: пробный вызов проходит «диалплан → AGI → база» и никому не звонит.
[nodus-selftest]
exten => s,1,AGI(agi://127.0.0.1:@AGI_PORT@/selftest)
 same => n,ExecIf($["${NODUS_SELFTEST}"="ok"]?Set(DB(nodus/selftest)=${EPOCH}:ok))
 same => n,Hangup()
