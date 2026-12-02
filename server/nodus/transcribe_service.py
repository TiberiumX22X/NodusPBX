"""Расшифровка записей разговоров в текст.

Работает офлайн на станции: пакет vosk и языковая модель (русская, папка внутри архива .zip,
загружается кнопкой в портале). Звук приводится к 16 кГц моно через ffmpeg. Служба берёт новые
записи по одной в фоне, чтобы не мешать звонкам. Поиск по тексту — по подстроке без учёта регистра.
"""

from __future__ import annotations

import io
import json
import logging
import secrets
import shutil
import subprocess  # noqa: S404
import zipfile
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from nodus import clock, events_service
from nodus.models import Cdr, Recording, Setting, Transcript
from nodus.settings_store import get_setting, merge_json

log = logging.getLogger("nodus.transcribe")
MAX_MODEL_BYTES = 300 * 1024 * 1024
FAIL_STREAK = 3  # записей подряд без расшифровки до события
WORKER_ALIVE_SECONDS = 90  # служба отмечается каждые несколько секунд; тишина дольше — не работает
_model_cache: dict[str, Any] = {}
_seen_reload: list[str] = [""]  # метка последнего обработанного запроса перезагрузки


class TranscribeError(Exception):
    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def model_path(db: Session) -> Path:
    return Path(str(get_setting(db, "transcribe.dir"))) / "model"


def _age(iso: Any) -> int | None:
    """Сколько секунд прошло с метки времени; None — метки нет или она испорчена."""
    try:
        at = datetime.fromisoformat(str(iso))
    except ValueError:
        return None
    return max(0, int((clock.utcnow() - at).total_seconds()))


def agi_beat(db: Session) -> None:
    """Отметка «жива» самой фоновой службы (пишет её цикл контроля раз в 30 с)."""
    _put_state(db, agi_beat=clock.utcnow().isoformat())


def agi_seconds(db: Session) -> int | None:
    """Сколько секунд назад фоновая служба отмечалась (None — ни разу)."""
    return _age((get_setting(db, "transcribe.state") or {}).get("agi_beat"))


def _put_state(db: Session, **fields: Any) -> None:
    """Дописать поля в служебное состояние службы расшифровки."""
    merge_json(db, "transcribe.state", **fields)


def has_vosk() -> bool:
    try:
        import vosk  # noqa: F401, PLC0415
    except ImportError:
        return False
    return True


def model_ready(db: Session) -> bool:
    p = model_path(db)
    return (p / "am").is_dir() and (p / "conf").is_dir()


def status(db: Session) -> dict[str, Any]:
    counts = {
        k: n for k, n in db.execute(
            select(Transcript.status, func.count()).group_by(Transcript.status))
    }  # fmt: skip
    state = get_setting(db, "transcribe.state") or {}
    alive = _age(state.get("alive_at"))
    return {
        "enabled": bool(get_setting(db, "transcribe.enabled")),
        "vosk": has_vosk(), "ffmpeg": shutil.which("ffmpeg") is not None,
        "model": model_ready(db), "dir": str(get_setting(db, "transcribe.dir")),
        "done": counts.get("done", 0), "failed": counts.get("failed", 0),
        "queued": counts.get("queued", 0),
        "pending": len(pending(db, 1000)) if model_ready(db) else 0,
        "worker": alive is not None and alive <= WORKER_ALIVE_SECONDS,
        "worker_seconds": alive,
        "model_loaded": state.get("model_loaded"),
        "last": {"at": state.get("last_at"), "ok": state.get("last_ok"),
                 "message": state.get("last_message")},
    }  # fmt: skip


def install_model(db: Session, blob: bytes) -> None:
    """Распаковать архив модели Vosk в папку станции (с защитой от выхода за её пределы)."""
    if not blob or len(blob) > MAX_MODEL_BYTES:
        raise TranscribeError("Файл пустой или больше 300 МБ")
    try:
        zf = zipfile.ZipFile(io.BytesIO(blob))
    except zipfile.BadZipFile as e:
        raise TranscribeError("Нужен архив .zip с моделью Vosk") from e
    base = Path(str(get_setting(db, "transcribe.dir")))
    tmp = base / ".incoming"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    root = tmp.resolve()
    total = 0
    for info in zf.infolist():
        target = (root / info.filename).resolve()
        if root != target and root not in target.parents:
            shutil.rmtree(tmp, ignore_errors=True)
            raise TranscribeError("В архиве недопустимые пути")
        total += info.file_size
        if total > 4 * MAX_MODEL_BYTES:
            shutil.rmtree(tmp, ignore_errors=True)
            raise TranscribeError("Архив слишком большой после распаковки")
    zf.extractall(root)  # noqa: S202 — пути проверены выше
    found = next((p.parent for p in root.rglob("am") if (p.parent / "conf").is_dir()), None)
    if found is None:
        shutil.rmtree(tmp, ignore_errors=True)
        raise TranscribeError("В архиве нет модели Vosk (папки am и conf)")
    dest = base / "model"
    shutil.rmtree(dest, ignore_errors=True)
    shutil.move(str(found), str(dest))
    shutil.rmtree(tmp, ignore_errors=True)
    _model_cache.clear()


