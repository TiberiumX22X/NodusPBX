import asyncio
import contextlib
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from nodus import __version__
from nodus.asterisk_sync import install_hooks
from nodus.paths import app_root
from nodus.routers import (
    admin,
    alerts,
    antifraud,
    apitokens,
    apply,
    archive,
    auth,
    backups,
    branding,
    call_webhooks,
    callflow,
    calls,
    conference,
    config,
    diag,
    directory,
    disk,
    dispatch,
    events,
    extensions,
    firewall,
    firmware,
    forwarding,
    ha_setup,
    ldap,
    maintenance,
    media,
    metrics,
    monitor,
    netscan,
    nodes,
    numbering,
    numbering_workspace,
    onec,
    os_settings,
    paging,
    phone_workspace,
    phones,
    queue_reports,
    queues,
    readiness,
    rec_policy,
    reports,
    resources,
    routing,
    search,
    sipguard,
    softphone,
    system,
    tls,
    transcripts,
    users,
    voicemail,
    wallboard,
    wizard,
    ws,
)

install_hooks()


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Контроль служб станции (health_service): портал следит за фоновой службой и Asterisk.
    Включается переменной NODUS_WATCH=1 из службы nodus.service, в тестах не запускается."""
    task = None
    if os.environ.get("NODUS_WATCH") == "1":
        from nodus import health_service
        from nodus.deps import get_engine

        task = asyncio.create_task(health_service.watch(get_engine(), "nodus"))
    try:
        yield
    finally:
        if task is not None:
            task.cancel()


# Автодокументация отключена: схема всех запросов не должна быть видна без входа (а CSP и работа
# без интернета всё равно не дали бы странице /docs загрузить свои скрипты).
app = FastAPI(
    title="NodusPBX", version=__version__, lifespan=lifespan,
    docs_url=None, redoc_url=None, openapi_url=None,
)  # fmt: skip


CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self' data:; "
    "connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
)


@app.middleware("http")
async def security_headers(request: Request, call_next: Any) -> Response:
    """Заголовки защиты браузера на каждом ответе; ответы API не кэшируются."""
    resp: Response = await call_next(request)
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "same-origin")
    h.setdefault("Permissions-Policy", "camera=(), geolocation=(), microphone=(self)")
    h.setdefault("Content-Security-Policy", CSP)
    if request.url.scheme == "https":
        h.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        h.setdefault("Cache-Control", "no-store")
    return resp


app.include_router(auth.router)
app.include_router(branding.router)
app.include_router(wizard.router)
app.include_router(users.router)
app.include_router(admin.router)
app.include_router(numbering.router)
app.include_router(extensions.router)
app.include_router(forwarding.router)
app.include_router(phones.router)
app.include_router(phone_workspace.router)
app.include_router(search.router)
app.include_router(directory.router)
app.include_router(routing.router)
app.include_router(antifraud.router)
app.include_router(callflow.router)
app.include_router(conference.router)
app.include_router(numbering_workspace.router)
app.include_router(readiness.router)
app.include_router(queues.router)
app.include_router(paging.router)
app.include_router(alerts.router)
app.include_router(call_webhooks.router)
app.include_router(metrics.router)
app.include_router(queue_reports.router)
app.include_router(sipguard.router)
app.include_router(config.router)
app.include_router(transcripts.router)
app.include_router(resources.router)
app.include_router(firewall.router)
app.include_router(ldap.router)
app.include_router(onec.router)
app.include_router(voicemail.router)
app.include_router(wallboard.router)
app.include_router(backups.router)
app.include_router(archive.router)
app.include_router(nodes.router)
app.include_router(ha_setup.router)
app.include_router(tls.router)
app.include_router(diag.router)
app.include_router(netscan.router)
app.include_router(os_settings.router)
app.include_router(events.router)
app.include_router(disk.router)
app.include_router(rec_policy.router)
app.include_router(media.router)
app.include_router(maintenance.router)
app.include_router(apply.router)
app.include_router(system.router)
app.include_router(apitokens.router)
app.include_router(ws.router)
app.include_router(events.channels_router)
app.include_router(reports.router)
app.include_router(calls.router)
app.include_router(dispatch.router)
app.include_router(firmware.router)
app.include_router(softphone.router)
app.include_router(monitor.router)


@app.get("/api/health")
def health() -> dict[str, str]:
    """Проверка живости: используется мониторингом и переключением узлов."""
    return {"status": "ok", "version": __version__}


def _web_dir() -> Path | None:
    """Папка с собранным интерфейсом: NODUS_WEB_DIR или web/dist рядом с проектом."""
    env = os.environ.get("NODUS_WEB_DIR")
    path = Path(env) if env else app_root() / "web" / "dist"
    return path if (path / "index.html").is_file() else None


def mount_web(application: FastAPI, web: Path | None) -> None:
    if web is None:
        return
    application.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @application.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith(("api/", "prov/")) or path in ("prov", "docs", "redoc", "openapi.json"):
            from fastapi import HTTPException

            raise HTTPException(404)
        target = (web / path).resolve()
        if path and target.is_file() and web.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(web / "index.html")


mount_web(app, _web_dir())
