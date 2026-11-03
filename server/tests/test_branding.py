# ruff: noqa: F811
import sqlalchemy as sa
from fastapi.testclient import TestClient

from nodus.main import app
from tests.helpers import login, make_user
from tests.test_phones import admin, set_setting  # noqa: F401

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 40
WEBP = b"RIFF\x10\x00\x00\x00WEBPVP8 " + b"\x00" * 20


def test_public_read_and_default(client):
    anon = TestClient(app, client=("10.0.0.9", 1))
    r = anon.get("/api/branding")
    assert r.status_code == 200
    assert r.json() == {"name": "NodusPBX", "has_logo": False, "version": None, "bytes": 0}
    assert anon.get("/api/branding/logo").status_code == 404


def test_upload_serve_replace_delete_and_audit(admin):
    r = admin.put("/api/branding/logo", content=PNG)
    assert r.status_code == 200 and r.json()["has_logo"] and r.json()["bytes"] == len(PNG)
    v1 = r.json()["version"]
    anon = TestClient(app, client=("10.0.0.9", 1))
    img = anon.get("/api/branding/logo")  # без входа: нужен на странице входа
    assert img.status_code == 200 and img.content == PNG
    assert img.headers["content-type"] == "image/png"
    assert "sandbox" in img.headers["content-security-policy"]
    assert img.headers["x-content-type-options"] == "nosniff"
    assert "max-age" in img.headers["cache-control"]
    v2 = admin.put("/api/branding/logo", content=JPEG).json()
    assert v2["version"] != v1 and anon.get("/api/branding/logo").headers["content-type"] == "image/jpeg"
    with admin.engine.connect() as c:
        assert c.scalar(sa.text("select count(*) from brand_logo")) == 1  # заменяется, не копится
    assert admin.put("/api/branding/logo", content=WEBP).status_code == 200
    assert admin.delete("/api/branding/logo").json()["has_logo"] is False
    assert anon.get("/api/branding/logo").status_code == 404
    with admin.engine.connect() as c:
        acts = set(c.scalars(sa.text("select action from audit_log where action like 'branding%'")))
    assert acts == {"branding_logo_set", "branding_logo_removed"}


def test_rejects_svg_html_empty_and_big(admin):
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    assert admin.put("/api/branding/logo", content=svg).status_code == 422
    assert admin.put("/api/branding/logo", content=b"<html><script>1</script>").status_code == 422
    assert admin.put("/api/branding/logo", content=b"").status_code == 422
    # заявленный тип запроса ничего не значит: решает содержимое
    r = admin.put("/api/branding/logo", content=svg, headers={"content-type": "image/png"})
    assert r.status_code == 422
    assert admin.put("/api/branding/logo", content=PNG + b"0" * (512 * 1024)).status_code == 413
    assert admin.get("/api/branding").json()["has_logo"] is False


def test_name_follows_station_name_setting(admin):
    set_setting(admin, "station.name", "АТС Салаватстекло")
    anon = TestClient(app, client=("10.0.0.9", 1))
    assert anon.get("/api/branding").json()["name"] == "АТС Салаватстекло"


def test_only_settings_editors_can_change(admin, client):
    admin.put("/api/branding/logo", content=PNG)
    make_user(client.engine, "viewer_br", role="auditor")
    c = TestClient(app, client=("10.0.0.9", 1))
    login(c, "viewer_br")
    assert c.put("/api/branding/logo", content=JPEG).status_code in (401, 403)
    assert c.delete("/api/branding/logo").status_code in (401, 403)
    anon = TestClient(app, client=("10.0.0.9", 2))
    assert anon.put("/api/branding/logo", content=JPEG).status_code in (401, 403)
    assert anon.delete("/api/branding/logo").status_code in (401, 403)
    assert admin.get("/api/branding").json()["bytes"] == len(PNG)
