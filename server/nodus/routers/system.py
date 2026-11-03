"""Обновление, откат и восстановление из портала (право nodes.manage).

Сами действия выполняет помощник с правами root (deploy/root-helper.sh); здесь — приём и проверка
файлов, запрос действия, показ состояния. См. docs/UPDATE.md.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from nodus import __version__, station
from nodus import apply_service as ap
from nodus import backup_service as bs
from nodus import release as rl
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.paths import app_root
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/system", tags=["system"])
manage = require_permission("nodes.manage")


STAMP_RE = re.compile(r"^[0-9]{8}-[0-9]{6}$")
MIG_RE = re.compile(r"^(\d{4})_")


def release_pub() -> Path:
    return Path(os.environ.get("NODUS_RELEASE_PUB", str(app_root() / "deploy" / "release.pub")))


def current_migration() -> str | None:
    d = app_root() / "migrations" / "versions"
    heads = (
        [m.group(1) for f in d.glob("*.py") if (m := MIG_RE.match(f.name))] if d.is_dir() else []
    )
    return max(heads) if heads else None


def current_build() -> str | None:
    try:
        return (app_root() / "BUILD").read_text().strip() or None
    except OSError:
        return None


def _meta_path(kind: str) -> Path:
    return ap.files_dir() / f"{kind}.meta.json"


def _meta(kind: str) -> dict[str, Any] | None:
    try:
        d = json.loads(_meta_path(kind).read_text())
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _staged(kind: str) -> dict[str, Any] | None:
    ext = {"update": "update.tar.gz", "restore": "restore.tar.gz"}[kind]
    m = _meta(kind)
    if m is None or not (ap.files_dir() / ext).is_file():
        return None
    out = dict(m)
    if kind == "update":
        out["has_signature"] = (ap.files_dir() / "update.sig").is_file()
    return out


def _clear(kind: str) -> None:
    names = {"update": ["update.tar.gz", "update.sig", "update.meta.json"],
             "restore": ["restore.tar.gz", "restore.meta.json"]}[kind]  # fmt: skip
    for n in names:
        (ap.files_dir() / n).unlink(missing_ok=True)


def _guard(fn: Any) -> Any:
    try:
        return fn()
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e


def _ready() -> Path:
    if not ap.helper_installed():
        raise HTTPException(
            503,
            "Служба применения не установлена: обновите станцию установщиком (update.sh) "
            "из консоли один раз, дальше всё делается из портала",
        )
    d = ap.files_dir()
    d.mkdir(mode=0o700, exist_ok=True)
    d.chmod(0o700)  # каталог мог быть создан раньше с другими правами
    return d


async def _receive(request: Request, dest: Path, limit: int) -> int:
    """Принять тело запроса в файл не больше limit байт; частично принятое удаляется."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise HTTPException(413, f"Файл больше допустимых {limit >> 20} МБ")
    tmp = dest.with_name(dest.name + ".part")
    size = 0
    try:
        with tmp.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"Файл больше допустимых {limit >> 20} МБ")
                f.write(chunk)
        if size == 0:
            raise HTTPException(422, "Пустой файл")
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return size


def _limit(ctx: Ctx) -> int:
    return int(get_setting(ctx.db, "update.max_upload_mb")) << 20


