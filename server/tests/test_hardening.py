# ruff: noqa: F811
import io

from nodus import csvsafe, throttle
from tests.helpers import make_user
from tests.test_media import admin  # noqa: F401


def test_security_headers_on_api_and_page(admin):
    r = admin.get("/api/auth/me")
    h = r.headers
    assert h["x-content-type-options"] == "nosniff"
    assert h["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert "microphone=(self)" in h["permissions-policy"]
    assert h["cache-control"] == "no-store"
    assert "strict-transport-security" not in h  # по http HSTS не отправляется
    assert admin.get("/api/health").headers["x-frame-options"] == "DENY"


def test_csv_cells_cannot_become_formulas():
    assert csvsafe.cell("=1+1") == "'=1+1"
    assert csvsafe.cell("@SUM(A1)") == "'@SUM(A1)"
    assert csvsafe.cell("-cmd|' /C calc'!A0") != "-cmd|' /C calc'!A0"
    assert csvsafe.cell("+7 912 000-00-00") == "+7 912 000-00-00"  # телефон не портится
    assert csvsafe.cell("Иванов") == "Иванов" and csvsafe.cell(5) == 5
    buf = io.StringIO()
    csvsafe.writer(buf, delimiter=";").writerow(['=HYPERLINK("x")', "ok"])
    assert buf.getvalue().startswith("\"'=HYPERLINK")


def test_directory_export_is_safe(admin):
    admin.post("/api/directory", json={"full_name": "=cmd|calc"})
    text = admin.get("/api/directory-export.csv").text
    assert "'=cmd|calc" in text and "\n=cmd" not in text


def test_login_throttle_by_address(client):
    make_user(client.engine, "u1", role="operator")
    for i in range(throttle.MAX_FAILURES):
        r = client.post("/api/auth/login", json={"login": f"nobody{i}", "password": "x"})
        assert r.status_code == 401
    r = client.post("/api/auth/login", json={"login": "u1", "password": "wrong"})
    assert r.status_code == 429
    throttle.reset()
    assert (
        client.post("/api/auth/login", json={"login": "u1", "password": "wrong"}).status_code == 401
    )


def test_uploads_stop_at_limit(admin):
    big = b"x" * (10 * 1024 * 1024 + 1)
    r = admin.post("/api/sounds?name=big", content=big)
    assert r.status_code == 413
    r = admin.post(
        "/api/config/import", content=b"x" * (20 * 1024 * 1024 + 1), headers={"X-Passphrase": "p"}
    )
    assert r.status_code == 413


def test_api_schema_is_not_published(admin):
    for path in ("/docs", "/redoc", "/openapi.json"):
        r = admin.get(path)
        assert r.status_code == 404, path
