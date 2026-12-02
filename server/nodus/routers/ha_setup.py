"""Пара узлов из портала: создание, подключение второго, переключение, возврат в резерв.

Сами действия выполняет помощник root (deploy/root-helper.sh, список ha-*). Портал проверяет
параметры, кладёт их в files/ha.json (права 0600) и отправляет запрос; ход виден в job()."""

from __future__ import annotations

import json
import os
import secrets
import socket
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from nodus import apply_service as ap
from nodus import asterisk_versions as av
from nodus import backup_service as bs
from nodus import join_package as jp
from nodus import peer_channel as pc
from nodus import station, wizard_service
from nodus.audit import write_audit
from nodus.deps import Ctx, require_permission
from nodus.ha import CONF_PATH, HaConfig, HaError
from nodus.ha_params import init_args
from nodus.routers.os_settings import _vip_blocked
from nodus.routers.system import _guard, _ready, _receive
from nodus.settings_store import get_setting

router = APIRouter(prefix="/api/nodes/ha", tags=["nodes"])
manage = require_permission("nodes.manage")
MAIN_PRIORITY = 150
MAX_PACKAGE = 1 << 20


def conf_path() -> str:
    return os.environ.get("NODUS_HA_CONF", CONF_PATH)


def load_conf() -> HaConfig | None:
    try:
        return HaConfig.load(conf_path())
    except (OSError, HaError):
        return None


class CreateIn(BaseModel):
    node_name: str
    self_address: str
    peer_address: str
    vip: str
    interface: str
    vip_prefix: int = 24
    vrrp_id: int = 51
    watch: str = ""


class PackageIn(BaseModel):
    passphrase: str = Field(min_length=jp.MIN_PHRASE, max_length=200)


class JoinIn(BaseModel):
    passphrase: str = Field(min_length=1, max_length=200)
    node_name: str
    self_address: str
    interface: str
    priority: int | None = None


class RejoinIn(BaseModel):
    wipe: bool = False


def _write_params(d: dict[str, Any]) -> None:
    f = _ready() / "ha.json"
    fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(d, fh)


