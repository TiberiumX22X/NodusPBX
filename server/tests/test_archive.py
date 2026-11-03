import itertools
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import archive_service as arc
from nodus import cdr_service as cdrs
from nodus.models import AuditLog, Event, Recording
from tests.helpers import login_admin, make_user

_ids = itertools.count(1)


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def setting(c, key, value):
    r = c.put("/api/settings", json={"values": {key: value}})
    assert r.status_code == 200, r.text


@pytest.fixture()
def env(admin, tmp_path):
    rec, dest = tmp_path / "rec", tmp_path / "nas"
    rec.mkdir()
    dest.mkdir()
    with admin.engine.begin() as c:
        c.execute(sa.text("UPDATE settings SET value = to_jsonb(CAST(:d AS text)) "
                          "WHERE key = 'recordings.dir'"), {"d": str(rec)})  # fmt: skip
        c.execute(sa.text("UPDATE settings SET value = to_jsonb(CAST(:d AS text)) "
                          "WHERE key = 'backup.dir'"), {"d": str(tmp_path / "bk")})  # fmt: skip
    return admin, rec, dest


def add_recordings(engine, rec: Path, names, missing_file=False):
    with Session(engine) as db:
        cdr = cdrs.start_call(db, uniqueid=f"u{next(_ids)}", direction="internal", caller="1",
                              callee="2", trunk_id=None, suspicious=False,
                              rejected_reason=None).id  # fmt: skip
        for n in names:
            p = rec / n
            p.parent.mkdir(parents=True, exist_ok=True)
            if not missing_file:
                p.write_bytes(b"RIFF" + n.encode())
            db.add(Recording(cdr_id=cdr, node="a", path=str(p), format="wav"))
        db.commit()


def enable(c, dest, **kw):
    setting(c, "archive.path", str(dest))
    setting(c, "archive.enabled", True)


def statuses(engine):
    with Session(engine) as db:
        return {Path(r.path).name: r.archive_status for r in db.scalars(sa.select(Recording))}


def test_off_by_default(env):
    c, rec, dest = env
    add_recordings(c.engine, rec, ["a.wav"])
    with Session(c.engine) as db:
        assert arc.cycle(db) is None
    assert statuses(c.engine) == {"a.wav": "none"} and not list(dest.iterdir())


def test_path_copies_keeps_layout_and_is_idempotent(env):
    c, rec, dest = env
    add_recordings(c.engine, rec, ["2026/10/a.wav", "b.wav"])
    enable(c, dest)
    with Session(c.engine) as db:
        out = arc.cycle(db)
    assert out["ok"] and out["sent"] == 2 and out["pending"] == 0
    assert (dest / "2026/10/a.wav").read_bytes() == b"RIFF2026/10/a.wav"
    assert statuses(c.engine) == {"a.wav": "archived", "b.wav": "archived"}
    assert not list(dest.rglob(".*.part"))
    with Session(c.engine) as db:
        assert arc.cycle(db)["sent"] == 0


def test_unmounted_target_is_an_error_not_a_local_copy(env, tmp_path):
    c, rec, _ = env
    add_recordings(c.engine, rec, ["a.wav"])
    enable(c, tmp_path / "not-mounted")
    with Session(c.engine) as db:
        out = arc.cycle(db)
    assert out["ok"] is False and "недоступна" in out["error"]
    assert not (tmp_path / "not-mounted").exists()
    assert statuses(c.engine) == {"a.wav": "none"}


def test_skips_missing_files_and_foreign_paths(env, tmp_path):
    c, rec, dest = env
    add_recordings(c.engine, rec, ["gone.wav"], missing_file=True)
    outside = tmp_path / "other" / "x.wav"
    outside.parent.mkdir()
    outside.write_bytes(b"x")
    with Session(c.engine) as db:
        cdr = db.scalar(sa.select(Recording.cdr_id))
        db.add(Recording(cdr_id=cdr, node="a", path=str(outside), format="wav"))
        db.commit()
    enable(c, dest)
    with Session(c.engine) as db:
        out = arc.cycle(db)
    assert out["sent"] == 0 and not list(dest.rglob("*.wav"))


