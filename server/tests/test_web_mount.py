from fastapi import FastAPI
from fastapi.testclient import TestClient

from nodus.main import mount_web


def test_spa_served_with_fallback_and_no_api_leak(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "index.html").write_text("<html>SPA</html>")
    (tmp_path.parent / "secret.txt").write_text("top-secret")
    app = FastAPI()
    mount_web(app, tmp_path)
    c = TestClient(app)
    assert "SPA" in c.get("/").text
    assert "SPA" in c.get("/users").text  # путь интерфейса отдаёт index.html
    assert c.get("/assets/app.js").status_code == 200
    assert c.get("/api/nothing").status_code == 404
    assert "top-secret" not in c.get("/..%2Fsecret.txt").text
    assert "top-secret" not in c.get("/../secret.txt").text


def test_no_web_dir_means_no_mount():
    app = FastAPI()
    mount_web(app, None)
    assert TestClient(app).get("/").status_code == 404
