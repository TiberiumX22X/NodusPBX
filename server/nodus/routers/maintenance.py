"""Обслуживание: системные журналы и трассировка SIP (право nodes.manage)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field

from nodus import apply_service as ap
from nodus import asterisk_versions as av
from nodus import clock, cores_service, support_report, syslog_service
from nodus import maintenance_service as ms
from nodus import peer_channel as pc
from nodus import release as rl
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.routers.system import _ready, _receive
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/maintenance", tags=["maintenance"])
manage = require_permission("nodes.manage")
settings_edit = require_permission("settings.edit")


def _guard(fn: Any, *args: Any, **kw: Any) -> Any:
    try:
        return fn(*args, **kw)
    except ms.MaintError as e:
        raise HTTPException(e.status, str(e)) from e


def _audit(ctx: Ctx, action: str, details: dict[str, Any]) -> None:
    write_audit(ctx.db, action, user_id=ctx.user.id, object_type="maintenance", object_id=None,
                details=details, ip=ctx.ip)  # fmt: skip


@router.get("/log")
def log(
    source: str = "asterisk",
    lines: int = Query(200, ge=1, le=ms.MAX_LINES),
    contains: str = Query("", max_length=200),
    level: str = "",
    ctx: Ctx = Depends(manage),
) -> dict[str, Any]:
    rows = _guard(ms.read_log, ctx.db, source, lines=lines, contains=contains, level=level)
    return {"source": source, "lines": rows}


@router.get("/trace")
def trace(
    contains: str = Query("", max_length=200),
    limit: int = Query(300, ge=1, le=1000),
    ctx: Ctx = Depends(manage),
) -> dict[str, Any]:
    state = ms.trace_state(ctx.db)
    if state["on"] and ms.check_expiry(ctx.db):  # время вышло, а служба ещё не успела
        ctx.db.commit()
        state = ms.trace_state(ctx.db)
    return {"state": state, "messages": _guard(ms.trace_messages, ctx.db, contains=contains,
                                               limit=limit)}  # fmt: skip


class StartIn(BaseModel):
    minutes: int = 10
    host: str = ""


@router.post("/trace/start")
def start(body: StartIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    state = _guard(ms.start_trace, ctx.db, body.minutes, body.host)
    _audit(ctx, "sip_trace_started", {"minutes": body.minutes, "host": body.host})
    ctx.db.commit()
    return state


@router.post("/trace/stop")
def stop(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    state = _guard(ms.stop_trace, ctx.db)
    _audit(ctx, "sip_trace_stopped", {})
    ctx.db.commit()
    return state


@router.get("/trace/download", response_class=PlainTextResponse)
def download(
    contains: str = Query("", max_length=200), ctx: Ctx = Depends(manage)
) -> PlainTextResponse:
    msgs = _guard(ms.trace_messages, ctx.db, contains=contains, limit=1000)
    _audit(ctx, "sip_trace_downloaded", {"messages": len(msgs)})
    ctx.db.commit()
    return PlainTextResponse(
        ms.trace_as_text(msgs),
        headers={"Content-Disposition": 'attachment; filename="sip-trace.txt"'},
    )


@router.get("/cores")
def cores(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Сбор дампов падений Asterisk: включён ли, есть ли gdb, список дампов."""
    return {**cores_service.status(), "helper": ap.helper_installed(), "job": ap.job()}


class CoresIn(BaseModel):
    enabled: bool


@router.post("/cores", status_code=202)
def cores_switch(body: CoresIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    try:
        ap.submit("cores-on" if body.enabled else "cores-off")
    except ap.ApplyError as e:
        raise HTTPException(e.status, e.message) from e
    _audit(ctx, "cores_enable_requested", {"enabled": body.enabled})
    ctx.db.commit()
    return ap.job()


@router.get("/cores/{name}/trace", response_class=PlainTextResponse)
def cores_trace(name: str, ctx: Ctx = Depends(manage)) -> str:
    try:
        return cores_service.trace_text(name)
    except cores_service.CoresError as e:
        raise HTTPException(e.status, str(e)) from e


@router.get("/support-report")
def support_report_file(ctx: Ctx = Depends(manage)) -> Response:
    """Один zip для поддержки: состояние, настройки без секретов, журналы."""
    data = support_report.build(ctx.db)
    _audit(ctx, "support_report_created", {"bytes": len(data)})
    ctx.db.commit()
    stamp = clock.utcnow().strftime("%Y%m%d-%H%M")
    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="nodus-support-{stamp}.zip"'},
    )


