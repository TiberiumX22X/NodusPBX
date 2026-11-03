import shutil
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from nodus import cdr_service as cdrs
from nodus import clock, recsync
from nodus.ha import HaConfig, Node, rsyncd_conf
from nodus.models import Recording, Setting


@pytest.fixture()
def env(client, tmp_path):
    mine, peer = tmp_path / "mine", tmp_path / "peer"
    mine.mkdir()
    peer.mkdir()
    with Session(client.engine) as db:
        db.execute(update(Setting).where(Setting.key == "recordings.dir").values(value=str(mine)))
        db.commit()
    return client, mine, peer


def runner(mine: Path, peer: Path, fail=False):
    """Подставной rsync: копирует файлы из списка между папками, как настоящий."""
    calls: list[tuple[list[str], str]] = []

    def run(args: list[str], files: str) -> int:
        calls.append((args, files))
        if fail:
            return 12
        src, dst = args[-2], args[-1]
        pick = lambda x: peer if x.startswith("rsync://") else Path(x)  # noqa: E731
        for rel in files.split():
            f = pick(src) / rel
            if f.is_file():
                (pick(dst) / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, pick(dst) / rel)
        return 0

    run.calls = calls  # type: ignore[attr-defined]
    return run


def add_rec(client, base: Path, n: int, *, write=True, status="local", age_days=0):
    with Session(client.engine) as db:
        cdr = cdrs.start_call(db, uniqueid=f"u{n}", direction="internal", caller="1", callee="2",
                              trunk_id=None, suspicious=False, rejected_reason=None)  # fmt: skip
        path = base / "2026" / "10" / "04" / f"{n}.wav"
        if write:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"RIFF" + bytes([n]) * 40)
        rec = Recording(cdr_id=cdr.id, node="n1", path=str(path), format="wav", size_bytes=44,
                        sync_status=status)  # fmt: skip
        db.add(rec)
        db.flush()
        if age_days:
            rec.created_at = clock.utcnow() - timedelta(days=age_days)
        db.commit()
        return rec.id, path


def status_of(client, rid):
    with Session(client.engine) as db:
        return db.get(Recording, rid).sync_status


def test_push_copies_ready_files_and_marks_synced(env):
    c, mine, peer = env
    r1, p1 = add_rec(c, mine, 1)
    r2, _ = add_rec(c, mine, 2, status="synced")  # уже отдана
    run = runner(mine, peer)
    with Session(c.engine) as db:
        assert recsync.push(db, "10.0.0.2", run) == 1
    assert (peer / "2026/10/04/1.wav").read_bytes() == p1.read_bytes()
    assert not (peer / "2026/10/04/2.wav").exists()
    assert status_of(c, r1) == "synced" and status_of(c, r2) == "synced"
    args, files = run.calls[0]
    assert "--files-from=-" in args and args[-1] == "rsync://nodus@10.0.0.2:8730/recordings/"
    assert files.split() == ["2026/10/04/1.wav"]


def test_push_failure_keeps_rows_pending(env):
    c, mine, peer = env
    r1, _ = add_rec(c, mine, 1)
    with Session(c.engine) as db, pytest.raises(RuntimeError):
        recsync.push(db, "10.0.0.2", runner(mine, peer, fail=True))
    assert status_of(c, r1) == "local"


def test_push_ignores_paths_outside_recordings_dir_and_missing_files(env, tmp_path):
    c, mine, peer = env
    outside = tmp_path / "other"
    outside.mkdir()
    r1, _ = add_rec(c, outside, 1)
    r2, _ = add_rec(c, mine, 2, write=False)
    run = runner(mine, peer)
    with Session(c.engine) as db:
        assert recsync.push(db, "10.0.0.2", run) == 0
    assert not run.calls and status_of(c, r1) == "local" and status_of(c, r2) == "local"


