import os
import shutil
import tarfile
import time

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import backup_service as bs
from nodus import clock, recsync
from nodus.models import AuditLog
from tests.helpers import login_admin, make_user

pytestmark = pytest.mark.skipif(not shutil.which("pg_dump"), reason="нужен pg_dump")


@pytest.fixture()
def env(client, tmp_path, monkeypatch):
    monkeypatch.setenv("NODUS_MIGRATE_URL", client.engine.url.render_as_string(hide_password=False))
    envf = tmp_path / "etc" / "nodus.env"
    envf.parent.mkdir()
    envf.write_text("NODUS_SECRET_KEY=секрет-для-теста\n")
    (envf.parent / "ha.conf").write_text("node_name=a\n")
    monkeypatch.setenv("NODUS_ENV_FILE", str(envf))
    d = tmp_path / "bk"
    with client.engine.begin() as c:
        c.execute(sa.text("UPDATE settings SET value = to_jsonb(CAST(:d AS text)) WHERE key = 'backup.dir'"),
                  {"d": str(d)})  # fmt: skip
    return client, d


def setting(c, key, value):
    with c.engine.begin() as conn:
        conn.execute(sa.text("UPDATE settings SET value = CAST(:v AS jsonb) WHERE key = :k"),
                     {"v": value, "k": key})  # fmt: skip


def test_create_contains_dump_keys_manifest(env):
    c, d = env
    with Session(c.engine) as db:
        p = bs.create(db, "manual")
        assert bs.NAME_RE.fullmatch(p.name) and p.parent == d
        assert oct(p.stat().st_mode)[-3:] == "600" and oct(d.stat().st_mode)[-3:] == "700"
        with tarfile.open(p) as t:
            assert sorted(t.getnames()) == ["db.dump", "ha.conf", "manifest.json", "nodus.env"]
        m = bs.verify(p)
        assert m["migration"] == db.scalar(sa.text("SELECT version_num FROM alembic_version"))
        assert m["kind"] == "manual" and set(m["files"]) == {"db.dump", "nodus.env", "ha.conf"}
        assert not list(d.glob(".tmp-*")) and not list(d.glob("*.part"))  # мусора нет


def test_verify_detects_tampering_and_garbage(env, tmp_path):
    c, d = env
    with Session(c.engine) as db:
        p = bs.create(db, "manual")
    bad = tmp_path / "bad.tar.gz"
    bad.write_bytes(b"not an archive")
    with pytest.raises(bs.BackupError):
        bs.verify(bad)
    # подменённый nodus.env: сумма не совпадёт
    work = tmp_path / "w"
    work.mkdir()
    with tarfile.open(p) as t:
        t.extractall(work, filter="data")
    (work / "nodus.env").write_text("NODUS_SECRET_KEY=подмена\n")
    forged = tmp_path / "forged.tar.gz"
    with tarfile.open(forged, "w:gz") as t:
        for n in os.listdir(work):
            t.add(work / n, n)
    with pytest.raises(bs.BackupError, match="контрольная сумма"):
        bs.verify(forged)
    # архив с лишним путём
    evil = tmp_path / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as t:
        t.add(work / "manifest.json", "manifest.json")
        t.add(work / "db.dump", "db.dump")
        t.add(work / "nodus.env", "../escape")
    with pytest.raises(bs.BackupError, match="недопустимый"):
        bs.verify(evil)


def test_names_are_validated(env):
    c, _ = env
    with Session(c.engine) as db:
        for bad in ("../etc/passwd", "nodus-1.tar.gz", "x"):
            with pytest.raises(bs.BackupError):
                bs.path_of(db, bad)
        with pytest.raises(bs.BackupError, match="не найдена"):
            bs.path_of(db, "nodus-20260101-000000-auto.tar.gz")


def test_prune_keeps_newest_auto_and_all_manual(env):
    c, d = env
    d.mkdir()
    now = time.time()
    names = {"nodus-20260901-030000-auto.tar.gz": 40, "nodus-20260920-030000-auto.tar.gz": 20,
             "nodus-20261003-030000-auto.tar.gz": 1, "nodus-20260801-030000-manual.tar.gz": 60}  # fmt: skip
    for n, age in names.items():
        f = d / n
        f.write_bytes(b"x")
        os.utime(f, (now - age * 86400, now - age * 86400))
    with Session(c.engine) as db:
        assert bs.prune(db) == 2  # keep_days = 14: две старые автоматические
    left = sorted(p.name for p in d.iterdir())
    assert left == ["nodus-20260801-030000-manual.tar.gz", "nodus-20261003-030000-auto.tar.gz"]


def test_prune_never_deletes_the_last_auto_even_if_old(env):
    c, d = env
    d.mkdir()
    f = d / "nodus-20250101-030000-auto.tar.gz"
    f.write_bytes(b"x")
    os.utime(f, (1, 1))
    with Session(c.engine) as db:
        assert bs.prune(db) == 0 and f.exists()


def test_due_logic(env, fake_clock):
    c, d = env
    setting(c, "backup.hour", "0")
    with Session(c.engine) as db:
        assert bs.due(db) is True  # включено, час наступил, сегодня копий нет
        bs.create(db, "manual")
        assert bs.due(db) is True  # ручная копия суточную не заменяет
        bs.create(db, "auto")
        assert bs.due(db) is False  # сегодня уже есть
    setting(c, "backup.enabled", "false")
    shutil.rmtree(d)
    with Session(c.engine) as db:
        assert bs.due(db) is False
    setting(c, "backup.enabled", "true")
    setting(c, "backup.hour", "23")
    setting(c, "station.timezone", '"UTC"')
    fake_clock.now = fake_clock.now.replace(hour=5)
    with Session(c.engine) as db:
        assert bs.due(db) is False  # до назначенного часа
    fake_clock.now = fake_clock.now.replace(hour=23, minute=30)
    with Session(c.engine) as db:
        assert bs.due(db) is True and clock.utcnow().hour == 23


