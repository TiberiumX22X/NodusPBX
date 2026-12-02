"""HTTP-only phone provisioning. No portal, auth API, WebSocket or background jobs."""

from fastapi import Depends, FastAPI, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from nodus import provisioning, tls_service, web_ports
from nodus.deps import get_db
from nodus.routers.phones import prov_router

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(prov_router)


@app.middleware("http")
async def no_cache(request: Request, call_next):  # noqa: ANN001
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    db.execute(text("SELECT 1"))
    return {"ok": True}


@app.get("/")
def portal(db: Session = Depends(get_db)) -> Response:
    # Use the configured station hostname, never an arbitrary request Host header.
    from urllib.parse import urlsplit

    host = urlsplit("http://" + provisioning.host_path(db)).hostname
    if not host:
        return Response("Портал находится на отдельном порту", media_type="text/plain")
    if ":" in host:
        host = f"[{host}]"
    scheme = "https" if tls_service.row(db).https_enabled else "http"
    return RedirectResponse(f"{scheme}://{host}:{web_ports.portal_port(db)}/", status_code=307)
