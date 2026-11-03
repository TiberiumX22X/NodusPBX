import json

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from nodus import backup_service as bs
from nodus import release as rl
from nodus.models import AuditLog
from nodus.routers import system as sysr
from tests.helpers import login, login_admin, make_user

from .test_release import make_archive

GOOD_FILES = {
    "deploy/update.sh": "#!/bin/bash\n",
    "alembic.ini": "x",
    "server/nodus/__init__.py": '__version__ = "9.9.9"\n',
    "migrations/versions/9999_future.py": "x",
    "BUILD": "NEWBUILD\n",
}


@pytest.fixture()
def env(client, fake_clock, tmp_path, monkeypatch):
    req = tmp_path / "req"
    req.mkdir()
    st = tmp_path / "state"
    st.mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(st / "status.json"))
    monkeypatch.setenv("NODUS_RELEASE_PUB", str(tmp_path / "нет.pub"))
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.req, client.st, client.tmp = req, st, tmp_path
    return client


def put(c, url, data):
    return c.put(url, content=data, headers={"Content-Type": "application/octet-stream"})


def archive_bytes(tmp, files=None, name="a.tar.gz"):
    return make_archive(tmp / name, files or GOOD_FILES).read_bytes()


def request_file(c):
    return json.loads((c.req / "request").read_text())


def test_info(env):
    i = env.get("/api/system/info").json()
    assert i["helper"] is True and i["signature_required"] is False
    assert i["job"]["state"] == "none" and i["max_upload_mb"] == 512
    assert i["staged_update"] is None and i["migration"]


def test_upload_and_start_update(env):
    r = put(env, "/api/system/update/archive", archive_bytes(env.tmp))
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["version"] == "9.9.9" and s["build"] == "NEWBUILD" and len(s["sha256"]) == 64
    assert (env.req / "files" / "update.tar.gz").is_file()
    assert env.post("/api/system/update/start", json={"sha256": "0" * 64}).status_code == 409
    r = env.post("/api/system/update/start", json={"sha256": s["sha256"]})
    assert r.status_code == 202 and r.json()["state"] == "running"
    assert request_file(env) == {"action": "update"}
    with Session(env.engine) as db:
        acts = set(db.scalars(select(AuditLog.action)))
    assert {"update_uploaded", "update_started"} <= acts


def test_garbage_archive_rejected_and_not_kept(env):
    r = put(env, "/api/system/update/archive", b"not an archive")
    assert r.status_code == 422
    assert not (env.req / "files" / "update.tar.gz").exists()


def test_empty_upload(env):
    assert put(env, "/api/system/update/archive", b"").status_code == 422


def test_too_big_upload(env):
    with env.engine.begin() as c:
        c.execute(text("UPDATE settings SET value='1'::jsonb WHERE key='update.max_upload_mb'"))
    r = put(env, "/api/system/update/archive", b"x" * (2 << 20))
    assert r.status_code == 413
    assert not list((env.req / "files").glob("update.tar.gz*"))


def test_older_schema_refused(env):
    files = {**GOOD_FILES}
    del files["migrations/versions/9999_future.py"]
    files["migrations/versions/0001_old.py"] = "x"
    r = put(env, "/api/system/update/archive", archive_bytes(env.tmp, files))
    assert r.status_code == 422 and "старше" in r.json()["detail"]


def test_foreign_archive_refused(env):
    r = put(env, "/api/system/update/archive", archive_bytes(env.tmp, {"readme": "x"}))
    assert r.status_code == 422 and "не архив NodusPBX" in r.json()["detail"]


def test_signature_required_flow(env, monkeypatch):
    rl.keygen(env.tmp / "k", env.tmp / "k.pub")
    monkeypatch.setenv("NODUS_RELEASE_PUB", str(env.tmp / "k.pub"))
    assert env.get("/api/system/info").json()["signature_required"] is True
    data = archive_bytes(env.tmp)
    s = put(env, "/api/system/update/archive", data).json()
    assert s["has_signature"] is False
    r = env.post("/api/system/update/start", json={"sha256": s["sha256"]})
    assert r.status_code == 422 and ".sig" in r.json()["detail"]
    rl.sign(env.tmp / "k", env.tmp / "a.tar.gz", env.tmp / "a.sig")
    assert (
        put(env, "/api/system/update/signature", (env.tmp / "a.sig").read_bytes()).status_code
        == 200
    )
    assert env.post("/api/system/update/start", json={"sha256": s["sha256"]}).status_code == 202


