import json
import time
from pathlib import Path

import pytest

from nodus import ha
from nodus.ha import HaConfig, HaError, Node
from tests.helpers import login_admin, make_user


class FakeShell:
    def __init__(self):
        self.calls: list[list[str]] = []

    def run(self, cmd, *, user=None, check=True, input=None):
        self.calls.append(cmd)
        return ""

    def ok(self, cmd):
        return True

    def did(self, *parts) -> bool:
        return any(all(p in " ".join(c) for p in parts) for c in self.calls)


def conf(tmp_path=None, **kw):
    base = dict(node_name="pbx1", self_address="10.0.0.1", peer_address="10.0.0.2",
                vip="10.0.0.10", interface="eth0")  # fmt: skip
    c = HaConfig(**{**base, **kw})
    return c


class Clock:
    def __init__(self):
        self.t = 1000.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


@pytest.fixture(autouse=True)
def _no_real_status_file(tmp_path, monkeypatch):
    monkeypatch.setattr(ha, "STATUS_PATH", str(tmp_path / "status.json"))
    # тесты не должны трогать настоящий каталог PostgreSQL (standby.signal остановил бы базу)
    monkeypatch.setattr(HaConfig, "data_dir", property(lambda self: str(tmp_path / "pgdata")))


def node(local, peer, c=None, watch=None, vip=False, state=None):
    n = Node(c or conf(promote_wait=0), FakeShell(), {"NODUS_REPLICATOR_PASSWORD": "x"})
    n.local_state = lambda: local
    n.peer_state = lambda: peer
    n.watch_ok = lambda: watch
    n.vip_held = lambda: vip
    n.state_path = state or "/nonexistent-dir-for-test/state.json"
    n._save_state = lambda st: n.saved.update(st) if False else None
    n.saved = {}
    n.clock = Clock()
    n.now, n.sleep = n.clock.now, n.clock.sleep
    n.uptime = lambda: 1e9  # по умолчанию сервер работает давно
    n.promote = lambda: n.sh.run(["PROMOTE"])
    n.record_roles = lambda: n.sh.run(["ROLES"])
    n.psql = lambda q, db="postgres", **kw: n.sh.run(["PSQL", q]) or ""
    return n


@pytest.mark.parametrize(
    ("event", "local", "peer", "action"),
    [
        ("master", "standby", None, ha.PROMOTE),  # главный пропал: берём работу
        ("master", "standby", "standby", ha.PROMOTE),
        ("master", "standby", "primary", ha.YIELD),  # сосед главный: адрес не нам
        ("master", "primary", None, ha.START),
        ("master", "primary", "standby", ha.START),
        ("master", "primary", "primary", ha.SPLIT),  # оба главные
        ("master", "down", None, ha.FAULT),
        ("backup", "primary", "standby", ha.STOP),
        ("backup", "standby", "primary", ha.STOP),
        ("fault", "primary", None, ha.STOP),
    ],
)
def test_decide(event, local, peer, action):
    assert ha.decide(event, local, peer) == action


def test_promote_waits_and_yields_if_primary_comes_back():
    n = node("standby", None, c=conf(promote_wait=10))
    seen = iter([None, None, "primary"])  # главный «моргнул» и вернулся
    n.peer_state = lambda: next(seen, "primary")
    assert n.on_event("master") == ha.YIELD
    assert ["PROMOTE"] not in n.sh.calls


def test_promote_after_confirmation_window():
    n = node("standby", None, c=conf(promote_wait=10))
    assert n.on_event("master") == ha.PROMOTE
    assert n.clock.t >= 1010  # ждали окно проверки


def test_on_event_promote_starts_services_in_order():
    n = node("standby", None)
    assert n.on_event("master") == ha.PROMOTE
    names = [c[-1] for c in n.sh.calls if c[:2] == ["systemctl", "start"]]
    assert names == ["nodus", "nodus-agi", "asterisk"]  # сначала портал, потом AGI, потом Asterisk
    assert ["PROMOTE"] in n.sh.calls and ["ROLES"] in n.sh.calls


def test_promote_writes_failover_event(capsys):
    n = node("standby", None)
    assert n.on_event("master") == ha.PROMOTE
    alerts = [c for c in n.sh.calls if c[0] == "PSQL" and "INTO events" in c[1]]
    assert len(alerts) == 1
    assert "ha_promote: Автопереключение" in capsys.readouterr().err