def _run(
    ctx: Ctx, action: str, details: dict[str, Any] | None = None, **fields: Any
) -> dict[str, Any]:
    _guard(lambda: ap.submit(action, **fields))
    write_audit(ctx.db, f"ha_{action.removeprefix('ha-')}_started", user_id=ctx.user.id,
                object_type="node", details=details or {}, ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


def _sip_bind_warning(db: Any, c: HaConfig | None) -> str | None:
    """В паре адрес общий: SIP, привязанный к адресу одного узла, не переживёт переключение."""
    if c is None:
        return None
    bind = (get_setting(db, "network.sip_bind") or "").strip()
    if bind in ("", "0.0.0.0"):  # noqa: S104
        return None
    return (
        f"Адрес SIP на станции сейчас {bind}, а в паре телефоны ходят на общий адрес {c.vip}: "
        "после переключения Asterisk не примет звонки. Поставьте «Адрес SIP» 0.0.0.0 "
        "(«Настройки → Сеть»)."
    )


@router.get("/setup")
def setup_info(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    c = load_conf()
    st = station.ha_status()
    ifs = wizard_service.interfaces()
    return {
        "helper": ap.helper_installed(),
        "job": ap.job(),
        "configured": c is not None,
        "conf": None
        if c is None
        else {
            "node_name": c.node_name,
            "self_address": c.self_address,
            "peer_address": c.peer_address,
            "vip": c.vip,
            "interface": c.interface,
            "priority": c.priority,
            "vip_prefix": c.vip_prefix,
            "vrrp_id": c.vrrp_id,
            "watch": c.watch,
        },  # fmt: skip
        "local": st.get("local") if st else None,
        "peer": st.get("peer") if st else None,
        "sip_bind_warning": _sip_bind_warning(ctx.db, c),
        "services_down": sorted(k for k, v in ((st or {}).get("services") or {}).items() if not v),
        "interfaces": ifs,
        "suggest": {
            "node_name": socket.gethostname().split(".")[0][:60] or "pbx1",
            "interface": ifs[0]["name"] if ifs else "",
            "self_address": ifs[0]["address"] if ifs else "",
        },  # fmt: skip
        "package_min_phrase": jp.MIN_PHRASE,
    }


def _pair_live() -> bool:
    """Соседний узел сейчас на связи (резервный или главный): пару трогать нельзя."""
    st = station.ha_status()
    return bool(st and st.get("peer") in ("standby", "primary"))


@router.post("/create", status_code=202)
def create(body: CreateIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if _vip_blocked():
        raise HTTPException(409, "Сначала выключите одиночный общий IP и подтвердите изменение")
    if load_conf() is not None and _pair_live():
        raise HTTPException(409, "Пара на этом узле уже работает")
    d = body.model_dump() | {"priority": MAIN_PRIORITY, "auth_pass": secrets.token_hex(4)}
    try:
        init_args(d)
    except HaError as e:
        raise HTTPException(422, str(e)) from e
    _ready()
    _write_params(d)
    return _run(ctx, "ha-create", {"node": body.node_name, "vip": body.vip})


@router.post("/package")
def package(body: PackageIn, ctx: Ctx = Depends(manage)) -> Response:
    c = load_conf()
    if c is None:
        raise HTTPException(409, "Сначала настройте пару на этом узле")
    try:
        env = bs.env_file().read_text(encoding="utf-8")
    except OSError as e:
        raise HTTPException(500, "Не удалось прочитать ключи этого узла") from e
    data = {"v": 1, "peer_address": c.self_address, "peer_node": c.node_name, "vip": c.vip,
            "vip_prefix": c.vip_prefix, "vrrp_id": c.vrrp_id, "auth_pass": c.auth_pass,
            "watch": c.watch, "priority": c.priority, "env": env}  # fmt: skip
    blob = jp.seal(data, body.passphrase)
    write_audit(ctx.db, "ha_package_created", user_id=ctx.user.id, object_type="node", ip=ctx.ip)
    ctx.db.commit()
    return Response(
        blob,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": 'attachment; filename="nodus-join.pkg"',
            "Cache-Control": "no-store",
        },
    )


@router.put("/package")
async def upload_package(request: Request, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    d = _ready()
    dest = d / "join.pkg"
    size = await _receive(request, dest, MAX_PACKAGE)
    if not dest.read_bytes().startswith(jp.MAGIC):
        dest.unlink(missing_ok=True)
        raise HTTPException(422, "Это не пакет подключения NodusPBX")
    return {"size": size}


@router.post("/join", status_code=202)
def join(body: JoinIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    if _vip_blocked():
        raise HTTPException(409, "Сначала выключите одиночный общий IP и подтвердите изменение")
    if load_conf() is not None and _pair_live():
        raise HTTPException(409, "Пара на этом узле уже работает")
    f = _ready() / "join.pkg"
    if not f.is_file():
        raise HTTPException(409, "Сначала загрузите пакет подключения")
    try:
        pkg = jp.open_(f.read_bytes(), body.passphrase)
    except jp.PackageError as e:
        raise HTTPException(422, str(e)) from e
    prio = (
        body.priority
        if body.priority is not None
        else max(1, min(100, int(pkg.get("priority", 150)) - 50))
    )
    d = {"node_name": body.node_name, "self_address": body.self_address,
         "interface": body.interface,
         "peer_address": pkg["peer_address"], "vip": pkg["vip"], "vip_prefix": pkg["vip_prefix"],
         "vrrp_id": pkg["vrrp_id"], "auth_pass": pkg["auth_pass"], "watch": pkg.get("watch", ""),
         "priority": prio, "env": pkg.get("env", "")}  # fmt: skip
    try:
        init_args(d)
    except (HaError, KeyError) as e:
        raise HTTPException(422, str(e)) from e
    if prio >= int(pkg.get("priority", 150)):
        raise HTTPException(422, "Приоритет второго узла должен быть ниже, чем у главного")
    _write_params(d)
    f.unlink(missing_ok=True)
    return _run(ctx, "ha-join", {"node": body.node_name, "peer": pkg["peer_address"]})


def _need_conf() -> HaConfig:
    c = load_conf()
    if c is None:
        raise HTTPException(409, "Пара на этом узле не настроена")
    return c


@router.post("/start", status_code=202)
def start(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _need_conf()
    return _run(ctx, "ha-start")


@router.post("/switchover", status_code=202)
def switchover(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _need_conf()
    st = station.ha_status() or {}
    if st.get("local") != "primary":
        raise HTTPException(409, "Переключение запускают на главном узле")
    if st.get("peer") != "standby":
        raise HTTPException(409, "Резервный узел недоступен или не готов: переключать некуда")
    return _run(ctx, "ha-switchover")


@router.post("/follow", status_code=202)
def follow(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _need_conf()
    st = station.ha_status() or {}
    if st.get("peer") != "primary":
        raise HTTPException(409, "Новый главный узел не найден: следовать не за кем")
    return _run(ctx, "ha-follow")


@router.post("/follow-peer", status_code=202)
def follow_peer(ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    """Новый главный просит бывшего главного стать резервным (канал управления соседом)."""
    _need_conf()
    try:
        pc.request_peer(ctx.db, "follow")
    except av.VersionError as e:
        raise HTTPException(e.status, e.message) from e
    write_audit(ctx.db, "ha_peer_follow_requested", user_id=ctx.user.id, object_type="node",
                ip=ctx.ip)  # fmt: skip
    ctx.db.commit()
    return ap.job()


@router.post("/rejoin", status_code=202)
def rejoin(body: RejoinIn, ctx: Ctx = Depends(manage)) -> dict[str, Any]:
    _need_conf()
    if not body.wipe:
        raise HTTPException(422, "Нужно подтвердить, что база этого узла будет стёрта")
    st = station.ha_status() or {}
    if st.get("peer") != "primary":
        raise HTTPException(409, "Главный узел не найден: копировать базу не с кого")
    return _run(ctx, "ha-rejoin", wipe=True)