def test_signature_before_archive_refused(env):
    assert put(env, "/api/system/update/signature", b"AAAA").status_code == 409


def test_no_helper(env, monkeypatch, tmp_path):
    monkeypatch.setenv("NODUS_APPLY_DIR", str(tmp_path / "нет"))
    assert put(env, "/api/system/update/archive", b"x").status_code == 503
    assert env.post("/api/system/rollback", json={"stamp": "20261001-101010"}).status_code in (
        404,
        503,
    )


def test_running_job_blocks_new_one(env):
    s = put(env, "/api/system/update/archive", archive_bytes(env.tmp)).json()
    (env.st / "status.json").write_text(
        json.dumps({"state": "running", "action": "update", "at": "2099-01-01T00:00:00+0000"})
    )
    r = env.post("/api/system/update/start", json={"sha256": s["sha256"]})
    assert r.status_code == 409
    assert env.post("/api/network/apply").status_code == 409


def test_stale_running_job_is_reported_failed(env, fake_clock):
    (env.st / "status.json").write_text(
        json.dumps({"state": "running", "action": "update", "at": "2000-01-01T00:00:00+0000"})
    )
    j = env.get("/api/system/info").json()["job"]
    assert j["state"] == "failed" and "прервана" in j["message"]


def test_discard_staged(env):
    put(env, "/api/system/update/archive", archive_bytes(env.tmp))
    assert env.delete("/api/system/update/staged").status_code == 200
    assert env.get("/api/system/info").json()["staged_update"] is None


def test_rollback_flow(env):
    (env.st / "versions.json").write_text(json.dumps({"versions": [
        {"stamp": "20261001-101010", "version": "1", "build": None, "complete": True},
        {"stamp": "20261002-101010", "version": "1", "build": None, "complete": False}], "history": ["h"]}))  # fmt: skip
    i = env.get("/api/system/info").json()
    assert [v["stamp"] for v in i["versions"]] == ["20261001-101010", "20261002-101010"]
    assert env.post("/api/system/rollback", json={"stamp": "../../etc"}).status_code == 422
    assert env.post("/api/system/rollback", json={"stamp": "20269999-000000"}).status_code == 404
    assert (
        env.post("/api/system/rollback", json={"stamp": "20261002-101010"}).status_code == 404
    )  # неполная
    assert env.post("/api/system/rollback", json={"stamp": "20261001-101010"}).status_code == 202
    assert request_file(env) == {"action": "rollback", "stamp": "20261001-101010"}


def test_refresh_versions(env):
    assert env.post("/api/system/versions/refresh").status_code == 202
    assert request_file(env) == {"action": "list"}


@pytest.fixture()
def fake_verify(monkeypatch):
    monkeypatch.setattr(bs, "verify", lambda p: {"version": "0.0.1", "migration": "0031",
                        "created_at": "2026-10-05T10:00:00", "files": {"db.dump": "x", "nodus.env": "y"}})  # fmt: skip


def test_restore_from_listed_backup(env, fake_verify, tmp_path):
    bdir = tmp_path / "bk"
    bdir.mkdir()
    with env.engine.begin() as c:
        c.execute(text("UPDATE settings SET value = to_jsonb(CAST(:d AS text)) WHERE key='backup.dir'"),
                  {"d": str(bdir)})  # fmt: skip
    name = "nodus-20261004-030000-auto.tar.gz"
    (bdir / name).write_bytes(b"dump")
    r = env.post("/api/system/restore/stage", json={"name": name})
    assert r.status_code == 200 and r.json()["has_key"] is True
    assert (env.req / "files" / "restore.tar.gz").read_bytes() == b"dump"
    assert env.post("/api/system/restore/stage", json={"name": "../x"}).status_code == 422
    r = env.post("/api/system/restore/start", json={"restore_key": True})
    assert r.status_code == 409  # у копии нет паспорта станции
    r = env.post("/api/system/restore/start", json={"restore_key": True, "confirm_other": True})
    assert r.status_code == 202
    assert request_file(env) == {"action": "restore", "restore_key": True, "keep_station": True}


