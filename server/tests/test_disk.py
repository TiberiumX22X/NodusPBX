from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from nodus import cdr_service as cdrs
from nodus import clock, disk_service
from nodus.models import AuditLog, Event, Recording, Setting
from tests.helpers import login_admin, make_user

NODE = cdrs.node_name()


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


class Disk:
    """Подставной диск: размер раздела и сколько занято; удаление файла освобождает место."""

    def __init__(self, total=1000, used=0):
        self.total, self.used = total, used

    def usage(self, path):
        return self.total, self.used


@pytest.fixture()
def disk(monkeypatch, client, tmp_path):
    d = Disk()
    monkeypatch.setattr(disk_service, "usage", d.usage)
    rec = tmp_path / "rec"
    rec.mkdir()
    with Session(client.engine) as db:
        db.execute(update(Setting).where(Setting.key == "recordings.dir").values(value=str(rec)))
        db.execute(
            update(Setting).where(Setting.key == "backup.dir").values(value=str(tmp_path / "bk"))
        )
        db.commit()
    d.rec_dir = rec
    return d


def set_s(client, **kv):
    with Session(client.engine) as db:
        for k, v in kv.items():
            db.execute(update(Setting).where(Setting.key == k.replace("__", ".")).values(value=v))
        db.commit()


def add_rec(client, disk, n, size, *, age_days=30, archived=False, node=NODE, write=True):
    with Session(client.engine) as db:
        cdr = cdrs.start_call(db, uniqueid=f"d{n}", direction="internal", caller="1", callee="2",
                              trunk_id=None, suspicious=False, rejected_reason=None)  # fmt: skip
        path = disk.rec_dir / f"{n}.wav"
        if write:
            path.write_bytes(b"x" * 10)
        rec = Recording(cdr_id=cdr.id, node=node, path=str(path), format="wav", size_bytes=size,
                        archive_status="archived" if archived else "none")  # fmt: skip
        db.add(rec)
        db.flush()
        rec.created_at = clock.utcnow() - timedelta(days=age_days)
        db.commit()
        return rec.id, path


def wire_removal(monkeypatch, disk, sizes):
    """Удаление файла уменьшает «занято» на размер из словаря (по имени файла)."""
    import os

    real_remove = os.remove

    def remove(p):
        real_remove(p)
        disk.used -= sizes[Path(p).name]

    monkeypatch.setattr(disk_service.os, "remove", remove)
    monkeypatch.setattr(disk_service.os.path, "getsize", lambda p: sizes[Path(p).name])


def events(client, code=None):
    with Session(client.engine) as db:
        q = select(Event).order_by(Event.id)
        if code:
            q = q.where(Event.code == code)
        return list(db.scalars(q))


def test_level_thresholds():
    assert disk_service.level_for(50, 80, 90) is None
    assert disk_service.level_for(80, 80, 90) == "warning"
    assert disk_service.level_for(90, 80, 90) == "error"


def test_check_emits_and_resolves(client, disk):
    disk.used = 850  # 85 %: предупреждение
    with Session(client.engine) as db:
        rows = disk_service.check(db)
        db.commit()
    assert {r["code"] for r in rows} >= {"recordings", "backups", "database"}
    ev = events(client, "disk_full")
    assert ev and all(e.level == "warning" for e in ev)
    disk.used = 950  # 95 %: ошибка, то же событие становится серьёзнее
    with Session(client.engine) as db:
        disk_service.check(db)
        db.commit()
    assert {e.level for e in events(client, "disk_full")} == {"error"}
    assert all(e.count == 2 for e in events(client, "disk_full"))
    disk.used = 100  # места достаточно: закрыто
    with Session(client.engine) as db:
        disk_service.check(db)
        db.commit()
    assert all(e.resolved_at is not None for e in events(client, "disk_full"))


def test_check_unavailable_partition(client, disk, monkeypatch):
    monkeypatch.setattr(disk_service, "usage", lambda p: None)
    with Session(client.engine) as db:
        rows = disk_service.check(db)
        db.commit()
    assert all(not r["available"] for r in rows)
    assert events(client, "disk_unavailable")


def test_autoclean_deletes_oldest_until_target(client, disk, monkeypatch):
    sizes = {}
    disk.used = 950
    ids = {}
    for n, age in ((1, 100), (2, 50), (3, 20), (4, 3)):
        ids[n], _ = add_rec(client, disk, n, 100, age_days=age)
        sizes[f"{n}.wav"] = 100
    wire_removal(monkeypatch, disk, sizes)
    with Session(client.engine) as db:
        out = disk_service.autoclean(db)
        db.commit()
    # 95 % -> цель 80 %: нужно убрать 150+ байт, значит две самые старые записи
    assert out["deleted"] == 2 and out["percent_before"] == 95.0 and out["percent_after"] == 75.0
    with Session(client.engine) as db:
        deleted = {
            r.id for r in db.scalars(select(Recording).where(Recording.deleted_at.is_not(None)))
        }
    assert deleted == {ids[1], ids[2]}
    assert not (disk.rec_dir / "1.wav").exists() and (disk.rec_dir / "3.wav").exists()
    with Session(client.engine) as db:
        a = db.scalars(select(AuditLog).where(AuditLog.action == "recordings_autoclean")).one()
        assert a.details["deleted"] == 2 and a.user_id is None
    assert events(client, "recordings_autoclean")