def test_on_event_yield_keeps_keepalived_as_backup():
    n = node("standby", "primary")
    assert n.on_event("master") == ha.YIELD
    assert n.sh.did("systemctl stop asterisk")
    assert n.sh.did("systemctl restart keepalived") and not n.sh.did("systemctl stop keepalived")


def test_on_event_split_stops_everything_and_release_address():
    for local, peer, action in (("primary", "primary", ha.SPLIT),):
        n = node(local, peer)
        assert n.on_event("master") == action
        assert n.sh.did("systemctl stop asterisk") and n.sh.did("systemctl stop keepalived")
        assert not n.sh.did("systemctl start")
        assert ["PROMOTE"] not in n.sh.calls
        assert any(c[0] == "PSQL" and "INTO events" in c[1] for c in n.sh.calls)


def test_on_event_backup_stops_services_only():
    n = node("standby", "primary")
    assert n.on_event("backup") == ha.STOP
    assert n.sh.did("systemctl stop nodus") and not n.sh.did("keepalived")


def test_config_roundtrip_and_validation(tmp_path):
    c = conf(watch="10.0.0.254,10.0.0.50", promote_wait=5)
    f = tmp_path / "ha.conf"
    f.write_text(c.dump())
    back = HaConfig.load(str(f))
    assert back == c
    ha.check_config(c)
    for bad in (dict(vip="не адрес"), dict(peer_address="10.0.0.1"), dict(vip_prefix=40),
                dict(interface="eth 0; rm"), dict(priority=255), dict(node_name="a b")):  # fmt: skip
        with pytest.raises(HaError):
            ha.check_config(conf(**bad))
    f.write_text("node_name=a\n")
    with pytest.raises(HaError, match="self_address"):
        HaConfig.load(str(f))


def test_keepalived_conf_has_no_placeholders_and_safe_settings():
    tpl = (Path(__file__).parents[2] / "deploy/ha/keepalived.conf.tpl").read_text()
    out = ha.keepalived_conf(conf(priority=150), tpl)
    assert "@" not in out.replace("@", "", 0) or "@" not in "".join(
        line for line in out.splitlines() if not line.lstrip().startswith("#")
    )
    for must in ("state BACKUP", "nopreempt", "priority 150", "10.0.0.10/24 dev eth0",
                 "unicast_peer", "10.0.0.2", "notify_master"):  # fmt: skip
        assert must in out


def test_prepare_postgres_is_idempotent_and_keeps_existing_hba(tmp_path, monkeypatch):
    c = conf()
    monkeypatch.setattr(HaConfig, "etc_dir", property(lambda self: str(tmp_path)))
    (tmp_path / "pg_hba.conf").write_text("local all all peer\n")
    n = Node(c, FakeShell(), {})
    assert n.prepare_postgres() is True
    assert n.prepare_postgres() is False  # второй раз ничего не меняется
    hba = (tmp_path / "pg_hba.conf").read_text()
    assert hba.startswith("local all all peer") and hba.count("BEGIN nodus-ha") == 1
    assert "host replication replicator 10.0.0.2/32 scram-sha-256" in hba
    # проверка своего состояния идёт на собственный адрес — для него тоже нужно правило
    assert f"host {c.db_name} replicator 10.0.0.1/32 scram-sha-256" in hba
    text = (tmp_path / "conf.d/nodus-ha.conf").read_text()
    assert "wal_level = replica" in text and "10.0.0.1" in text


def test_basebackup_refuses_when_peer_is_not_primary(monkeypatch):
    monkeypatch.setattr(ha, "pg_state", lambda *a, **k: "standby")
    n = Node(conf(), FakeShell(), {"NODUS_REPLICATOR_PASSWORD": "x"})
    with pytest.raises(HaError, match="копировать не с чего"):
        n.basebackup()
    assert not n.sh.calls  # данные не тронуты


def test_switchover_requires_primary_and_standby_peer():
    with pytest.raises(HaError, match="на главном"):
        node("standby", "primary").switchover()
    with pytest.raises(HaError, match="переключать некуда"):
        node("primary", None).switchover()


