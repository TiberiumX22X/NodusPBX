"""Живая проверка репликации: два настоящих кластера PostgreSQL на одной машине (127.0.0.2 и .3).

Запуск: make ha-test (нужны root, PostgreSQL 16 с pg_createcluster). Проверяет копию с главного,
потоковую репликацию, аварийное переключение, возврат узла полной копией и плановое переключение.
"""

import os
import shutil
import subprocess  # noqa: S404
import time
from pathlib import Path

import pytest

from nodus import ha
from nodus.ha import HaConfig, Node, RealShell

pytestmark = pytest.mark.skipif(
    os.environ.get("NODUS_LIVE") != "1"
    or os.geteuid() != 0
    or not shutil.which("pg_createcluster"),
    reason="живой тест: NODUS_LIVE=1, root и PostgreSQL",
)
PORT = 15432
PW = "repl-test-pw"


class LiveShell(RealShell):
    """systemctl не трогаем (служб NodusPBX здесь нет); у каждого кластера свой каталог сокетов."""

    def __init__(self, sock):
        self.sock = sock

    def run(self, cmd, **kw):
        if cmd and cmd[0] == "systemctl":
            return ""
        if cmd and cmd[0] == "psql":
            cmd = [cmd[0], "-h", self.sock, *cmd[1:]]
        return super().run(cmd, **kw)


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout  # noqa: S603


def make_node(name, addr, peer):
    sh("pg_createcluster", "16", name, "-p", str(PORT))
    c = HaConfig(node_name=name, self_address=addr, peer_address=peer, vip="127.0.0.9",
                 interface="lo", pg_cluster=name, pg_port=PORT)  # fmt: skip
    sock = f"/run/postgresql-{name}"
    os.makedirs(sock, exist_ok=True)
    shutil.chown(sock, "postgres", "postgres")
    n = Node(c, LiveShell(sock), {"NODUS_REPLICATOR_PASSWORD": PW})
    n.prepare_postgres()
    with open(Path(c.etc_dir) / "conf.d" / "sock.conf", "w") as f:
        f.write(f"unix_socket_directories = '{sock}'\n")
    # соединения идут с loopback-адресов: в тесте разрешаем всю сеть 127/8
    with open(Path(c.etc_dir) / "pg_hba.conf", "a") as f:
        f.write(
            "host replication replicator 127.0.0.0/8 scram-sha-256\nhost nodus replicator 127.0.0.0/8 scram-sha-256\n"
        )  # noqa: F541
    return n


