import io
import json
import zipfile

import pytest
import sqlalchemy as sa

from nodus import support_report as sr
from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def test_scrub_removes_secrets():
    text = (
        'password=abc123 secret: xyz token=t1\nAuthorization: Digest username="1001", '
        'response="deadbeef"\nnonce="n1" ok line'
    )
    out = sr.scrub(text)
    for bad in ("abc123", "xyz", "t1", "deadbeef", "n1"):
        assert bad not in out
    assert "ok line" in out


def test_report_zip_contents(admin, monkeypatch, tmp_path):
    logf = tmp_path / "full"
    logf.write_text("[Oct  9 10:00:00] NOTICE[1] x: password=hunter2 вызов\n", encoding="utf-8")
    with admin.engine.begin() as c:
        c.execute(
            sa.text(
                "update settings set value = to_jsonb(CAST(:p AS text)) where key = "
                "'maintenance.asterisk_log'"
            ),
            {"p": str(logf)},
        )
    r = admin.get("/api/maintenance/support-report")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "nodus-support-" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {
        "summary.json",
        "services.json",
        "settings.json",
        "audit.json",
        "events.json",
        "registrations.json",
        "log-asterisk.txt",
        "log-nodus.txt",
        "README.txt",
    } <= names
    assert json.loads(z.read("summary.json"))["version"]
    assert "hunter2" not in z.read("log-asterisk.txt").decode()
    settings = json.loads(z.read("settings.json"))
    assert all(v == "***" for k, v in settings.items() if sr.SECRET_KEY.search(k))
    with admin.engine.connect() as c:
        n = c.scalar(
            sa.text("select count(*) from audit_log where action='support_report_created'")
        )
    assert n == 1


def test_report_needs_permission(client, fake_clock):
    make_user(client.engine, "ops", role="operator")
    login(client, "ops")
    assert client.get("/api/maintenance/support-report").status_code == 403