def test_cli_wipe_needs_confirmation(tmp_path, monkeypatch, capsys):
    f = tmp_path / "ha.conf"
    f.write_text(conf().dump())
    monkeypatch.setattr(ha, "CONF_PATH", str(f))
    (tmp_path / "e.env").write_text("A=1\n")
    monkeypatch.setattr(ha, "ENV_PATH", str(tmp_path / "e.env"))
    monkeypatch.setattr(HaConfig, "load", classmethod(lambda cls, path=None: conf()))
    assert ha.main(["rejoin"]) == 1
    assert "--yes-wipe" in capsys.readouterr().err


# ---- API ------------------------------------------------------------------------------------


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def test_nodes_api(admin, tmp_path, monkeypatch):
    f = tmp_path / "status.json"
    monkeypatch.setenv("NODUS_HA_STATUS", str(f))
    r = admin.get("/api/nodes").json()
    assert r["enabled"] is False and r["ha"] is None
    f.write_text(json.dumps({"at": int(time.time()), "node": "pbx1", "local": "primary",
                             "peer": "standby", "replication": []}))  # fmt: skip
    r = admin.get("/api/nodes").json()
    assert r["enabled"] and r["ha"]["stale"] is False and r["ha"]["node"] == "pbx1"
    f.write_text(json.dumps({"at": int(time.time()) - 120, "node": "pbx1", "local": "primary"}))
    assert admin.get("/api/nodes").json()["ha"]["stale"] is True
    f.write_text("не json")
    assert admin.get("/api/nodes").json()["enabled"] is False


def test_nodes_api_needs_login(client):
    assert client.get("/api/nodes").status_code == 401


# ---- проверка keepalived: изоляция и два главных ---------------------------------------------


def stateful(n, tmp_path):
    n.state_path = str(tmp_path / "state.json")
    n._save_state = lambda st: Path(n.state_path).write_text(json.dumps(st))
    return n


def test_watch_failure_only_notifies(tmp_path):
    """Шлюз или NAS недоступны: узел остаётся главным, службы не трогаем, пишется одно уведомление."""
    n = stateful(node("primary", "standby", watch=False), tmp_path)
    n._active = lambda s: True
    for _ in range(5):
        assert n.check() is True
    assert not n.sh.did("systemctl stop") and not n.sh.did("systemctl start")
    alerts = [c for c in n.sh.calls if c[0] == "PSQL" and "INTO events" in c[1]]
    assert len(alerts) == 1  # не чаще раза в час
    n.clock.t += 3601
    n.check()
    assert len([c for c in n.sh.calls if c[0] == "PSQL" and "INTO events" in c[1]]) == 2


def test_standby_never_depends_on_watch_addresses():
    n = node("standby", None, watch=False)
    assert n.on_event("master") == ha.PROMOTE  # шлюз не отвечает, но сосед пропал: берём работу
    assert ["PROMOTE"] in n.sh.calls


def test_check_split_keeps_vip_holder_and_stops_the_other(tmp_path):
    holder = stateful(node("primary", "primary", vip=True), tmp_path)
    holder._active = lambda s: True
    assert holder.check() is True and not holder.sh.did("systemctl stop")
    other = stateful(node("primary", "primary", vip=False), tmp_path)
    assert other.check() is False
    assert other.sh.did("systemctl stop asterisk") and other.sh.did("systemctl stop keepalived")
    assert other._state()["fenced"] == ha.SPLIT
    assert other.sh.did("pg_ctlcluster", "stop")  # вторая база тоже остановлена
    assert not holder.sh.did("pg_ctlcluster")  # у владельца адреса база работает


def test_check_ok_paths(tmp_path):
    assert stateful(node("standby", "primary"), tmp_path).check() is True
    assert stateful(node("down", None), tmp_path).check() is False
    n = stateful(node("primary", "standby", watch=True), tmp_path)
    n._active = lambda s: s != "asterisk"
    assert n.check() is False  # служба не работает


def test_watch_ok_uses_ping_and_tolerates_missing_tool():
    n = Node(conf(watch="10.0.0.254, 10.0.0.50"), FakeShell(), {})
    assert n.watch_ok() is True
    answers = {"10.0.0.254": False, "10.0.0.50": True}
    n.sh.ok = lambda cmd: answers[cmd[-1]]
    assert n.watch_ok() is True  # хватает одного
    n.sh.ok = lambda cmd: False
    assert n.watch_ok() is False
    assert Node(conf(), FakeShell(), {}).watch_ok() is None

    def no_ping(cmd):
        raise HaError("не найдена команда ping")

    n.sh.ok = no_ping
    assert n.watch_ok() is None


