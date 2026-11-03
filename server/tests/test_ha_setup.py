import json

import pytest
from sqlalchemy.orm import Session

from nodus import ha_params
from nodus import join_package as jp
from nodus.ha import HaError
from nodus.models import AuditLog
from tests.helpers import login_admin, make_user


@pytest.fixture()
def env(client, fake_clock, tmp_path, monkeypatch):
    req, st = tmp_path / "req", tmp_path / "state"
    req.mkdir()
    st.mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(st / "status.json"))
    monkeypatch.setenv("NODUS_HA_CONF", str(tmp_path / "ha.conf"))
    monkeypatch.setenv("NODUS_HA_STATUS", str(tmp_path / "status.json"))
    monkeypatch.setenv("NODUS_ENV_FILE", str(tmp_path / "nodus.env"))
    (tmp_path / "nodus.env").write_text("NODUS_SECRET_KEY=k1\nNODUS_DB_PASSWORD=pw\n")
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.req, client.tmp = req, tmp_path
    return client


CREATE = {"node_name": "pbx1", "self_address": "10.0.0.1", "peer_address": "10.0.0.2",
          "vip": "10.0.0.10", "interface": "eth0", "watch": "10.0.0.254"}  # fmt: skip


def request(env):
    return json.loads((env.req / "request").read_text())


def configure(env, role=None, peer=None):
    (env.tmp / "ha.conf").write_text(
        "node_name=pbx1\nself_address=10.0.0.1\npeer_address=10.0.0.2\nvip=10.0.0.10\n"
        "interface=eth0\nvip_prefix=24\nvrrp_id=51\npriority=150\nauth_pass=ab12cd34\nwatch=\n"
    )
    if role:
        (env.tmp / "status.json").write_text(json.dumps({"local": role, "peer": peer}))


def test_setup_info_unconfigured(env):
    i = env.get("/api/nodes/ha/setup").json()
    assert i["configured"] is False and i["helper"] is True and i["conf"] is None
    assert "auth_pass" not in json.dumps(i)


def test_create_writes_params_privately_and_requests(env):
    r = env.post("/api/nodes/ha/create", json=CREATE)
    assert r.status_code == 202, r.text
    assert request(env) == {"action": "ha-create"}
    f = env.req / "files" / "ha.json"
    d = json.loads(f.read_text())
    assert d["priority"] == 150 and len(d["auth_pass"]) == 8 and d["vip"] == "10.0.0.10"
    assert (f.stat().st_mode & 0o777) == 0o600


@pytest.mark.parametrize("bad", [{"vip": "10.0.0.1"}, {"interface": "a b"}, {"self_address": "x"},
                                 {"node_name": "имя"}])  # fmt: skip
def test_create_validates(env, bad):
    assert env.post("/api/nodes/ha/create", json=CREATE | bad).status_code == 422
    assert not (env.req / "request").exists()


def test_create_refused_when_pair_is_working(env):
    configure(env, "primary", "standby")
    assert env.post("/api/nodes/ha/create", json=CREATE).status_code == 409


def test_create_again_allowed_when_pair_not_connected(env):
    configure(env)  # параметры записаны, но настройка не дошла до конца: сосед не отвечает
    assert env.post("/api/nodes/ha/create", json=CREATE).status_code == 202
    (env.req / "request").unlink()  # прошлый запрос помощник уже забрал
    configure(env, "primary", "down")
    assert env.post("/api/nodes/ha/create", json=CREATE).status_code == 202


def test_package_roundtrip_and_join(env):
    configure(env)
    r = env.post("/api/nodes/ha/package", json={"passphrase": "короткая"})  # 8 символов
    assert r.status_code == 200 and b"NODUS_SECRET_KEY" not in r.content  # зашифровано
    blob = r.content
    assert env.post("/api/nodes/ha/package", json={"passphrase": "123"}).status_code == 422
    # «второй узел»: пары ещё нет
    (env.tmp / "ha.conf").unlink()
    up = env.put(
        "/api/nodes/ha/package", content=blob, headers={"Content-Type": "application/octet-stream"}
    )
    assert up.status_code == 200
    body = {"passphrase": "неверная-фраза", "node_name": "pbx2", "self_address": "10.0.0.2",
            "interface": "eth0"}  # fmt: skip
    assert env.post("/api/nodes/ha/join", json=body).status_code == 422
    r = env.post("/api/nodes/ha/join", json=body | {"passphrase": "короткая"})
    assert r.status_code == 202, r.text
    assert request(env) == {"action": "ha-join"}
    d = json.loads((env.req / "files" / "ha.json").read_text())
    assert d["peer_address"] == "10.0.0.1" and d["priority"] == 100 and d["auth_pass"] == "ab12cd34"
    assert "NODUS_SECRET_KEY=k1" in d["env"]
    assert not (env.req / "files" / "join.pkg").exists()