def test_recsync_pushes_backups_to_peer(env):
    c, d = env
    calls = []

    def run(args, files):
        calls.append(args)
        return 0

    with Session(c.engine) as db:
        recsync.push_backups(db, "10.0.0.2", run)
        assert calls == []  # копий нет — ничего не отправляем
        bs.create(db, "auto")
        recsync.push_backups(db, "10.0.0.2", run)
    assert (
        calls[0][-1] == "rsync://nodus@10.0.0.2:8730/backups/" and "--ignore-existing" in calls[0]
    )
    with Session(c.engine) as db, pytest.raises(RuntimeError):
        recsync.push_backups(db, "10.0.0.2", lambda a, f: 12)


# ---- API ------------------------------------------------------------------------------------


@pytest.fixture()
def admin(env, fake_clock):
    c, _ = env
    _, secret = make_user(c.engine, "boss", role="administrator", totp=True)
    login_admin(c, fake_clock, "boss", secret)
    return c


def test_api_lifecycle_and_audit(admin):
    assert admin.get("/api/backups").json()["items"] == []
    r = admin.post("/api/backups")
    assert r.status_code == 201, r.text
    name = r.json()["name"]
    lst = admin.get("/api/backups").json()
    assert [i["name"] for i in lst["items"]] == [name] and lst["items"][0]["kind"] == "manual"
    v = admin.post(f"/api/backups/{name}/verify").json()
    assert v["ok"] and "db.dump" in v["files"]
    dl = admin.get(f"/api/backups/{name}")
    assert dl.status_code == 200 and dl.content[:2] == b"\x1f\x8b"  # gzip
    assert admin.get("/api/backups/..%2Fetc%2Fpasswd").status_code in (404, 422)
    assert admin.get("/api/backups/bad-name").status_code == 422
    assert admin.delete(f"/api/backups/{name}").status_code == 200
    assert admin.delete(f"/api/backups/{name}").status_code == 404
    with Session(admin.engine) as db:
        acts = set(db.scalars(sa.select(AuditLog.action).where(AuditLog.action.like("backup_%"))))
    assert acts == {"backup_created", "backup_downloaded", "backup_deleted"}


def test_api_needs_login_and_settings_are_validated(client):
    assert client.get("/api/backups").status_code == 401
    assert client.post("/api/backups").status_code == 401


def test_settings_validation(admin):
    assert admin.put("/api/settings/backup.hour", json={"value": 24}).status_code == 422
    assert admin.put("/api/settings/backup.keep_days", json={"value": 0}).status_code == 422
    assert admin.put("/api/settings/backup.dir", json={"value": "rel"}).status_code == 422
    assert admin.put("/api/settings/backup.dir", json={"value": "/a/../b"}).status_code == 422
    assert admin.put("/api/settings/backup.hour", json={"value": 4}).status_code == 200


def test_rsyncd_conf_has_backups_module():
    from nodus.ha import HaConfig, rsyncd_conf

    t = rsyncd_conf(HaConfig("a", "10.0.0.1", "10.0.0.2", "10.0.0.10", "eth0"), "/r", "/b")
    assert "[backups]\npath = /b" in t and t.count("hosts allow = 10.0.0.2") == 2


def test_due_follows_weekly_and_days_schedule(env, fake_clock):
    c, d = env
    setting(c, "backup.hour", "0")
    setting(c, "station.timezone", '"UTC"')
    today = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")[fake_clock.now.weekday()]
    other = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")[(fake_clock.now.weekday() + 1) % 7]
    setting(c, "backup.schedule", '"weekly"')
    setting(c, "backup.weekday", f'"{other}"')
    with Session(c.engine) as db:
        assert bs.due(db) is False  # сегодня не день копии
    setting(c, "backup.weekday", f'"{today}"')
    with Session(c.engine) as db:
        assert bs.due(db) is True
    setting(c, "backup.schedule", '"days"')
    setting(c, "backup.days", f'["{other}"]')
    with Session(c.engine) as db:
        assert bs.due(db) is False
    setting(c, "backup.days", f'["{other}", "{today}"]')
    with Session(c.engine) as db:
        assert bs.due(db) is True
    setting(c, "backup.schedule", '"daily"')
    with Session(c.engine) as db:
        assert bs.due(db) is True


def test_schedule_settings_are_validated(env, fake_clock):
    c, _ = env
    _, secret = make_user(c.engine, "boss2", role="administrator", totp=True)
    login_admin(c, fake_clock, "boss2", secret)
    assert c.put("/api/settings/backup.schedule", json={"value": "hourly"}).status_code == 422
    assert c.put("/api/settings/backup.days", json={"value": ["mon"]}).status_code == 422
    assert c.put("/api/settings/backup.days", json={"value": []}).status_code == 422
    assert c.put("/api/settings/backup.days", json={"value": ["пн", "чт"]}).status_code == 200
    assert c.put("/api/settings/backup.schedule", json={"value": "days"}).status_code == 200