def test_watch_validation():
    ha.check_config(conf(watch="10.0.0.254"))
    for bad in (dict(watch="шлюз"), dict(promote_wait=500)):
        with pytest.raises(HaError):
            ha.check_config(conf(**bad))


def test_nodes_api_reports_recordings_sync(admin, tmp_path, monkeypatch):
    monkeypatch.setenv("NODUS_HA_STATUS", str(tmp_path / "none.json"))
    r = admin.get("/api/nodes").json()["recordings"]
    assert r["pending"] == 0 and r["missing"] == 0 and r["last"] is None


def test_detect_pg_version_picks_main_cluster(tmp_path):
    from nodus.ha import detect_pg_version

    assert detect_pg_version(str(tmp_path / "нет")) == "16"
    for v, cl in (("16", "test"), ("17", "main"), ("15", "main")):
        d = tmp_path / v / cl
        d.mkdir(parents=True)
        (d / "postgresql.conf").write_text("")
    assert (
        detect_pg_version(str(tmp_path)) == "17"
    )  # у 16 нет кластера main; из 15 и 17 берётся новее


def test_write_status_dir_is_readable_by_portal(tmp_path, monkeypatch):
    d = tmp_path / "run"
    d.mkdir(mode=0o700)
    n = Node(conf(), FakeShell(), {})
    monkeypatch.setattr(n, "collect", lambda local: {"local": local})
    n.write_status("primary", str(d / "status.json"))
    assert oct(d.stat().st_mode & 0o777) == "0o755"
    assert oct((d / "status.json").stat().st_mode & 0o777) == "0o644"


def test_yield_turns_into_promote_when_peer_stops_being_primary():
    """Плановое переключение: адрес приходит раньше, чем главный остановил базу."""
    n = node("standby", "primary", c=conf(promote_wait=10))
    seen = iter(["primary", None])  # через 2 с главный остановился
    n.peer_state = lambda: next(seen, None)
    assert n.on_event("master") == ha.PROMOTE
    assert ["PROMOTE"] in n.sh.calls


def test_switchover_stops_postgres_before_releasing_address():
    n = node("primary", "standby")
    n.psql = lambda q, db="postgres", **kw: "0"
    n.pg = lambda verb: n.sh.run(["PG", verb])
    n.switchover()
    calls = n.sh.calls
    assert calls.index(["PG", "stop"]) < calls.index(["systemctl", "stop", "keepalived"])


def test_record_roles_removes_placeholder_rows_for_both_addresses():
    n = node("primary", None)
    n.psql = lambda q, db="postgres", **kw: n.sh.run(["PSQL", q]) or ""
    Node.record_roles(n)
    sql = [c[1] for c in n.sh.calls if c[0] == "PSQL"]
    deletes = [q for q in sql if q.startswith("DELETE FROM nodes WHERE address")]
    assert len(deletes) == 2  # для своего адреса и для адреса соседа
    assert sql.index(deletes[1]) < sql.index(next(q for q in sql if q.startswith("INSERT")))
    assert any("ORDER BY (name LIKE 'peer-%')" in q for q in sql)  # реальное имя важнее заглушки


def test_promote_event_is_per_node():
    n = node("primary", None)
    n.psql = lambda q, db="postgres", **kw: n.sh.run(["PSQL", q, kw.get("k")]) or ""
    n.alert("master", ha.PROMOTE, "standby", None)
    n.alert("master", ha.YIELD, "standby", "primary")
    keys = [c[2] for c in n.sh.calls if c[0] == "PSQL" and c[1].startswith("INSERT")]
    assert keys == [n.c.node_name, ""]


def test_start_services_tries_all_even_if_one_fails():
    n = node("primary", None)
    orig = n.sh.run

    def run(cmd, **kw):
        orig(cmd, **kw)
        if cmd == ["systemctl", "start", "nodus"]:
            raise HaError("отменено")
        return ""

    n.sh.run = run
    with pytest.raises(HaError, match="nodus"):
        n.start_services()
    assert n.sh.did("start nodus-agi") and n.sh.did("start asterisk")


