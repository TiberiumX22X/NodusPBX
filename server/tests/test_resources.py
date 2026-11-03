# ruff: noqa: F811
import os
import tracemalloc
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import clock
from nodus import resource_service as rs
from nodus import sipguard_service as sg
from nodus.models import Event, ResourceSample
from tests.helpers import login, make_user
from tests.test_media import admin  # noqa: F401


def fake_proc(tmp_path, pid, rss_kb, threads=4, fds=3):
    d = tmp_path / str(pid)
    (d / "fd").mkdir(parents=True)
    for i in range(fds):
        (d / "fd" / str(i)).write_text("")
    (d / "status").write_text(f"Name:\tx\nVmRSS:\t   {rss_kb} kB\nThreads:\t{threads}\n")


def put(db, service, hours_ago, rss_kb, fds=None):
    db.add(ResourceSample(service=service, ts=clock.utcnow() - timedelta(hours=hours_ago),
                          rss_kb=rss_kb, fds=fds, threads=2))  # fmt: skip


def test_read_proc_fake_and_real(tmp_path):
    fake_proc(tmp_path, 77, 123456, threads=9, fds=5)
    assert rs.read_proc(77, str(tmp_path)) == {"rss_kb": 123456, "threads": 9, "fds": 5}
    assert rs.read_proc(999999, str(tmp_path)) is None
    me = rs.read_proc(os.getpid())
    assert me is not None and me["rss_kb"] > 1000


def test_growth_estimate():
    now = clock.utcnow()
    flat = [(now - timedelta(minutes=5 * i), 100_000) for i in range(100, 0, -1)]
    assert abs(rs.growth_mb_day(flat) or 0) < 1
    # +50 МБ за ~8 часов ≈ 150 МБ в сутки
    grow = [(now - timedelta(minutes=5 * i), 100_000 + (100 - i) * 512) for i in range(100, 0, -1)]
    g = rs.growth_mb_day(grow)
    assert g is not None and 100 < g < 200
    assert rs.growth_mb_day(grow[:5]) is None  # мало замеров


def test_growth_ignores_restart_and_model_load_step():
    now = clock.utcnow()
    # сутки ровной работы на 300 МБ, перезапуск, затем ступенька 111 -> 303 МБ (модель речи)
    old = [(now - timedelta(minutes=5 * i), 300_000) for i in range(300, 100, -1)]
    fresh = [(now - timedelta(minutes=5 * i), 111_000 if i > 99 else 303_000)
             for i in range(100, 0, -1)]  # fmt: skip
    assert abs(rs.growth_mb_day(old + fresh) or 0) < 1  # ступенька не считается утечкой
    # настоящий рост после перезапуска всё ещё виден
    leak = [(now - timedelta(minutes=5 * i), 111_000 + (100 - i) * 2048) for i in range(100, 0, -1)]
    g = rs.growth_mb_day(old + leak)
    assert g is not None and g > 300


def test_take_check_events_and_api(admin, tmp_path):
    fake_proc(tmp_path, 11, 2_000_000)  # 1953 МБ при пороге 1500
    with Session(admin.engine) as db:
        assert rs.take(db, {"nodus": 11, "agi": 12}, str(tmp_path)) == 1  # 12 нет
        rs.check(db)
        db.commit()
        ev = db.scalar(select(Event).where(Event.code == "memory_high"))
        assert ev is not None and ev.resolved_at is None
        db.add(ResourceSample(service="nodus", rss_kb=100_000))  # память вернулась в норму
        db.flush()
        rs.check(db)
        db.commit()
        assert db.scalar(select(Event).where(Event.code == "memory_high")).resolved_at is not None
    data = admin.get("/api/resources").json()["services"]
    nodus = next(s for s in data if s["service"] == "nodus")
    assert nodus["rss_mb"] > 0
    prom = admin.get("/api/metrics").text
    assert 'nodus_process_rss_bytes{service="nodus"}' in prom


def test_growth_event(admin):
    with Session(admin.engine) as db:
        for i in range(100, 0, -1):
            put(db, "agi", i * 5 / 60, 100_000 + (100 - i) * 2048)  # ≈ +200 МБ за 8 ч
        db.commit()
        rs.check(db)
        db.commit()
        ev = db.scalar(select(Event).where(Event.code == "memory_growth"))
        assert ev is not None and "утечка" in ev.title


def test_purge_and_permissions(admin):
    with Session(admin.engine) as db:
        put(db, "nodus", 24 * 20, 1000)
        put(db, "nodus", 1, 1000)
        db.commit()
        rs.purge(db)
        db.commit()
        assert rs.count(db) == 1
    assert admin.put("/api/settings/resources.keep_days", json={"value": 0}).status_code == 422
    make_user(admin.engine, "nobody", role="operator")
    admin.post("/api/auth/logout")
    assert login(admin, "nobody").status_code == 200
    assert admin.get("/api/resources").status_code == 403


def test_sipguard_counter_is_bounded():
    c = sg.Counter()
    c.MAX_ADDRESSES = 1000
    for i in range(5000):
        c.add(f"10.{i // 256 % 256}.{i % 256}.1", 300, now=float(i))
    assert len(c.hits) <= 1000
    n = len(c.hits)
    assert c.prune(300, now=1e9) == n and not c.hits


def test_counter_memory_stays_flat():
    c = sg.Counter()
    c.MAX_ADDRESSES = 2000
    tracemalloc.start()
    for i in range(3000):
        c.add(f"192.0.{i // 250}.{i % 250}", 60, now=float(i))
    base = tracemalloc.get_traced_memory()[0]
    for i in range(3000, 60000):
        c.add(f"192.1.{i // 250 % 250}.{i % 250}", 60, now=float(i))
    grown = tracemalloc.get_traced_memory()[0] - base
    tracemalloc.stop()
    assert grown < 2_000_000  # после заполнения лимита память почти не растёт