def wait(fn, what, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        try:
            v = fn()
            if v:
                return v
        except Exception:  # noqa: BLE001, S110
            pass
        time.sleep(0.5)
    raise AssertionError(f"не дождались: {what}")


@pytest.fixture()
def pair():
    a = b = None
    try:
        a = make_node("ha_a", "127.0.0.2", "127.0.0.3")
        a.pg("start")
        a.psql(f"CREATE ROLE replicator LOGIN REPLICATION PASSWORD '{PW}'")
        a.psql("CREATE DATABASE nodus")
        a.psql("GRANT CONNECT ON DATABASE nodus TO replicator")
        a.psql("CREATE TABLE t (x text)", "nodus")
        a.psql("INSERT INTO t VALUES ('до копии')", "nodus")
        b = make_node("ha_b", "127.0.0.3", "127.0.0.2")
        yield a, b
    finally:
        for name in ("ha_a", "ha_b"):
            cmd = ["pg_dropcluster", "--stop", "16", name]
            subprocess.run(cmd, capture_output=True, check=False)  # noqa: S603


def rows(n):
    return n.psql("SELECT x FROM t ORDER BY x", "nodus").split("\n")


def test_full_cycle(pair):
    a, b = pair
    assert a.local_state() == "primary" and b.peer_state() == "primary"

    # 1. резервный узел получает полную копию и догоняет
    b.basebackup()
    wait(lambda: b.local_state() == "standby", "B стал резервным")
    wait(lambda: "до копии" in rows(b), "данные скопированы")
    a.psql("INSERT INTO t VALUES ('поток')", "nodus")
    wait(lambda: "поток" in rows(b), "изменение дошло по потоку")
    st = a.collect("primary")
    assert st["peer"] == "standby" and st["replication"][0]["state"] == "streaming"
    assert b.collect("standby")["receiver"]["status"] == "streaming"
    b.write_status("standby", "/tmp/ha-status-test.json")  # noqa: S108

    # 2. авария главного: B берёт работу
    subprocess.run(["pg_ctlcluster", "16", "ha_a", "stop", "-m", "immediate"], check=True)  # noqa: S603, S607
    assert b.peer_state() is None
    assert ha.decide("master", b.local_state(), b.peer_state()) == ha.PROMOTE
    b.promote()
    b.psql("INSERT INTO t VALUES ('после аварии')", "nodus")

    # 3. прежний главный возвращается полной копией (старая база к новой не подходит)
    a.basebackup(keep_old=True)
    assert list(Path(a.c.data_dir).parent.glob("ha_a.old-*")), "прежняя база должна сохраниться"
    wait(lambda: a.local_state() == "standby", "A вернулся резервным")
    wait(lambda: "после аварии" in rows(a), "A получил изменения нового главного")
    assert "поток" in rows(a)

    # 4. плановое переключение B -> A без потери и без полной копии
    b.switchover(timeout=30)
    assert b.local_state() == "down"
    assert ha.decide("master", a.local_state(), a.peer_state()) == ha.PROMOTE
    a.promote()
    a.psql("INSERT INTO t VALUES ('после переключения')", "nodus")
    b.follow()
    wait(lambda: b.local_state() == "standby", "B следует за A")
    wait(lambda: "после переключения" in rows(b), "B получил изменения")
    assert rows(a) == rows(b)


def test_recordings_over_real_rsyncd(client, tmp_path):
    """Настоящий rsync-демон: главный отдаёт запись, новый главный докачивает недостающую."""
    from sqlalchemy import update
    from sqlalchemy.orm import Session

    from nodus import recsync
    from nodus.models import Setting
    from tests.test_recsync import add_rec, status_of

    if not shutil.which("rsync"):
        pytest.skip("нет rsync")
    mine, peer = tmp_path / "mine", tmp_path / "peer"
    mine.mkdir()
    peer.mkdir()
    secret = tmp_path / "secret"
    secret.write_text("nodus:pw123\n")
    secret.chmod(0o600)
    conf = tmp_path / "rsyncd.conf"
    port = 18730
    conf.write_text(
        f"port = {port}\naddress = 127.0.0.1\nuse chroot = no\npid file = {tmp_path}/pid\n"
        f"[recordings]\npath = {peer}\nuid = root\ngid = root\nread only = no\n"
        f"hosts allow = 127.0.0.1\nauth users = nodus\nsecrets file = {secret}\n"
    )
    daemon = subprocess.Popen(["rsync", "--daemon", "--no-detach", f"--config={conf}"])  # noqa: S603, S607
    try:
        time.sleep(1)
        with Session(client.engine) as db:
            db.execute(
                update(Setting).where(Setting.key == "recordings.dir").values(value=str(mine))
            )
            db.commit()
        r1, p1 = add_rec(client, mine, 1)
        run = recsync.real_runner("pw123")
        with Session(client.engine) as db:
            assert recsync.cycle(db, "127.0.0.1", run, port) == {
                "ok": True, "pushed": 1, "pulled": 0, "lost": 0, "pending": 0}  # fmt: skip
        assert (peer / "2026/10/04/1.wav").read_bytes() == p1.read_bytes()
        assert status_of(client, r1) == "synced"
        # неверный пароль: ошибка, строки остаются в очереди
        r2, _ = add_rec(client, mine, 2)
        with Session(client.engine) as db:
            out = recsync.cycle(db, "127.0.0.1", recsync.real_runner("wrong"), port)
        assert out["ok"] is False and status_of(client, r2) == "local"
        # переключение: файл есть только у соседа, строка 'local'
        r3, p3 = add_rec(client, mine, 3, write=False)
        (peer / "2026/10/04/3.wav").write_bytes(b"RIFF-from-peer")
        with Session(client.engine) as db:
            out = recsync.cycle(db, "127.0.0.1", run, port)
        assert out["pulled"] == 1 and p3.read_bytes() == b"RIFF-from-peer"
        assert status_of(client, r3) == "synced" and status_of(client, r2) == "synced"
    finally:
        daemon.terminate()
        daemon.wait(5)
