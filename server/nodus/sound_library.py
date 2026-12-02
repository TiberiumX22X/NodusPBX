"""Каталог и назначения сообщений: только явные поддерживаемые события."""

from pathlib import Path

from sqlalchemy.orm import Session

from nodus import sound_pack as sp
from nodus.settings_store import get_setting

CONF = {
    "join": ("Вход участника", "confbridge-join"),
    "leave": ("Выход участника", "confbridge-leave"),
    "has_joined": ("Участник присоединился (фрагмент)", "conf-hasjoin"),
    "has_left": ("Участник вышел (фрагмент)", "conf-hasleft"),
    "kicked": ("Участник исключён", "conf-kicked"),
    "muted": ("Микрофон выключен", "conf-muted"),
    "unmuted": ("Микрофон включён", "conf-unmuted"),
    "only_person": ("Единственный участник", "conf-onlyperson"),
    "only_one": ("В комнате ещё один участник", "conf-onlyone"),
    "there_are": ("Количество участников: начало фразы", "conf-thereare"),
    "other_in_party": ("Количество участников: конец фразы", "conf-otherinparty"),
    "place_into_conference": ("Подключение после ожидания", "conf-placeintoconf"),
    "wait_for_leader": ("Ожидание ведущего", "conf-waitforleader"),
    "leader_has_left": ("Ведущий покинул комнату", "conf-leaderhasleft"),
    "locked": ("Комната закрыта", "conf-locked"),
    "locked_now": ("Комната заблокирована оператором", "conf-lockednow"),
    "unlocked_now": ("Комната разблокирована", "conf-unlockednow"),
    "error_menu": ("Неверная команда меню", "conf-errormenu"),
    "participants_muted": ("Микрофоны участников выключены", "conf-now-muted"),
    "participants_unmuted": ("Микрофоны участников включены", "conf-now-unmuted"),
}
QUEUE = {
    "youarenext": ("Вы следующий", "queue-youarenext"),
    "thereare": ("Позиция в очереди: начало фразы", "queue-thereare"),
    "callswaiting": ("Позиция в очереди: конец фразы", "queue-callswaiting"),
    "holdtime": ("Предполагаемое ожидание", "queue-holdtime"),
    "minutes": ("Минуты (фрагмент)", "queue-minutes"),
    "minute": ("Минута (фрагмент)", "queue-minute"),
    "seconds": ("Секунды (фрагмент)", "queue-seconds"),
    "thankyou": ("Благодарность за ожидание", "queue-thankyou"),
    "periodic": ("Периодическое сообщение в очереди", ""),
    "callerannounce": ("Сообщение перед соединением", ""),
}
CALLS = {
    "invalid_number": "Неверный номер",
    "busy": "Номер занят",
    "error": "Ошибка набора",
    "no_answer": "Нет ответа",
    "unavailable": "Абонент недоступен",
    "forbidden": "Запрещено правами",
    "no_route": "Нет исходящего маршрута",
    "conf_pin": "Конференция: запрос PIN",
    "conf_invalid_pin": "Конференция: неверный PIN",
    "vm_greeting": "Голосовая почта: общее приветствие",
    "vm_beep": "Голосовая почта: сигнал записи",
    "queue_timeout": "Очередь: окончание времени ожидания",
    "queue_welcome": "Очередь: приветствие перед ожиданием",
}


def events():
    out = [
        {
            "key": k,
            "label": v,
            "category": "Звонки"
            if k
            in (
                "invalid_number",
                "busy",
                "error",
                "no_answer",
                "unavailable",
                "forbidden",
                "no_route",
            )
            else "Конференции"
            if k.startswith("conf_")
            else "Голосовая почта"
            if k.startswith("vm_")
            else "Очереди",
            "default": {"conf_pin": "agent-pass", "conf_invalid_pin": "", "vm_beep": "beep"}.get(
                k, ""
            ),
            "optional": False,
        }
        for k, v in CALLS.items()
    ]
    for prefix, group, category in [("conf", CONF, "Конференции"), ("queue", QUEUE, "Очереди")]:
        out += [
            {
                "key": prefix + "." + k,
                "label": v[0],
                "default": v[1],
                "category": category,
                "optional": True,
            }
            for k, v in group.items()
        ]
    return out


def choices(db: Session):
    return dict(get_setting(db, "sounds.assignments") or {})


def selected(db: Session, key: str, assignments=None) -> str | None:
    """None — штатное поведение; пусто — отсутствующий выбранный файл."""
    value = (choices(db) if assignments is None else assignments).get(key, "")
    if not value:
        return None
    if value == "silent":
        return "silence/1"
    if value.startswith("pack:"):
        return sp.resolve(db, value[5:])[0]
    if value.startswith("own:"):
        from nodus.media_service import sound_base

        return sound_base(db, int(value[4:]))
    return ""


def category(name):
    for prefixes, label in [
        (("conf", "meetme"), "Конференции"),
        (("queue", "agent"), "Очереди"),
        (("vm-", "voicemail"), "Голосовая почта"),
        (("digits/", "letters/", "phonetic/"), "Цифры и буквы"),
    ]:
        if name.startswith(prefixes):
            return label
    return "Другие"


def descriptions(root):
    import re

    result = {}
    budget = 1_000_000
    for path in sorted(root.rglob("*.txt")):
        if budget <= 0:
            break
        if root.resolve() not in path.resolve().parents:
            continue
        if not path.is_file() or path.stat().st_size > 250_000:
            continue
        text = path.read_bytes()[:budget].decode("utf-8-sig", errors="replace")
        budget -= len(text.encode("utf-8"))
        for line in text.splitlines():
            match = re.match(r"^([A-Za-z0-9_./-]+)\s*:\s*(.+)$", line)
            if match:
                name, value = match.groups()
                if name.endswith(sp.AUDIO_EXT):
                    name = name.rsplit(".", 1)[0]
                result[name] = value[:1000]
    return result


def catalog(db: Session):
    from sqlalchemy import select

    from nodus.models import SoundFile

    assigned = choices(db)
    from nodus import media_service as ms

    for key in ms.MESSAGES:
        if key not in assigned:
            own, pack = ms.messages(db)[key], ms.message_packs(db)[key]
            assigned[key] = f"own:{own}" if own else "pack:" + pack if pack else ""
    labels = {e["key"]: e["label"] for e in events()}
    # Текст неизвестного файла не выдумывается; известные имена обозначают назначение.
    known = {v[1]: v[0] for v in [*CONF.values(), *QUEUE.values()] if v[1]}
    out = []
    root = sp.pack_dir(db)
    transcripts = descriptions(root)
    for name in sp.names(db):
        out.append(
            {
                "value": "pack:" + name,
                "name": name,
                "description": transcripts.get(name, known.get(name, "Описание не задано")),
                "category": category(name),
                "source": "Пакет Asterisk",
                "formats": [
                    ext[1:] for ext in sp.AUDIO_EXT if Path(str(root / name) + ext).is_file()
                ],
                "used_by": [
                    labels[k] for k, v in assigned.items() if v == "pack:" + name and k in labels
                ],
            }
        )
    for sound in db.scalars(select(SoundFile).order_by(SoundFile.name)):
        out.append(
            {
                "value": f"own:{sound.id}",
                "name": sound.name,
                "description": "Собственная запись",
                "category": "Мои файлы",
                "source": "Мои файлы",
                "formats": ["wav"],
                "used_by": [
                    labels[k] for k, v in assigned.items() if v == f"own:{sound.id}" and k in labels
                ],
            }
        )
    return out