def test_join_priority_must_be_lower_and_package_required(env):
    body = {"passphrase": "короткая", "node_name": "pbx2", "self_address": "10.0.0.2",
            "interface": "eth0"}  # fmt: skip
    assert env.post("/api/nodes/ha/join", json=body).status_code == 409
    configure(env)
    blob = env.post("/api/nodes/ha/package", json={"passphrase": "короткая"}).content
    (env.tmp / "ha.conf").unlink()
    env.put(
        "/api/nodes/ha/package", content=blob, headers={"Content-Type": "application/octet-stream"}
    )
    assert env.post("/api/nodes/ha/join", json=body | {"priority": 150}).status_code == 422


def test_upload_rejects_foreign_file(env):
    r = env.put(
        "/api/nodes/ha/package",
        content=b"hello",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert r.status_code == 422


def test_switchover_preconditions(env):
    assert env.post("/api/nodes/ha/switchover").status_code == 409  # пара не настроена
    configure(env, "standby", "primary")
    assert env.post("/api/nodes/ha/switchover").status_code == 409  # не главный
    configure(env, "primary", "down")
    assert env.post("/api/nodes/ha/switchover").status_code == 409  # резервный недоступен
    configure(env, "primary", "standby")
    assert env.post("/api/nodes/ha/switchover").status_code == 202
    assert request(env) == {"action": "ha-switchover"}


def test_follow_and_rejoin(env):
    configure(env, "standby", None)
    assert env.post("/api/nodes/ha/follow").status_code == 409
    configure(env, "down", "primary")
    assert env.post("/api/nodes/ha/rejoin", json={"wipe": False}).status_code == 422
    assert env.post("/api/nodes/ha/rejoin", json={"wipe": True}).status_code == 202
    assert request(env) == {"action": "ha-rejoin", "wipe": True}


def test_audit_written(env):
    configure(env, "primary", "standby")
    env.post("/api/nodes/ha/switchover")
    with Session(env.engine) as db:
        acts = {a.action for a in db.query(AuditLog)}
    assert "ha_switchover_started" in acts


def test_params_and_package_units():
    assert (
        ha_params.init_args({**CREATE, "priority": 100, "auth_pass": "abcd1234"})[0]
        == "--node-name=pbx1"
    )
    with pytest.raises(HaError):
        ha_params.env_text({"env": "FOO=1\n"})
    blob = jp.seal({"a": 1}, "длинная фраза")
    assert jp.open_(blob, "длинная фраза") == {"a": 1}
    with pytest.raises(jp.PackageError):
        jp.open_(blob, "другая фраза!!")


def test_sip_bind_warning_only_when_pair_has_single_node_address(env):
    from sqlalchemy import update

    from nodus.models import Setting

    def set_setting(db, key, value):
        db.execute(update(Setting).where(Setting.key == key).values(value=value))

    assert env.get("/api/nodes/ha/setup").json()["sip_bind_warning"] is None  # пара не настроена
    configure(env)
    with Session(env.engine) as db:
        set_setting(db, "network.sip_bind", "10.0.0.1")
        db.commit()
    w = env.get("/api/nodes/ha/setup").json()["sip_bind_warning"]
    assert w and "10.0.0.1" in w and "10.0.0.10" in w
    with Session(env.engine) as db:
        set_setting(db, "network.sip_bind", "0.0.0.0")  # noqa: S104
        db.commit()
    assert env.get("/api/nodes/ha/setup").json()["sip_bind_warning"] is None