def test_vip_holder_with_stopped_services_starts_them(tmp_path):
    n = stateful(node("primary", "primary", vip=True), tmp_path)
    active = {"on": False}
    n._active = lambda s: active["on"]
    n.start_services = lambda: active.update(on=True)
    assert n.check() is True  # адрес у нас, служб не было: подняли и исправны


def test_fence_records_reason_before_stopping_keepalived(tmp_path):
    n = stateful(node("primary", "primary", vip=False), tmp_path)
    order = []
    n._save_state = lambda st: order.append("save")
    n.sh.run = lambda cmd, **kw: order.append(" ".join(cmd)) or ""
    n.fence(ha.SPLIT, "primary", "primary")
    assert order.index("save") < order.index("systemctl stop keepalived")


def test_mark_standby_writes_signal_for_reboot(tmp_path, monkeypatch):
    d = tmp_path / "data"
    d.mkdir()
    (d / "postgresql.auto.conf").write_text("x = 1\n")
    monkeypatch.setattr(HaConfig, "data_dir", property(lambda self: str(d)))
    monkeypatch.setattr(ha.shutil, "chown", lambda *a, **k: None)
    n = Node(conf(), FakeShell(), {"NODUS_REPLICATOR_PASSWORD": "pw"})
    n._mark_standby()
    assert (d / "standby.signal").exists()
    assert "primary_conninfo" in (d / "postgresql.auto.conf").read_text()


def test_cli_rejoin_keeps_old_database(tmp_path, monkeypatch):
    f = tmp_path / "ha.conf"
    f.write_text(conf().dump())
    monkeypatch.setattr(ha, "CONF_PATH", str(f))
    (tmp_path / "e.env").write_text("A=1\n")
    monkeypatch.setattr(ha, "ENV_PATH", str(tmp_path / "e.env"))
    monkeypatch.setattr(HaConfig, "load", classmethod(lambda cls, path=None: conf()))
    seen = {}
    monkeypatch.setattr(ha.RealShell, "run", lambda self, cmd, **kw: "")
    monkeypatch.setattr(Node, "stop_services", lambda self: None)
    monkeypatch.setattr(Node, "prepare_postgres", lambda self: False)
    monkeypatch.setattr(Node, "basebackup", lambda self, keep_old=False: seen.update(keep=keep_old))
    assert ha.main(["rejoin", "--yes-wipe"]) == 0
    assert seen == {"keep": True}  # HA.md обещает: старая база остаётся рядом


def test_standby_check_clears_stale_fenced_mark(tmp_path):
    n = stateful(node("standby", "primary"), tmp_path)
    n._save_state({"fenced": ha.SPLIT})
    assert n.check() is True
    assert "fenced" not in n._state()


def test_promote_closes_previous_promote_events_of_other_nodes():
    n = node("primary", None)
    sql = []
    n.psql = lambda q, db="postgres", **kw: sql.append(q) or ""
    n.alert("master", ha.PROMOTE, "standby", None)
    assert sql[0].startswith("UPDATE events SET resolved_at") and sql[1].startswith(
        "INSERT INTO events"
    )


def test_cold_start_waits_for_peer_and_yields_to_primary():
    """Оба узла включили вместе: сосед не успел загрузиться, потом поднялся главным."""
    n = node("standby", None, c=conf(promote_wait=10))
    n.uptime = lambda: 20
    seen = iter([None, None, None, "primary"])
    n.peer_state = lambda: next(seen, "primary")
    assert n.on_event("master") == ha.YIELD
    assert ["PROMOTE"] not in n.sh.calls
    assert n.clock.t >= 1000 + 9  # ждали несколько проверок, а не повысились сразу


def test_cold_start_promotes_when_peer_never_appears():
    n = node("standby", None, c=conf(promote_wait=0))
    n.uptime = lambda: 20
    assert n.on_event("master") == ha.PROMOTE
    assert n.clock.t >= 1000 + ha.BOOT_GRACE - 20  # дождались конца окна загрузки


def test_cold_start_waits_for_local_database_then_yields():
    """Одновременная загрузка: keepalived стал MASTER раньше базы — узел не объявляется неисправным."""
    n = node("down", "primary", c=conf(promote_wait=0))
    n.uptime = lambda: 20
    states = iter(["down", "down", "standby"])
    n.local_state = lambda: next(states, "standby")
    assert n.on_event("master") == ha.YIELD
    assert n.sh.did("restart", "keepalived") and not n.sh.did("stop", "keepalived")