@router.get("/syslog")
def syslog_status(ctx: Ctx = Depends(settings_edit)) -> dict[str, Any]:
    """Пересылка журнала на внешний syslog: включена ли и когда уходило последнее."""
    return syslog_service.status(ctx.db)


@router.post("/syslog/test")
def syslog_test(ctx: Ctx = Depends(settings_edit)) -> dict[str, str]:
    """Одно проверочное сообщение на сохранённый адрес сервера."""
    try:
        msg = syslog_service.send_test(ctx.db)
    except syslog_service.SyslogError as e:
        raise HTTPException(e.status, str(e)) from e
    _audit(ctx, "syslog_test_sent", {})
    ctx.db.commit()
    return {"message": msg}


# ---- версии Asterisk рядом (шаг 1: собрать и проверить, не включая) -------------------------


def _av(fn: Any, *args: Any, **kw: Any) -> Any:
    try:
        return fn(*args, **kw)
    except av.VersionError as e:
        raise HTTPException(e.status, e.message) from e


@router.get("/asterisk/versions")
def asterisk_versions(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    mb = int(get_setting(ctx.db, "update.max_upload_mb"))
    return {**av.overview(ctx.db), "max_upload_mb": mb}


class BuildIn(BaseModel):
    version: str


class GpgIn(BaseModel):
    key: str = Field(max_length=av.GPG_KEY_MAX + 1024)
    fingerprint: str = Field(max_length=100)


@router.put("/asterisk/gpg")
def asterisk_gpg_set(body: GpgIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Внести ключ подписи Asterisk: дальше версии без верной подписи не принимаются."""
    _av(av.set_gpg, ctx.db, body.key, body.fingerprint)
    _audit(ctx, "asterisk_gpg_set", {"fingerprint": av.gpg_state(ctx.db)["fingerprint"]})
    ctx.db.commit()
    return av.gpg_state(ctx.db)


@router.delete("/asterisk/gpg")
def asterisk_gpg_clear(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    av.clear_gpg(ctx.db)
    _audit(ctx, "asterisk_gpg_cleared", {})
    ctx.db.commit()
    return av.gpg_state(ctx.db)


@router.put("/asterisk/versions/signature")
async def asterisk_signature(request: Request, ctx: Ctx = Depends(manage)) -> dict[str, bool]:
    """Подпись (.asc) к архиву, который загружается следом; нужна, если задан ключ."""
    d = _ready()
    await _receive(request, d / "asterisk.tar.gz.asc", 8192)
    return {"uploaded": True}


@router.post("/asterisk/versions/build", status_code=202)
def asterisk_build(body: BuildIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Скачать архив выбранной версии с GitHub, проверить sha256 релиза и собрать."""
    _av(av.check_version, body.version)
    av.write_gpg_files(ctx.db, _ready())
    _av(av.request_build, body.version, "download")
    _audit(ctx, "asterisk_build_requested", {"version": body.version, "source": "download"})
    ctx.db.commit()
    return ap.job()


@router.put("/asterisk/versions/archive", status_code=202)
async def asterisk_upload(
    request: Request,
    version: str = Query(..., max_length=20),
    sha256: str = Query(..., min_length=64, max_length=64),
    ctx: Ctx = Depends(manage),
) -> dict[str, Any]:
    """Собрать версию из загруженного архива; сумма sha256 берётся из официального релиза."""
    sha = sha256.lower()
    _av(av.check_version, version)
    if not av.SHA_RX.fullmatch(sha):
        raise HTTPException(422, "Сумма sha256: 64 символа 0-9 a-f")
    d = _ready()
    if av.write_gpg_files(ctx.db, d) and not (d / "asterisk.tar.gz.asc").is_file():
        raise HTTPException(
            409, "В портале задан ключ подписи: сначала загрузите подпись архива (.asc)"
        )
    dest = d / "asterisk.tar.gz"
    await _receive(request, dest, int(get_setting(ctx.db, "update.max_upload_mb")) << 20)
    if rl.sha256_of(dest) != sha:
        dest.unlink(missing_ok=True)
        raise HTTPException(422, "Сумма sha256 загруженного файла не совпала с указанной")
    try:
        _av(av.request_build, version, "upload", sha)
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise
    _audit(ctx, "asterisk_build_requested", {"version": version, "source": "upload", "sha256": sha})
    ctx.db.commit()
    return ap.job()


@router.delete("/asterisk/versions/{version}", status_code=202)
def asterisk_drop(version: str, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _av(av.request_drop, version)
    _audit(ctx, "asterisk_version_drop_requested", {"version": version})
    ctx.db.commit()
    return ap.job()


class SwitchIn(BaseModel):
    version: str  # собранная версия или legacy (прежняя установка)
    force: bool = False  # прервать идущие разговоры
    when_idle: bool = False  # дождаться окончания разговоров (до 30 минут)


@router.post("/asterisk/versions/switch", status_code=202)
def asterisk_switch(body: SwitchIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Включить собранную версию: перезапуск Asterisk, проверки, автооткат без подтверждения."""
    _av(av.request_switch, ctx.db, body.version, body.force, body.when_idle)
    _audit(
        ctx,
        "asterisk_switch_requested",
        {"version": body.version, "force": body.force, "when_idle": body.when_idle},
    )
    ctx.db.commit()
    return ap.job()


@router.delete("/asterisk/versions/switch/wait", status_code=204)
def asterisk_switch_wait_cancel(ctx: Ctx = Depends(manage)) -> None:
    """Отказаться от переключения, которое ждёт окончания разговоров."""
    av.cancel_wait(ctx.db)
    _audit(ctx, "asterisk_switch_wait_cancelled", {})
    ctx.db.commit()


@router.post("/asterisk/versions/confirm", status_code=202)
def asterisk_confirm(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _av(av.request_decision, "ast-confirm")
    _audit(ctx, "asterisk_switch_confirmed", {})
    ctx.db.commit()
    return ap.job()


@router.post("/asterisk/versions/revert", status_code=202)
def asterisk_revert(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _av(av.request_decision, "ast-revert")
    _audit(ctx, "asterisk_switch_reverted", {})
    ctx.db.commit()
    return ap.job()


# ---- пара узлов: версия по порядку (резервный → переключение → бывший главный) ---------------


@router.get("/asterisk/pair")
def asterisk_pair(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    return pc.pair_overview(ctx.db)


@router.post("/asterisk/pair/channel")
def asterisk_pair_channel(body: CoresIn, ctx: Ctx = Depends(settings_edit)) -> dict[str, Any]:
    """Включить или выключить канал управления соседом (ключ пары создаётся на главном узле)."""
    ov = pc.pair_overview(ctx.db)
    if not ov["configured"]:
        raise HTTPException(409, "Пара узлов не настроена")
    if body.enabled:
        if ov["role"] != "primary":
            raise HTTPException(409, "Канал включается на главном узле")
        pc.enable(ctx.db, ctx.user.id)
    else:
        pc.disable(ctx.db)
    _audit(ctx, "peer_channel_enabled" if body.enabled else "peer_channel_disabled", {})
    ctx.db.commit()
    return pc.pair_overview(ctx.db)


class PeerIn(BaseModel):
    command: str  # build | prepare | drop | confirm | revert
    version: str = ""


@router.post("/asterisk/pair/peer", status_code=202)
def asterisk_peer(body: PeerIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _av(pc.request_peer, ctx.db, body.command, body.version)
    _audit(ctx, "peer_asterisk_command", {"command": body.command, "version": body.version})
    ctx.db.commit()
    return ap.job()