def load_model(model_dir: str) -> Any:
    """Загрузить модель Vosk. Заменяется в тестах."""
    import vosk  # noqa: PLC0415

    vosk.SetLogLevel(-1)
    return vosk.Model(model_dir)


def _get_model(model_dir: str, loader: Callable[[str], Any] | None = None) -> Any:
    model = _model_cache.get(model_dir)
    if model is None:
        _model_cache.clear()  # в памяти держим одну модель
        model = _model_cache[model_dir] = (loader or load_model)(model_dir)
    return model


def recognize(path: str, model_dir: str) -> str:
    """Распознать файл целиком. Заменяется в тестах."""
    import vosk  # noqa: PLC0415

    rec = vosk.KaldiRecognizer(_get_model(model_dir), 16000)
    cmd = ["ffmpeg", "-v", "error", "-i", path, "-ar", "16000", "-ac", "1", "-f", "s16le", "-"]
    parts: list[str] = []
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:  # noqa: S603
        stream = proc.stdout or io.BytesIO()
        while chunk := stream.read(8000):
            if rec.AcceptWaveform(chunk):
                parts.append(json.loads(rec.Result()).get("text", ""))
        if proc.wait() != 0:
            raise RuntimeError("ffmpeg не смог прочитать запись")
    parts.append(json.loads(rec.FinalResult()).get("text", ""))
    return " ".join(p for p in parts if p).strip()


def pending(db: Session, limit: int) -> list[Recording]:
    since = clock.utcnow() - timedelta(days=int(get_setting(db, "transcribe.days_back")))
    stmt = (
        select(Recording).join(Cdr, Cdr.id == Recording.cdr_id)
        .outerjoin(Transcript, Transcript.recording_id == Recording.id)
        .where(Transcript.id.is_(None), Recording.deleted_at.is_(None),
               Recording.created_at >= since,
               Cdr.billsec >= int(get_setting(db, "transcribe.min_seconds")))
        .order_by(Recording.id).limit(limit)
    )  # fmt: skip
    return list(db.scalars(stmt))


def _safe_path(db: Session, rec: Recording) -> Path | None:
    base = Path(str(get_setting(db, "recordings.dir"))).resolve()
    p = Path(rec.path).resolve()
    return p if base in p.parents and p.is_file() else None


def _process(
    db: Session,
    row: Transcript,
    rec: Recording,
    recognizer: Callable[[str, str], str] | None,
) -> None:
    """Расшифровать запись в строку `row` и записать итог в состояние службы."""
    cdr = db.get(Cdr, rec.cdr_id)
    row.seconds = cdr.billsec if cdr else 0
    path = _safe_path(db, rec)
    try:
        if path is None:
            raise FileNotFoundError("файл записи не найден на этом узле")
        row.text = (recognizer or recognize)(str(path), str(model_path(db)))
        row.status, row.error = "done", None
        msg = f"Запись {rec.id}: готово ({len(row.text)} знаков)"
        log.info(msg)
        _put_state(db, last_at=clock.utcnow().isoformat(), last_ok=True, last_message=msg,
                   fail_streak=0)  # fmt: skip
        events_service.resolve(db, "transcribe_failing")
    except Exception as e:  # noqa: BLE001 — любая причина фиксируется в строке
        row.status, row.error = "failed", str(e)[:500]
        msg = f"Запись {rec.id}: не удалось: {str(e)[:300]}"
        log.warning("Расшифровка записи %s не удалась: %s", rec.id, e)
        _put_state(db, last_at=clock.utcnow().isoformat(), last_ok=False, last_message=msg)
        if not isinstance(e, FileNotFoundError):  # нет файла — беда записи, а не модели
            _count_failure(db, str(e))


def _count_failure(db: Session, error: str) -> None:
    """Несколько записей подряд не расшифровались — событие с последней причиной."""
    from nodus.support_report import scrub  # noqa: PLC0415 — события уходят во внешние каналы

    error = scrub(error)
    state = get_setting(db, "transcribe.state") or {}
    streak = int(state.get("fail_streak") or 0) + 1
    _put_state(db, fail_streak=streak)
    if streak >= FAIL_STREAK:
        events_service.emit(
            db, "transcribe", "transcribe_failing",
            f"Расшифровка не удаётся: {streak} записей подряд, последняя причина: "
            f"{error.strip().splitlines()[0][:200] if error.strip() else 'не указана'}",
            level="warning", details={"streak": streak},
            recovery_managed=True,
        )  # fmt: skip


def not_ready_reason(db: Session) -> str:
    """Почему включённая расшифровка работать не будет; пусто — всё готово или она выключена."""
    if not get_setting(db, "transcribe.enabled"):
        return ""
    if not has_vosk():
        return "не установлен модуль распознавания речи (vosk)"
    if shutil.which("ffmpeg") is None:
        return "на станции нет ffmpeg"
    if not model_ready(db):
        return "не загружена языковая модель"
    return ""