def test_cold_start_primary_database_starts_services_after_wait():
    n = node("down", None, c=conf(promote_wait=0))
    n.uptime = lambda: 20
    states = iter(["down", "primary"])
    n.local_state = lambda: next(states, "primary")
    assert n.on_event("master") == ha.START


def test_cold_start_database_never_comes_up_is_fault():
    n = node("down", None, c=conf(promote_wait=0))
    n.uptime = lambda: 20
    assert n.on_event("master") == ha.FAULT
    assert n.clock.t >= 1000 + ha.BOOT_GRACE - 20
    assert n.sh.did("stop", "keepalived")


def test_database_down_long_after_boot_is_fault_at_once():
    n = node("down", "primary", c=conf(promote_wait=0))  # uptime по умолчанию большой
    assert n.on_event("master") == ha.FAULT
    assert n.clock.t == 1000


def _boot_node(tmp_path, peer):
    data = tmp_path / "pgdata"
    data.mkdir(exist_ok=True)
    (data / "postgresql.auto.conf").write_text("shared_buffers = 128MB\n")
    n = node("down", peer)
    n.drop_peer_slot = lambda pw, create=False: n.sh.run(["SLOT", str(create)])
    n.write_standby_conf = lambda pw: (data / "standby.signal").touch()
    n.check_follow = lambda: None
    return n, data


def test_boot_check_marks_standby_when_peer_is_primary(tmp_path):
    n, data = _boot_node(tmp_path, "primary")
    assert "резервным" in n.boot_check()
    assert (data / "standby.signal").exists() and ["SLOT", "True"] in n.sh.calls


@pytest.mark.parametrize("peer", [None, "standby", "down"])
def test_boot_check_leaves_node_alone_otherwise(tmp_path, peer):
    n, data = _boot_node(tmp_path, peer)
    assert "без изменений" in n.boot_check()
    assert not (data / "standby.signal").exists()


def test_boot_check_does_not_touch_node_that_is_already_standby(tmp_path):
    n, data = _boot_node(tmp_path, "primary")
    (data / "standby.signal").touch()
    assert n.boot_check() == "узел уже резервный"
    assert n.sh.calls == []


def test_boot_check_restarts_postgres_that_already_started_as_primary(tmp_path):
    n, data = _boot_node(tmp_path, "primary")
    n.local_state = lambda: "primary"
    n.pg = lambda action: n.sh.run(["PG", action])
    n.boot_check()
    calls = n.sh.calls
    assert calls.index(["PG", "stop"]) < calls.index(["PG", "start"])
    assert (data / "standby.signal").exists()


def test_postgresql_instances_wait_for_boot_check():
    d = Path(__file__).parents[2] / "deploy"
    drop = (d / "postgresql-ha-boot.conf").read_text()
    assert "After=nodus-ha-boot.service" in drop and "Wants=nodus-ha-boot.service" in drop
    assert "postgresql-ha-boot.conf" in (d / "lib.sh").read_text()


def test_boot_unit_runs_before_postgresql():
    unit = (Path(__file__).parents[2] / "deploy/nodus-ha-boot.service").read_text()
    assert "Before=postgresql.service" in unit and "boot-check" in unit
    assert "ConditionPathExists=@ETC@/ha.conf" in unit


def _handover_node(comment, **kw):
    n = node("standby", None, **kw)
    n.psql = lambda q, db="postgres", **k: comment if "shobj_description" in q else ""
    return n


def test_peer_handover_mark_recognised_only_when_fresh_and_from_peer():
    n = _handover_node(f"{ha.HANDOVER_TAG} pbx2 {int(1000 - 10)}")
    assert n.peer_handed_over() is True
    assert (
        _handover_node(f"{ha.HANDOVER_TAG} pbx2 {1000 - 500}").peer_handed_over() is False
    )  # старая
    assert _handover_node(f"{ha.HANDOVER_TAG} pbx1 {1000 - 1}").peer_handed_over() is False  # своя
    assert _handover_node("что-то другое").peer_handed_over() is False
    assert _handover_node("").peer_handed_over() is False