@router.get("/info")
def info(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    pub = release_pub()
    sr = _staged("restore")
    if sr is not None:  # состояние узла могло измениться с момента выбора копии
        sr["check"] = station.compare(sr.get("passport"), station.describe(ctx.db))
        sr.pop("passport", None)
    return {
        "version": __version__,
        "build": current_build(),
        "migration": current_migration(),
        "helper": ap.helper_installed(),
        "job": ap.job(),
        "signature_required": rl.key_configured(pub),
        "max_upload_mb": int(get_setting(ctx.db, "update.max_upload_mb")),
        **ap.versions(),
        "staged_update": _staged("update"),
        "staged_restore": sr,
        "kept_update": _kept(),
    }


KEPT_NAME, KEPT_SIG = "kept-update.tar.gz", "kept-update.sig"


def _kept() -> dict[str, Any] | None:
    """Архив последнего установленного обновления: его подают второму узлу пары."""
    f = ap.kept_dir() / KEPT_NAME
    if not f.is_file():
        return None
    try:
        meta = rl.inspect(f)
    except rl.ReleaseError:
        return None
    return {
        "version": meta["version"],
        "build": meta["build"],
        "size": f.stat().st_size,
        "sha256": rl.sha256_of(f),
        "has_signature": (ap.kept_dir() / KEPT_SIG).is_file(),
    }


@router.get("/update/kept/{part}")
def kept_file(part: str, ctx: Ctx = Depends(manage)) -> FileResponse:
    names = {
        "archive": (KEPT_NAME, "NodusPBX.tar.gz"),
        "signature": (KEPT_SIG, "NodusPBX.tar.gz.sig"),
    }
    if part not in names:
        raise HTTPException(404, "Нет такого файла")
    path = ap.kept_dir() / names[part][0]
    if not path.is_file() or path.is_symlink():
        raise HTTPException(404, "Сохранённого архива обновления нет")
    write_audit(ctx.db, "update_kept_downloaded", user_id=ctx.user.id, object_type="system",
                details={"part": part}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return FileResponse(path, filename=names[part][1], media_type="application/octet-stream")


@router.get("/log")
def log(ctx: Ctx = Depends(manage)) -> dict[str, str]:
    return {"log": ap.log_tail()}


# ---- обновление ------------------------------------------------------------------------------


@router.put("/update/archive")
async def upload_update(request: Request, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    d = _ready()
    _clear("update")
    dest = d / "update.tar.gz"
    size = await _receive(request, dest, _limit(ctx))
    try:
        meta = rl.inspect(dest)
    except rl.ReleaseError as e:
        _clear("update")
        raise HTTPException(422, str(e)) from e
    cur = current_migration()
    if meta["migration"] and cur and meta["migration"] < cur:
        _clear("update")
        raise HTTPException(
            422,
            f"Архив старше установленной версии (миграция {meta['migration']} против {cur}): "
            "схема базы новее, обновление сломало бы её. Для возврата назад используйте откат",
        )
    meta.update(
        sha256=rl.sha256_of(dest),
        size=size,
        same_build=bool(meta["build"]) and meta["build"] == current_build(),
    )
    _meta_path("update").write_text(json.dumps(meta))
    write_audit(ctx.db, "update_uploaded", user_id=ctx.user.id, object_type="system",
                details={"version": meta["version"], "build": meta["build"],
                         "sha256": meta["sha256"]},
                ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return _staged("update") or {}


@router.put("/update/signature")
async def upload_signature(request: Request, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    d = _ready()
    if _staged("update") is None:
        raise HTTPException(409, "Сначала загрузите файл обновления")
    await _receive(request, d / "update.sig", 4096)
    return _staged("update") or {}


@router.delete("/update/staged")
def drop_update(ctx: Ctx = Depends(manage)) -> dict[str, str]:
    _clear("update")
    return {"status": "deleted"}


class StartIn(BaseModel):
    sha256: str


@router.post("/update/start", status_code=202)
def start_update(body: StartIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    s = _staged("update")
    if s is None:
        raise HTTPException(409, "Файл обновления не загружен")
    if body.sha256 != s["sha256"]:
        raise HTTPException(
            409, "Контрольная сумма не совпала с загруженным файлом: загрузите заново"
        )
    if rl.key_configured(release_pub()) and not s["has_signature"]:
        raise HTTPException(422, "Нужен файл подписи (.sig) к этому обновлению")
    _guard(lambda: ap.submit("update"))
    write_audit(ctx.db, "update_started", user_id=ctx.user.id, object_type="system",
                details={"version": s["version"], "build": s["build"], "sha256": s["sha256"]},
                ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


# ---- откат -----------------------------------------------------------------------------------


class RollbackIn(BaseModel):
    stamp: str


@router.post("/versions/refresh", status_code=202)
def refresh_versions(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _guard(lambda: ap.submit("list"))
    return ap.job()


@router.post("/rollback", status_code=202)
def rollback(body: RollbackIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if not STAMP_RE.fullmatch(body.stamp):
        raise HTTPException(422, "Неверная метка копии")
    known = {v["stamp"] for v in ap.versions()["versions"] if v.get("complete")}
    if body.stamp not in known:
        raise HTTPException(404, "Такой копии для отката нет (обновите список)")
    _guard(lambda: ap.submit("rollback", stamp=body.stamp))
    write_audit(ctx.db, "rollback_started", user_id=ctx.user.id, object_type="system",
                object_id=body.stamp, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


# ---- восстановление из резервной копии -------------------------------------------------------


class StageIn(BaseModel):
    name: str


def _stage_meta(ctx: Ctx, dest: Path, name: str, size: int) -> dict[str, Any]:
    try:
        m = bs.verify(dest)
    except bs.BackupError as e:
        _clear("restore")
        raise HTTPException(422, f"Копия не прошла проверку: {e}") from e
    meta = {
        "name": name,
        "size": size,
        "version": m.get("version"),
        "migration": m.get("migration"),
        "created_at": m.get("created_at"),
        "has_key": "nodus.env" in m.get("files", {}),
        "passport": m.get("station"),
        "check": station.compare(m.get("station"), station.describe(ctx.db)),
    }
    _meta_path("restore").write_text(json.dumps(meta))
    return meta


@router.post("/restore/stage")
def stage_restore(body: StageIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    d = _ready()
    try:
        src = bs.path_of(ctx.db, body.name)
    except bs.BackupError as e:
        raise HTTPException(404 if "не найдена" in str(e) else 422, str(e)) from e
    _clear("restore")
    dest = d / "restore.tar.gz"
    shutil.copyfile(src, dest)
    return _stage_meta(ctx, dest, body.name, dest.stat().st_size)


@router.put("/restore/archive")
async def upload_restore(request: Request, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    d = _ready()
    _clear("restore")
    dest = d / "restore.tar.gz"
    size = await _receive(request, dest, _limit(ctx))
    return _stage_meta(ctx, dest, "загружена с компьютера", size)


@router.delete("/restore/staged")
def drop_restore(ctx: Ctx = Depends(manage)) -> dict[str, str]:
    _clear("restore")
    return {"status": "deleted"}


class RestoreIn(BaseModel):
    restore_key: bool = False
    keep_station: bool = True  # оставить узлы, сеть, порты SIP и ID станции прежними
    confirm_other: bool = False  # подтверждение: копия с другой станции или другого состава узлов


@router.post("/restore/start", status_code=202)
def start_restore(body: RestoreIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    s = _staged("restore")
    if s is None:
        raise HTTPException(409, "Копия для восстановления не выбрана")
    if body.restore_key and not s.get("has_key"):
        raise HTTPException(422, "В этой копии нет ключа шифрования")
    # проверка делается заново: роль узла и состав пары могли измениться после выбора копии
    chk = station.compare(s.get("passport"), station.describe(ctx.db))
    if chk["blockers"]:
        raise HTTPException(409, chk["blockers"][0])
    foreign = not chk["known"] or not chk["same_station"] or not chk["same_nodes"]
    if foreign and not body.confirm_other:
        raise HTTPException(409, "Копия не совпадает с этой станцией: подтвердите восстановление")
    _guard(
        lambda: ap.submit("restore", restore_key=body.restore_key, keep_station=body.keep_station)
    )
    write_audit(ctx.db, "restore_started", user_id=ctx.user.id, object_type="system",
                details={"source": s["name"], "restore_key": body.restore_key,
                         "keep_station": body.keep_station,
                         "warnings": chk.get("warnings", [])},
                ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()