def run_once(db: Session, recognizer: Callable[[str, str], str] | None = None) -> int:
    """Расшифровать одну запись. Сначала те, что поставлены вручную (работают и при выключенном
    автоматическом режиме), затем ожидающие новые. 0 — делать нечего, 1 — запись обработана."""
    if not model_ready(db):
        return 0
    manual = db.execute(
        select(Transcript, Recording).join(Recording, Recording.id == Transcript.recording_id)
        .where(Transcript.status == "queued").order_by(Transcript.id).limit(1)
    ).first()  # fmt: skip
    if manual is not None:
        _process(db, manual[0], manual[1], recognizer)
        db.commit()
        return 1
    if not get_setting(db, "transcribe.enabled"):
        return 0
    todo = pending(db, 1)
    if not todo:
        return 0
    row = Transcript(recording_id=todo[0].id)
    db.add(row)
    _process(db, row, todo[0], recognizer)
    db.commit()
    return 1


def do_reload(db: Session, loader: Callable[[str], Any] | None = None) -> bool:
    """Сбросить модель из памяти и загрузить заново: так проверяется, что она рабочая."""
    _model_cache.clear()
    now = clock.utcnow().isoformat()
    if not has_vosk():
        msg, ok = "Модуль распознавания речи (vosk) не установлен", False
    elif not model_ready(db):
        msg, ok = "Языковая модель не загружена", False
    else:
        try:
            _get_model(str(model_path(db)), loader)
            msg, ok = "Модель перезагружена и работает", True
        except Exception as e:  # noqa: BLE001 — причина показывается в портале
            msg, ok = f"Модель не загрузилась: {str(e)[:300]}", False
    (log.info if ok else log.warning)("Перезагрузка модели расшифровки: %s", msg)
    _put_state(db, last_at=now, last_ok=ok, last_message=msg, model_loaded=ok)
    if ok:
        events_service.resolve(db, "transcribe_model")
    elif msg.startswith("Модель не загрузилась"):  # остальное — не готова установка (см. health)
        events_service.emit(db, "transcribe", "transcribe_model", msg, level="warning",
                            recovery_managed=True)
    return ok


def tick(
    db: Session,
    recognizer: Callable[[str, str], str] | None = None,
    loader: Callable[[str], Any] | None = None,
) -> int:
    """Один шаг фоновой службы: отметка «жива», запрос перезагрузки, одна запись."""
    asked = str(get_setting(db, "transcribe.reload_at") or "")
    if asked != _seen_reload[0]:
        _seen_reload[0] = asked
        if asked:
            do_reload(db, loader)
    state = get_setting(db, "transcribe.state") or {}
    age = _age(state.get("alive_at"))
    if age is None or age >= 20:
        _put_state(db, alive_at=clock.utcnow().isoformat())
    db.commit()
    return run_once(db, recognizer)


def request_reload(db: Session) -> None:
    row = db.scalar(select(Setting).where(Setting.key == "transcribe.reload_at"))
    if row is not None:
        row.value = f"{clock.utcnow().isoformat()}#{secrets.token_hex(4)}"  # каждый запрос уникален


def set_enabled(db: Session, enabled: bool) -> None:
    row = db.scalar(select(Setting).where(Setting.key == "transcribe.enabled"))
    if row is not None:
        row.value = enabled


def enqueue(db: Session, recording_id: int) -> str:
    """Поставить запись на расшифровку вручную (или заново, если уже была)."""
    rec = db.get(Recording, recording_id)
    if rec is None or rec.deleted_at is not None:
        raise TranscribeError("Записи нет", 404)
    row = db.scalar(select(Transcript).where(Transcript.recording_id == recording_id))
    if row is None:
        db.add(Transcript(recording_id=recording_id, status="queued"))
    elif row.status != "queued":
        row.status, row.text, row.error = "queued", "", None
    return "queued"


def search(db: Session, q: str, limit: int, offset: int) -> tuple[int, list[dict[str, Any]]]:
    stmt = (
        select(Transcript, Recording, Cdr).join(Recording, Recording.id == Transcript.recording_id)
        .join(Cdr, Cdr.id == Recording.cdr_id).where(Recording.deleted_at.is_(None))
    )  # fmt: skip
    q = q.strip()
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(Transcript.text.ilike(like, escape="\\"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(Transcript.id.desc()).limit(limit).offset(offset)).all()
    return total, [
        {"recording_id": r.id, "cdr_id": c.id, "started_at": c.started_at.isoformat(),
         "caller": c.caller, "callee": c.callee, "billsec": c.billsec,
         "status": t.status, "text": t.text, "error": t.error}
        for t, r, c in rows
    ]  # fmt: skip


def retry(db: Session, recording_id: int) -> bool:
    """Расшифровать ещё раз ту запись, у которой уже есть строка расшифровки."""
    if db.scalar(select(Transcript.id).where(Transcript.recording_id == recording_id)) is None:
        return False
    enqueue(db, recording_id)
    return True


def purge_model_dir(db: Session) -> None:
    shutil.rmtree(model_path(db), ignore_errors=True)
    _model_cache.clear()