def test_promote_skips_wait_when_peer_stopped_gracefully():
    n = _handover_node(f"{ha.HANDOVER_TAG} pbx2 {1000 - 3}", c=conf(promote_wait=10))
    assert n.on_event("master") == ha.PROMOTE
    assert n.clock.t < 1003  # ждать не пришлось


def test_promote_waits_when_there_is_no_handover_mark():
    n = _handover_node("", c=conf(promote_wait=10))
    assert n.on_event("master") == ha.PROMOTE
    assert n.clock.t >= 1010


def test_mark_handover_only_on_primary_and_writes_comment():
    sent = []
    n = node("primary", "standby")
    n.psql = lambda q, db="postgres", **k: sent.append((q, k)) or ""
    assert n.mark_handover() is True
    assert "COMMENT ON DATABASE" in sent[0][0] and ha.HANDOVER_TAG in sent[0][1]["c"]
    m = node("standby", "primary")
    m.psql = lambda *a, **k: sent.append("x") or ""
    assert m.mark_handover() is False and "x" not in sent


def test_promote_clears_handover_mark():
    n = node("standby", None)
    n.on_event("master")
    assert any(c[0] == "PSQL" and "IS NULL" in c[1] for c in n.sh.calls)


def test_handover_unit_stops_before_keepalived_and_postgres():
    unit = (Path(__file__).parents[2] / "deploy/nodus-ha-handover.service").read_text()
    assert "After=postgresql.service keepalived.service" in unit
    assert "handover --if-shutting-down" in unit and "RemainAfterExit=yes" in unit


def test_collect_reports_services_only_for_primary():
    n = node("primary", "standby")
    n.psql = lambda q, db="postgres", **kw: "[]"
    assert set(n.collect("primary")["services"]) == set(ha.SERVICES)
    s = node("standby", "primary")
    s.psql = lambda q, db="postgres", **kw: ""
    assert "services" not in s.collect("standby")


CTL = """Database cluster state:               {state}
Latest checkpoint's TimeLineID:       {tli}
Latest checkpoint's REDO location:    {redo}
"""


def test_parse_controldata_and_history():
    c = ha.parse_controldata(CTL.format(state="shut down", tli=3, redo="0/5000028"))
    assert c == {"state": "shut down", "tli": 3, "redo": 0x5000028}
    assert ha.parse_history("1\t0/3000000\tno recovery target\n2\t0/4000000\tfoo\n") == {
        1: 0x3000000, 2: 0x4000000}  # fmt: skip


def test_follow_verdict():
    v = ha.follow_verdict
    hist = {2: 0x4000000}
    ok = {"state": "shut down", "tli": 2, "redo": 0x3000028}
    assert v(ok, 3, hist) is None
    assert "разошлись" in v({**ok, "redo": 0x5000000}, 3, hist)  # записал после ответвления
    assert "новее" in v({**ok, "tli": 4}, 3, hist)
    assert "разошлись" in v({**ok, "tli": 3}, 3, hist)  # оба были главными на одной линии
    assert v({**ok, "tli": 3, "state": "shut down in recovery"}, 3, hist) is None
    assert "нет линии" in v({**ok, "tli": 1}, 3, hist)
    assert "pg_controldata" in v({}, 3, hist)


def test_follow_refuses_diverged_base(monkeypatch):
    monkeypatch.setattr(ha, "pg_state", lambda *a, **k: "primary")
    n = node("down", "primary")
    n.peer_history = lambda: (3, {2: 0x4000000})
    n.local_control = lambda: {"state": "shut down", "tli": 3, "redo": 1}
    with pytest.raises(ha.HaError, match="rejoin"):
        n.follow()
    assert not any("stop" in c for c in n.sh.calls)


def test_boot_check_keeps_diverged_node_unchanged(tmp_path):
    n, data = _boot_node(tmp_path, "primary")

    def bad():
        raise ha.HaError("присоединиться без копии нельзя: x")

    n.check_follow = bad
    assert "без изменений" in n.boot_check()
    assert not (data / "standby.signal").exists()


def test_cli_without_conf_is_a_message_not_a_traceback(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ha, "CONF_PATH", str(tmp_path / "нет.conf"))
    assert ha.main(["status"]) == 0
    assert "не настроена" in capsys.readouterr().out
    assert ha.main(["check"]) == 1
    assert "не настроена" in capsys.readouterr().err