def test_autoclean_below_threshold_does_nothing(client, disk):
    disk.used = 700
    add_rec(client, disk, 1, 100)
    with Session(client.engine) as db:
        out = disk_service.autoclean(db)
        db.commit()
    assert out["ran"] is False
    assert (disk.rec_dir / "1.wav").exists()


def test_autoclean_disabled(client, disk):
    set_s(client, disk__autoclean_enabled=False)
    disk.used = 990
    add_rec(client, disk, 1, 100)
    with Session(client.engine) as db:
        assert disk_service.autoclean(db)["ran"] is False


def test_autoclean_keeps_young_and_foreign(client, disk, monkeypatch):
    sizes = {"1.wav": 100, "2.wav": 100}
    disk.used = 950
    add_rec(client, disk, 1, 100, age_days=2)  # моложе 7 суток
    add_rec(client, disk, 2, 100, age_days=90, node="other-node")  # чужая запись
    wire_removal(monkeypatch, disk, sizes)
    with Session(client.engine) as db:
        out = disk_service.autoclean(db)
        db.commit()
    assert out["deleted"] == 0
    assert (disk.rec_dir / "1.wav").exists() and (disk.rec_dir / "2.wav").exists()
    stuck = events(client, "autoclean_stuck")  # место не освободилось: ошибка
    assert stuck and stuck[0].level == "error"


def test_autoclean_prefers_archived_first(client, disk, monkeypatch):
    sizes = {"1.wav": 100, "2.wav": 100}
    disk.used = 900  # 90 %, цель 80 %: хватит одной записи
    old_plain, _ = add_rec(client, disk, 1, 100, age_days=100)  # старее, но не в архиве
    arch, _ = add_rec(client, disk, 2, 100, age_days=40, archived=True)
    wire_removal(monkeypatch, disk, sizes)
    with Session(client.engine) as db:
        out = disk_service.autoclean(db)
        db.commit()
    assert out["deleted"] == 1 and out["unarchived"] == 0
    with Session(client.engine) as db:
        assert db.get(Recording, arch).deleted_at is not None
        assert db.get(Recording, old_plain).deleted_at is None


def test_autoclean_counts_unarchived(client, disk, monkeypatch):
    sizes = {"1.wav": 300}
    disk.used = 950
    add_rec(client, disk, 1, 300, age_days=100)
    wire_removal(monkeypatch, disk, sizes)
    with Session(client.engine) as db:
        out = disk_service.autoclean(db)
        db.commit()
    assert out["deleted"] == 1 and out["unarchived"] == 1
    assert "не успели уйти" in events(client, "recordings_autoclean")[0].title


def test_missing_file_is_marked_deleted(client, disk, monkeypatch):
    sizes = {"1.wav": 0, "2.wav": 100}
    disk.used = 950
    add_rec(client, disk, 1, 0, age_days=100, write=False)  # файла уже нет
    add_rec(client, disk, 2, 100, age_days=90)
    wire_removal(monkeypatch, disk, sizes)
    monkeypatch.setattr(
        disk_service.os, "remove", lambda p: (_ for _ in ()).throw(FileNotFoundError())
    )
    with Session(client.engine) as db:
        out = disk_service.autoclean(db)
        db.commit()
    assert out["deleted"] == 2  # обе строки помечены удалёнными


def test_api_state_and_manual_autoclean(admin, disk, monkeypatch):
    disk.used = 500
    r = admin.get("/api/disk")
    assert r.status_code == 200
    body = r.json()
    names = {p["code"] for p in body["partitions"]}
    assert {"recordings", "backups"} <= names
    assert body["warn_percent"] == 80 and body["autoclean_enabled"] is True
    assert admin.post("/api/disk/autoclean", json={}).status_code == 422  # без подтверждения
    sizes = {"1.wav": 200, "2.wav": 200}
    add_rec(admin, disk, 1, 200, age_days=60)
    add_rec(admin, disk, 2, 200, age_days=40)
    disk.used = 500  # 50 %, цель 80 %: по кнопке чистим всё равно? цель уже достигнута
    wire_removal(monkeypatch, disk, sizes)
    out = admin.post("/api/disk/autoclean", json={"confirm": True})
    assert out.status_code == 200 and out.json()["deleted"] == 0
    set_s(admin, disk__autoclean_target_percent=30)
    out = admin.post("/api/disk/autoclean", json={"confirm": True}).json()
    assert out["deleted"] == 1 and out["percent_after"] == 30.0
    with Session(admin.engine) as db:
        a = db.scalars(select(AuditLog).where(AuditLog.action == "recordings_autoclean")).one()
        assert a.user_id is not None


def test_api_requires_permission(client, fake_clock):
    assert client.get("/api/disk").status_code == 401
    make_user(client.engine, "op", role="operator")
    from tests.helpers import login

    login(client, "op")
    assert client.post("/api/disk/autoclean", json={"confirm": True}).status_code in (401, 403)


def test_settings_validation(admin):
    ok = admin.put(
        "/api/settings", json={"values": {"disk.warn_percent": 70, "disk.critical_percent": 85}}
    )
    assert ok.status_code == 200
    bad = admin.put("/api/settings", json={"values": {"disk.warn_percent": 95}})
    assert bad.status_code == 422  # предупреждение не может быть выше ошибки
    bad = admin.put("/api/settings", json={"values": {"disk.autoclean_target_percent": 95}})
    assert bad.status_code == 422
    bad = admin.put("/api/settings", json={"values": {"disk.db_path": "relative/path"}})
    assert bad.status_code == 422
    assert admin.put("/api/settings", json={"values": {"disk.db_path": ""}}).status_code == 200