def test_pull_missing_after_switchover_and_lost_files(env):
    c, mine, peer = env
    got, p_got = add_rec(c, mine, 1, write=False)
    lost_old, _ = add_rec(c, mine, 2, write=False, age_days=3)
    lost_new, _ = add_rec(c, mine, 3, write=False)
    (peer / "2026/10/04").mkdir(parents=True)
    (peer / "2026/10/04/1.wav").write_bytes(b"RIFF-peer")  # у соседа этот файл есть
    with Session(c.engine) as db:
        assert recsync.pull_missing(db, "10.0.0.2", runner(mine, peer)) == (1, 1)
    assert p_got.read_bytes() == b"RIFF-peer"
    assert status_of(c, got) == "synced"
    assert status_of(c, lost_old) == "missing"  # нигде нет и давно: больше не ждём
    assert status_of(c, lost_new) == "local"  # свежая запись: возможно, ещё доедет


def test_cycle_status_file_and_error(env):
    c, mine, peer = env
    add_rec(c, mine, 1)
    with Session(c.engine) as db:
        out = recsync.cycle(db, "10.0.0.2", runner(mine, peer))
        assert out == {"ok": True, "pushed": 1, "pulled": 0, "lost": 0, "pending": 0}
        assert recsync.read_status(db)["pushed"] == 1
    add_rec(c, mine, 2)
    with Session(c.engine) as db:
        out = recsync.cycle(db, "10.0.0.2", runner(mine, peer, fail=True))
        assert out["ok"] is False and "12" in out["error"]
        assert recsync.read_status(db)["ok"] is False


def test_sweep_removes_only_files_deleted_by_primary(env):
    c, mine, _ = env
    keep, p_keep = add_rec(c, mine, 1)
    gone, p_gone = add_rec(c, mine, 2)
    with Session(c.engine) as db:
        db.get(Recording, gone).deleted_at = clock.utcnow()  # главный удалил по сроку
        db.commit()
        assert recsync.sweep(db) == 1
        assert recsync.sweep(db) == 0
    assert p_keep.exists() and not p_gone.exists() and keep


def test_rsyncd_conf_limits_access_to_peer():
    c = HaConfig("a", "10.0.0.1", "10.0.0.2", "10.0.0.10", "eth0")
    t = rsyncd_conf(c, "/var/spool/nodus/recordings")
    for must in ("port = 8730", "address = 10.0.0.1", "hosts allow = 10.0.0.2", "hosts deny = *",
                 "auth users = nodus", "path = /var/spool/nodus/recordings",
                 "secrets file = /etc/nodus/rsync.secret"):  # fmt: skip
        assert must in t


def test_setup_rsync_generates_password_once(tmp_path, monkeypatch):
    import nodus.ha as ha

    class Sh:
        def run(self, cmd, **kw):
            return str(tmp_path / "rec") + "\n" if cmd[0] == "psql" else ""

        def ok(self, cmd):
            return True

    envf = tmp_path / "nodus.env"
    envf.write_text("NODUS_SECRET_KEY=x\n")
    monkeypatch.setattr(ha.shutil, "chown", lambda *a, **k: None)
    monkeypatch.setattr(ha, "RSYNCD_UNIT_PATH", str(tmp_path / "unit"))
    c = HaConfig("a", "10.0.0.1", "10.0.0.2", "10.0.0.10", "eth0")
    n = Node(c, Sh(), {})
    assert n.setup_rsync(str(envf)) == str(tmp_path / "rec")
    first = envf.read_text()
    assert first.count("NODUS_RSYNC_PASSWORD=") == 1
    n2 = Node(c, Sh(), ha.read_env(str(envf)))
    n2.setup_rsync(str(envf))
    assert envf.read_text() == first  # пароль не менялся
    secret = tmp_path / "rsync.secret"
    assert secret.read_text().startswith("nodus:") and oct(secret.stat().st_mode)[-3:] == "600"
    assert (tmp_path / "rsyncd.conf").exists() and (tmp_path / "unit").exists()
    assert (tmp_path / "rec").is_dir()