def test_restore_from_upload_and_bad_archive(env, fake_verify, monkeypatch):
    r = put(env, "/api/system/restore/archive", b"data")
    assert r.status_code == 200 and r.json()["name"] == "загружена с компьютера"
    monkeypatch.setattr(bs, "verify", lambda p: (_ for _ in ()).throw(bs.BackupError("битый")))
    r = put(env, "/api/system/restore/archive", b"data")
    assert r.status_code == 422 and "битый" in r.json()["detail"]
    assert not (env.req / "files" / "restore.tar.gz").exists()


def test_restore_without_staged(env):
    assert env.post("/api/system/restore/start", json={}).status_code == 409


def test_restore_key_requires_key_in_backup(env, monkeypatch):
    monkeypatch.setattr(bs, "verify", lambda p: {"files": {"db.dump": "x"}})
    put(env, "/api/system/restore/archive", b"data")
    assert env.post("/api/system/restore/start", json={"restore_key": True}).status_code == 422
    assert (
        env.post(
            "/api/system/restore/start", json={"restore_key": False, "confirm_other": True}
        ).status_code
        == 202
    )


def test_needs_permission(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    login(client, "op")
    for method, url in (("get", "/api/system/info"), ("post", "/api/system/versions/refresh"),
                        ("put", "/api/system/update/archive")):  # fmt: skip
        assert getattr(client, method)(url).status_code in (401, 403)


def test_current_migration_matches_repo():
    assert sysr.current_migration() >= "0031"


# ---- паспорт станции и проверка места восстановления ----------------------------------------


def _passport(env, **over):
    from nodus import station

    with Session(env.engine) as db:
        p = station.describe(db)
    return p | over


def _stage_with(env, monkeypatch, passport):
    m = {"version": "0.0.1", "migration": "0031", "created_at": "2026-10-05T10:00:00",
         "files": {"db.dump": "x"}}  # fmt: skip
    if passport is not None:
        m["station"] = passport
    monkeypatch.setattr(bs, "verify", lambda p: m)
    return put(env, "/api/system/restore/archive", b"data")


def test_same_station_needs_no_confirmation(env, monkeypatch):
    r = _stage_with(env, monkeypatch, _passport(env))
    c = r.json()["check"]
    assert c["same_station"] and c["same_nodes"] and c["blockers"] == [] and c["warnings"] == []
    assert env.post("/api/system/restore/start", json={}).status_code == 202


def test_other_station_requires_confirmation(env, monkeypatch):
    r = _stage_with(
        env, monkeypatch, _passport(env, installation_id="00000000-0000-0000-0000-000000000001")
    )
    c = r.json()["check"]
    assert c["same_station"] is False and "ДРУГОЙ станции" in c["warnings"][0]
    assert env.post("/api/system/restore/start", json={}).status_code == 409
    r = env.post("/api/system/restore/start", json={"confirm_other": True, "keep_station": True})
    assert r.status_code == 202
    assert request_file(env)["keep_station"] is True


def test_other_nodes_require_confirmation(env, monkeypatch):
    nodes = [{"name": "pbx-x", "address": "10.9.9.9"}]
    _stage_with(env, monkeypatch, _passport(env, nodes=nodes))
    assert env.post("/api/system/restore/start", json={}).status_code == 409
    assert env.post("/api/system/restore/start", json={"confirm_other": True}).status_code == 202


def test_old_copy_without_passport_requires_confirmation(env, monkeypatch):
    c = _stage_with(env, monkeypatch, None).json()["check"]
    assert c["known"] is False and c["warnings"]
    assert env.post("/api/system/restore/start", json={}).status_code == 409


def test_standby_node_blocks_restore(env, monkeypatch, tmp_path):
    f = tmp_path / "ha.json"
    f.write_text(json.dumps({"node": "pbx-b", "local": "standby"}))
    monkeypatch.setenv("NODUS_HA_STATUS", str(f))
    r = _stage_with(env, monkeypatch, _passport(env))
    assert r.json()["check"]["blockers"]
    r = env.post("/api/system/restore/start", json={"confirm_other": True})
    assert r.status_code == 409 and "резервный" in r.json()["detail"]


def test_station_save_load_keeps_nodes_and_network(env, tmp_path):
    from nodus import station
    from nodus.models import InstallInfo, Node, Setting

    with Session(env.engine) as db:
        db.add(Node(name="pbx-a", address="10.0.0.1", role="active"))
        row = db.scalar(select(Setting).where(Setting.key == "sip.udp_port"))
        row.value = 5070
        iid = db.scalar(select(InstallInfo)).installation_id
        db.commit()
        station.save(db, tmp_path / "s.json")
        # «восстановление» принесло чужое
        db.execute(text("DELETE FROM nodes"))
        db.add(Node(name="чужой", address="1.1.1.1"))
        db.scalar(select(Setting).where(Setting.key == "sip.udp_port")).value = 5060
        db.scalar(select(InstallInfo)).installation_id = "00000000-0000-0000-0000-000000000002"
        db.commit()
        station.load(db, tmp_path / "s.json")
        assert [(n.name, n.role) for n in db.scalars(select(Node))] == [("pbx-a", "active")]
        assert db.scalar(select(Setting).where(Setting.key == "sip.udp_port")).value == 5070
        assert db.scalar(select(InstallInfo)).installation_id == iid


def test_app_root_prefers_env_then_workdir(tmp_path, monkeypatch):
    """У установленной станции пакет лежит в venv: папку программы берём из окружения или рабочей папки."""
    from nodus.routers import system as sysr

    (tmp_path / "migrations" / "versions").mkdir(parents=True)
    (tmp_path / "migrations" / "versions" / "0034_x.py").write_text("")
    (tmp_path / "BUILD").write_text("b1\n")
    monkeypatch.delenv("NODUS_APP_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    assert sysr.app_root() == tmp_path
    assert sysr.current_migration() == "0034" and sysr.current_build() == "b1"
    other = tmp_path / "other"
    other.mkdir()
    monkeypatch.setenv("NODUS_APP_DIR", str(other))
    assert sysr.app_root() == other


def test_kept_update_is_offered_for_the_second_node(env):
    assert env.get("/api/system/info").json()["kept_update"] is None
    assert env.get("/api/system/update/kept/archive").status_code == 404
    # помощник (root) положил копию установленного обновления рядом с состоянием
    data = archive_bytes(env.tmp)
    (env.st / "kept-update.tar.gz").write_bytes(data)
    (env.st / "kept-update.sig").write_bytes(b"sig")
    k = env.get("/api/system/info").json()["kept_update"]
    assert k["version"] == "9.9.9" and k["has_signature"] is True and len(k["sha256"]) == 64
    r = env.get("/api/system/update/kept/archive")
    assert r.status_code == 200 and r.content == data
    assert env.get("/api/system/update/kept/signature").content == b"sig"
    assert env.get("/api/system/update/kept/../../etc").status_code in (404, 405)
    with Session(env.engine) as db:
        assert "update_kept_downloaded" in set(db.scalars(select(AuditLog.action)))


def test_kept_update_needs_permission(env):
    env.post("/api/auth/logout")
    assert env.get("/api/system/update/kept/archive").status_code == 401


def test_files_dir_gets_private_mode(env):
    d = env.req / "files"
    d.mkdir(mode=0o755)
    put(env, "/api/system/update/archive", archive_bytes(env.tmp))
    assert (d.stat().st_mode & 0o777) == 0o700