def test_backups_copied_once(env, tmp_path):
    c, rec, dest = env
    bk = tmp_path / "bk"
    bk.mkdir()
    (bk / "nodus-20261004-030000-auto.tar.gz").write_bytes(b"one")
    (bk / "other.txt").write_bytes(b"no")
    enable(c, dest)
    with Session(c.engine) as db:
        assert arc.cycle(db)["ok"]
    assert [p.name for p in (dest / "backups").iterdir()] == ["nodus-20261004-030000-auto.tar.gz"]
    (dest / "backups" / "nodus-20261004-030000-auto.tar.gz").write_bytes(b"changed")
    with Session(c.engine) as db:
        arc.cycle(db)
    assert (dest / "backups" / "nodus-20261004-030000-auto.tar.gz").read_bytes() == b"changed"


def test_rsync_mode_uses_runner(env):
    c, rec, _ = env
    add_recordings(c.engine, rec, ["a.wav", "b.wav"])
    setting(c, "archive.host", "nas.lan")
    setting(c, "archive.module", "pbx")
    setting(c, "archive.user", "nodus")
    setting(c, "archive.mode", "rsync")
    setting(c, "archive.enabled", True)
    calls = []

    def run(args, files):
        calls.append((args, files))
        return 0

    with Session(c.engine) as db:
        out = arc.cycle(db, run)
    assert out["ok"] and out["sent"] == 2
    args, files = calls[0]
    assert args[-1] == "rsync://nodus@nas.lan/pbx/" and sorted(files.split()) == ["a.wav", "b.wav"]
    assert statuses(c.engine) == {"a.wav": "archived", "b.wav": "archived"}
    add_recordings(c.engine, rec, ["c.wav"])
    with Session(c.engine) as db:
        out = arc.cycle(db, lambda a, f: 23)
    assert out["ok"] is False and "23" in out["error"]
    assert statuses(c.engine)["c.wav"] == "none"


def test_settings_validation(admin):
    assert admin.put("/api/settings", json={"values": {"archive.enabled": True}}).status_code == 422
    assert admin.put("/api/settings/archive.path", json={"value": "/mnt/../etc"}).status_code == 422
    assert admin.put("/api/settings/archive.path", json={"value": "mnt/nas"}).status_code == 422
    assert admin.put("/api/settings/archive.host", json={"value": "nas lan;x"}).status_code == 422
    assert admin.put("/api/settings/archive.mode", json={"value": "ftp"}).status_code == 422
    assert admin.put("/api/settings/archive.sync_seconds", json={"value": 5}).status_code == 422
    r = admin.put(
        "/api/settings", json={"values": {"archive.path": "/mnt/nas", "archive.enabled": True}}
    )
    assert r.status_code == 200


def test_api_state_and_test(env):
    c, rec, dest = env
    add_recordings(c.engine, rec, ["a.wav"])
    s = c.get("/api/archive").json()
    assert s["enabled"] is False and s["pending"] == 1 and s["archived"] == 0 and s["last"] is None
    setting(c, "archive.path", str(dest))
    r = c.post("/api/archive/test").json()
    assert r["ok"] and "доступна" in r["note"]
    setting(c, "archive.path", "/nonexistent-nas")
    r = c.post("/api/archive/test").json()
    assert r["ok"] is False and "недоступна" in r["note"]
    setting(c, "archive.path", str(dest))
    setting(c, "archive.enabled", True)
    with Session(c.engine) as db:
        arc.cycle(db)
    s = c.get("/api/archive").json()
    assert s["archived"] == 1 and s["pending"] == 0 and s["last"]["ok"] is True
    with Session(c.engine) as db:
        assert "archive_tested" in set(db.scalars(sa.select(AuditLog.action)))


def test_api_needs_permission(client):
    assert client.get("/api/archive").status_code == 401
    make_user(client.engine, "op")
    from tests.helpers import login

    login(client, "op")
    assert client.get("/api/archive").status_code == 403
    assert client.post("/api/archive/test").status_code == 403


def test_event_model_untouched(client):
    with Session(client.engine) as db:
        assert db.scalar(sa.select(sa.func.count()).select_from(Event)) == 0
