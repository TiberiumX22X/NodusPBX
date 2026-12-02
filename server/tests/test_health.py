import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from nodus import events_service
from nodus import health_service as hs
from nodus import transcribe_service as ts
from nodus.models import Event


@pytest.fixture(autouse=True)
def _clean():
    hs._bad.clear()
    hs._task_fails.clear()
    hs._db_down_since[0] = None
    hs._db_stable[0] = 0
    yield


def events(engine, code):
    with Session(engine) as db:
        return list(db.scalars(select(Event).where(Event.code == code).order_by(Event.id)))


def test_task_event_after_three_failures_and_closes(migrated_engine):
    e = migrated_engine
    boom = RuntimeError("нет связи\nвторая строка")
    hs.task_failed(e, "disk", boom)
    hs.task_failed(e, "disk", boom)
    assert events(e, "task_failed") == []
    hs.task_failed(e, "disk", boom)
    (ev,) = events(e, "task_failed")
    assert ev.level == "error" and ev.dedupe_key == "disk" and ev.resolved_at is None
    assert "Контроль диска" in ev.title and "нет связи" in ev.title
    assert "вторая строка" not in ev.title
    hs.task_failed(e, "disk", boom)
    assert events(e, "task_failed")[0].count == 2
    hs.task_ok(e, "disk")
    assert events(e, "task_failed")[0].resolved_at is not None


def test_task_success_resets_counter(migrated_engine):
    e = migrated_engine
    hs.task_failed(e, "quality", ValueError("x"))
    hs.task_failed(e, "quality", ValueError("x"))
    hs.task_ok(e, "quality")
    hs.task_failed(e, "quality", ValueError("x"))
    assert events(e, "task_failed") == []


def fake_units(monkeypatch, **states):
    def unit_state(unit):
        return states.get(unit)

    monkeypatch.setattr(hs, "unit_state", unit_state)


def up():
    return {"ActiveState": "active", "UnitFileState": "enabled", "NRestarts": "0"}


def down():
    return {
        "ActiveState": "failed",
        "UnitFileState": "enabled",
        "ExecMainStatus": "11",
        "Result": "signal",
    }


def test_service_down_needs_two_polls_and_resolves(migrated_engine, monkeypatch):
    fake_units(monkeypatch, asterisk=down(), nodus=up(), **{"nodus-agi": up()})
    with Session(migrated_engine) as db:
        ts.agi_beat(db)
        hs.check_services(db, "nodus")
        db.commit()
    assert events(migrated_engine, "service_down") == []
    with Session(migrated_engine) as db:
        hs.check_services(db, "nodus")
        db.commit()
    (ev,) = events(migrated_engine, "service_down")
    assert ev.dedupe_key == "asterisk" and "Asterisk" in ev.title and "11" in ev.title
    fake_units(monkeypatch, asterisk=up(), nodus=up(), **{"nodus-agi": up()})
    with Session(migrated_engine) as db:
        hs.check_services(db, "nodus")
        db.commit()
    assert events(migrated_engine, "service_down")[0].resolved_at is not None


def test_absent_or_disabled_service_ignored_and_self_skipped(migrated_engine, monkeypatch):
    off = {"ActiveState": "inactive", "UnitFileState": "disabled"}
    fake_units(monkeypatch, keepalived=off, asterisk=None, nodus=down(), **{"nodus-agi": up()})
    with Session(migrated_engine) as db:
        ts.agi_beat(db)
        for _ in range(3):
            hs.check_services(db, "nodus")
        db.commit()
    assert events(migrated_engine, "service_down") == []


def test_agi_hung_when_beat_is_stale(migrated_engine, monkeypatch, fake_clock):
    fake_units(monkeypatch, asterisk=up(), nodus=up(), **{"nodus-agi": up()})
    with Session(migrated_engine) as db:
        ts.agi_beat(db)
        db.commit()
    fake_clock.advance(hs.HUNG_SECONDS + 60)
    with Session(migrated_engine) as db:
        hs.check_services(db, "nodus")
        db.commit()
    (ev,) = events(migrated_engine, "service_hung")
    assert ev.resolved_at is None
    with Session(migrated_engine) as db:
        ts.agi_beat(db)
        hs.check_services(db, "nodus")
        db.commit()
    assert events(migrated_engine, "service_hung")[0].resolved_at is not None


def test_database_outage_reported_after_recovery(migrated_engine, fake_clock):
    class Broken:
        def connect(self):
            raise OSError("нет соединения")

    assert hs.check_database(Broken()) is False
    fake_clock.advance(300)
    assert events(migrated_engine, "database_outage") == []
    assert hs.check_database(migrated_engine) is True
    (ev,) = events(migrated_engine, "database_outage")
    assert ev.level == "error" and "5 мин" in ev.title and ev.resolved_at is None
    for _ in range(hs.DB_STABLE_POLLS):
        hs.check_database(migrated_engine)
    assert events(migrated_engine, "database_outage")[0].resolved_at is not None


# ---------- помощник, защита, расшифровка, время ----------


@pytest.fixture()
def helper(tmp_path, monkeypatch):
    st = tmp_path / "st"
    st.mkdir()
    (tmp_path / "req").mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(tmp_path / "req"))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(st / "status.json"))
    monkeypatch.setattr(hs.firewall_service, "nft_present", lambda: True)

    def put(name, **data):
        (st / name).write_text(__import__("json").dumps(data))

    return put


def run_helper(engine):
    with Session(engine) as db:
        hs.check_helper(db)
        db.commit()


def test_failed_helper_job_reported_once_and_resolved(migrated_engine, helper):
    helper(
        "status.json",
        state="failed",
        action="update",
        at="2026-10-12T05:00:00+00:00",
        message="не хватает места",
    )
    run_helper(migrated_engine)
    run_helper(migrated_engine)  # тот же итог второй раз — без повтора
    (ev,) = events(migrated_engine, "apply_failed")
    assert ev.count == 1 and ev.level == "error"
    assert "Обновление станции" in ev.title and "не хватает места" in ev.title
    helper("status.json", state="ok", action="update", at="2026-10-12T06:00:00+00:00")
    run_helper(migrated_engine)
    assert events(migrated_engine, "apply_failed")[0].resolved_at is not None


def test_firewall_auto_rollback_event_and_manual_is_silent(migrated_engine, helper):
    helper("firewall.json", state="rolled_back", rolled_back_at=100, message="Снято вручную")
    run_helper(migrated_engine)
    assert events(migrated_engine, "fw_rolled_back") == []
    helper(
        "firewall.json",
        state="rolled_back",
        rolled_back_at=200,
        message="Подтверждения не было, правила сняты",
    )
    run_helper(migrated_engine)
    (ev,) = events(migrated_engine, "fw_rolled_back")
    assert ev.level == "warning" and "сетевой защиты" in ev.title
    helper("firewall.json", state="confirmed")
    run_helper(migrated_engine)
    assert events(migrated_engine, "fw_rolled_back")[0].resolved_at is not None


def test_network_change_rolled_back_event(migrated_engine, helper):
    helper(
        "netchange.json",
        state="rolled_back",
        rolled_back_at=5,
        message="Подтверждения не было, настройки возвращены",
    )
    run_helper(migrated_engine)
    (ev,) = events(migrated_engine, "net_rolled_back")
    assert "настроек сети" in ev.title


def test_firewall_enabled_without_nftables(migrated_engine, helper, monkeypatch):
    monkeypatch.setattr(hs.firewall_service, "nft_present", lambda: False)
    with migrated_engine.begin() as c:
        c.execute(
            __import__("sqlalchemy").text(
                "UPDATE settings SET value='true' WHERE key='firewall.enabled'"
            )
        )
    run_helper(migrated_engine)
    (ev,) = events(migrated_engine, "fw_no_nft")
    assert ev.level == "error" and ev.resolved_at is None
    monkeypatch.setattr(hs.firewall_service, "nft_present", lambda: True)
    run_helper(migrated_engine)
    assert events(migrated_engine, "fw_no_nft")[0].resolved_at is not None


def test_transcribe_failure_streak_and_recovery(migrated_engine, tmp_path):
    from nodus.models import Cdr, Recording, Transcript

    def boom(path, model):
        raise RuntimeError("модель сломана\nподробности")

    with Session(migrated_engine) as db:
        db.execute(__import__("sqlalchemy").text(
            "UPDATE settings SET value=to_jsonb(CAST(:d AS text)) WHERE key='recordings.dir'"),
            {"d": str(tmp_path)})  # fmt: skip
        for i in range(3):
            (tmp_path / f"{i}.wav").write_bytes(b"RIFF")
            cdr = Cdr(direction="inbound", caller="1", callee="2", billsec=30)
            db.add(cdr)
            db.flush()
            rec = Recording(cdr_id=cdr.id, node="n", path=str(tmp_path / f"{i}.wav"), format="wav")
            db.add(rec)
            db.flush()
            row = Transcript(recording_id=rec.id)
            db.add(row)
            ts._process(db, row, rec, boom)
            db.commit()
            if i < 2:
                assert events(migrated_engine, "transcribe_failing") == []
    (ev,) = events(migrated_engine, "transcribe_failing")
    assert "3 записей подряд" in ev.title and "модель сломана" in ev.title
    assert "подробности" not in ev.title
    with Session(migrated_engine) as db:  # успешная расшифровка закрывает событие
        cdr = Cdr(direction="inbound", caller="1", callee="2", billsec=30)
        db.add(cdr)
        db.flush()
        (tmp_path / "ok.wav").write_bytes(b"RIFF")
        rec = Recording(cdr_id=cdr.id, node="n", path=str(tmp_path / "ok.wav"), format="wav")
        db.add(rec)
        db.flush()
        row = Transcript(recording_id=rec.id)
        db.add(row)
        ts._process(db, row, rec, lambda p, m: "текст")
        db.commit()
    assert events(migrated_engine, "transcribe_failing")[0].resolved_at is not None


def test_transcribe_not_ready_event(migrated_engine, monkeypatch):
    monkeypatch.setattr(ts, "has_vosk", lambda: False)
    with Session(migrated_engine) as db:
        db.execute(
            __import__("sqlalchemy").text(
                "UPDATE settings SET value='true' WHERE key='transcribe.enabled'"
            )
        )
        hs.check_transcribe(db)
        db.commit()
    (ev,) = events(migrated_engine, "transcribe_not_ready")
    assert "vosk" in ev.title
    with Session(migrated_engine) as db:
        db.execute(
            __import__("sqlalchemy").text(
                "UPDATE settings SET value='false' WHERE key='transcribe.enabled'"
            )
        )
        hs.check_transcribe(db)
        db.commit()
    assert events(migrated_engine, "transcribe_not_ready")[0].resolved_at is not None


def test_time_checks(migrated_engine, monkeypatch):
    td = {"known": True, "ntp_enabled": True, "synchronized": True, "timezone": "UTC"}
    monkeypatch.setattr(hs.os_service, "timedate", lambda: dict(td))
    monkeypatch.setattr(hs.os_service, "clock_offset", lambda: 0.01)
    hs._time_bad[0] = 0

    def run():
        with Session(migrated_engine) as db:
            hs.check_time(db)
            db.commit()

    run()
    assert events(migrated_engine, "time_unsynced") == []
    td["ntp_enabled"] = False
    run()
    assert "выключена" in events(migrated_engine, "time_unsynced")[0].title
    td["ntp_enabled"] = True
    run()
    assert events(migrated_engine, "time_unsynced")[0].resolved_at is not None
    monkeypatch.setattr(hs.os_service, "clock_offset", lambda: 42.0)
    run()
    ev = events(migrated_engine, "time_unsynced")[-1]
    assert "42 с" in ev.title and ev.resolved_at is None
    td["known"] = False  # нет timedatectl — молчим
    run()
    td.update(known=True, synchronized=False)
    monkeypatch.setattr(hs.os_service, "clock_offset", lambda: None)
    hs._time_bad[0] = 0
    for _ in range(hs.TIME_BAD_POLLS):
        run()
    assert any("15 минут" in e.title for e in events(migrated_engine, "time_unsynced"))


# ---------- падения служб и светофор ----------


def test_crash_event_on_restart_growth_and_quiet_close(migrated_engine, monkeypatch, fake_clock):
    monkeypatch.setattr(hs, "last_exit_reason", lambda unit: "killed, 11/SEGV")
    base = {"ActiveState": "active", "UnitFileState": "enabled"}
    others = {"nodus": dict(base), "nodus-agi": dict(base)}

    def poll(restarts):
        fake_units(monkeypatch, asterisk={**base, "NRestarts": str(restarts)}, **others)
        with Session(migrated_engine) as db:
            ts.agi_beat(db)
            hs.check_services(db, "nodus")
            db.commit()

    hs._restarts.clear()
    poll(0)
    poll(0)
    assert events(migrated_engine, "service_crashed") == []
    poll(1)
    (ev,) = events(migrated_engine, "service_crashed")
    assert ev.level == "error" and "SEGV" in ev.title and ev.dedupe_key == "asterisk"
    poll(2)
    assert events(migrated_engine, "service_crashed")[0].count == 2
    fake_clock.advance(hs.CRASH_QUIET_HOURS * 3600 + 60)
    poll(2)
    assert events(migrated_engine, "service_crashed")[0].resolved_at is not None


def test_overview_levels(migrated_engine, monkeypatch, helper):
    monkeypatch.setattr(
        hs,
        "service_states",
        lambda: {
            "asterisk": {"title": "Asterisk", "state": "ok", "restarts": 0},
            "agi": {"title": "Фоновая служба", "state": "down", "restarts": 0},
        },
    )
    with Session(migrated_engine) as db:
        data = hs.overview(db)
    items = {i["key"]: i for i in data["items"]}
    assert items["services"]["level"] == "error" and data["level"] == "error"
    assert items["protect"]["level"] == "off" and items["cluster"]["level"] in ("off", "ok")
    assert items["events"]["level"] == "ok"
    monkeypatch.setattr(
        hs,
        "service_states",
        lambda: {"asterisk": {"title": "Asterisk", "state": "ok", "restarts": 2}},
    )
    with Session(migrated_engine) as db:
        from nodus import events_service

        events_service.emit(
            db, "disk", "disk_full", "Раздел занят на 96 %", level="error", dedupe_key="n:rec"
        )
        db.commit()
        data = hs.overview(db)
    items = {i["key"]: i for i in data["items"]}
    assert items["disk"]["level"] == "error" and "96" in items["disk"]["text"]
    assert items["services"]["level"] == "ok" and "перезапуск" in items["services"]["text"]
    assert items["events"]["level"] == "error" and data["open"] == 1


def test_overview_endpoint_requires_permission(client, fake_clock):
    from tests.helpers import login, login_admin, make_user

    assert client.get("/api/events/overview").status_code == 401
    make_user(client.engine, "ann", role="operator", password="Aa1!aaaaaaaaaa")
    login(client, "ann", "Aa1!aaaaaaaaaa")
    assert client.get("/api/events/overview").status_code == 403
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    client.cookies.clear()
    login_admin(client, fake_clock, "boss", secret)
    r = client.get("/api/events/overview")
    assert r.status_code == 200 and {"level", "items", "open"} <= set(r.json())


# ---------- кластер ----------


def cluster(monkeypatch, **fields):
    st = {
        "local": "primary",
        "peer": "standby",
        "stale": False,
        "peer_address": "10.0.0.2",
        "replication": [{"state": "streaming", "lag_bytes": 0, "replay_lag_s": 0.1}],
        "watch": True,
        "fenced": None,
    }
    st.update(fields)
    monkeypatch.setattr(hs.ha, "read_status", lambda *a, **k: st)


def run_cluster(engine):
    with Session(engine) as db:
        hs.check_cluster(db)
        db.commit()


def test_cluster_peer_lost_after_two_polls_and_resolves(migrated_engine, monkeypatch):
    hs._peer_bad[0] = 0
    cluster(monkeypatch, peer=None, replication=[])
    run_cluster(migrated_engine)
    assert events(migrated_engine, "ha_peer_lost") == []
    run_cluster(migrated_engine)
    (ev,) = events(migrated_engine, "ha_peer_lost")
    assert ev.level == "error" and "10.0.0.2" in ev.title and ev.source == "ha"
    cluster(monkeypatch)
    run_cluster(migrated_engine)
    assert events(migrated_engine, "ha_peer_lost")[0].resolved_at is not None


def test_cluster_replication_not_streaming_and_lag(migrated_engine, monkeypatch):
    hs._peer_bad[0] = 0
    cluster(monkeypatch, replication=[])
    run_cluster(migrated_engine)
    (ev,) = events(migrated_engine, "ha_replication_lag")
    assert ev.level == "error" and "не работает" in ev.title
    cluster(
        monkeypatch,
        replication=[{"state": "streaming", "lag_bytes": 200 * 1024 * 1024, "replay_lag_s": 5}],
    )
    run_cluster(migrated_engine)
    ev = events(migrated_engine, "ha_replication_lag")[0]
    assert ev.level == "error" and ev.count == 2  # уровень не снижается, пока событие открыто
    cluster(monkeypatch)
    run_cluster(migrated_engine)
    assert events(migrated_engine, "ha_replication_lag")[0].resolved_at is not None


def test_cluster_closes_old_ha_events_when_healthy_and_skips_standby(
    migrated_engine, monkeypatch, fake_clock
):
    from nodus import events_service

    hs._peer_bad[0] = 0
    with Session(migrated_engine) as db:
        for code in ("ha_split", "ha_watch", "ha_promote"):
            events_service.emit(db, "ha", code, "x", level="error")
        db.commit()
    cluster(monkeypatch, local="standby", peer=None)  # на резервном ничего не делаем
    run_cluster(migrated_engine)
    assert events(migrated_engine, "ha_peer_lost") == []
    cluster(monkeypatch)
    run_cluster(migrated_engine)
    assert events(migrated_engine, "ha_split")[0].resolved_at is not None
    assert events(migrated_engine, "ha_watch")[0].resolved_at is not None
    assert events(migrated_engine, "ha_promote")[0].resolved_at is None  # ещё свежее
    fake_clock.advance(hs.PROMOTE_QUIET_HOURS * 3600 + 60)
    run_cluster(migrated_engine)
    assert events(migrated_engine, "ha_promote")[0].resolved_at is not None


# ---------- телефоны ----------


def phones_setup(engine, numbers, online, now_ts, **settings):
    from nodus.models import Extension, PsContact

    with Session(engine) as db:
        for n in numbers:
            db.add(Extension(number=n, name=f"Имя {n}", status="active"))
        db.flush()
        for n in online:
            db.add(
                PsContact(
                    id=f"{n};@x", endpoint=n, uri=f"sip:{n}@10.0.0.1", expiration_time=now_ts + 600
                )
            )
        for k, v in settings.items():
            db.execute(
                __import__("sqlalchemy").text(
                    "UPDATE settings SET value=CAST(:v AS jsonb) WHERE key=:k"
                ),
                {"k": k.replace("__", "."), "v": str(v)},
            )
        db.commit()


def set_online(engine, numbers, now_ts):
    from nodus.models import PsContact

    with Session(engine) as db:
        db.query(PsContact).delete()
        for n in numbers:
            db.add(
                PsContact(
                    id=f"{n};@x", endpoint=n, uri=f"sip:{n}@10.0.0.1", expiration_time=now_ts + 600
                )
            )
        db.commit()


def run_phones(engine):
    with Session(engine) as db:
        hs.check_phones(db)
        db.commit()


def test_phones_mass_drop_and_recovery(migrated_engine, fake_clock):
    hs._reg_hist.clear()
    nums = [f"10{i:02d}" for i in range(10)]
    ts = int(fake_clock.now.timestamp())
    phones_setup(migrated_engine, nums, nums, ts)
    run_phones(migrated_engine)
    assert events(migrated_engine, "phones_mass_drop") == []
    fake_clock.advance(30)
    set_online(migrated_engine, nums[:3], int(fake_clock.now.timestamp()))  # пропало 7 из 10
    run_phones(migrated_engine)
    (ev,) = events(migrated_engine, "phones_mass_drop")
    assert ev.level == "error" and "7 из 10" in ev.title
    assert events(migrated_engine, "phone_offline") == []  # отдельных событий нет
    fake_clock.advance(30)
    set_online(migrated_engine, nums, int(fake_clock.now.timestamp()))
    run_phones(migrated_engine)
    assert events(migrated_engine, "phones_mass_drop")[0].resolved_at is not None


def test_small_fluctuation_is_not_mass_drop(migrated_engine, fake_clock):
    hs._reg_hist.clear()
    nums = [f"20{i:02d}" for i in range(10)]
    ts = int(fake_clock.now.timestamp())
    phones_setup(migrated_engine, nums, nums, ts)
    run_phones(migrated_engine)
    fake_clock.advance(30)
    set_online(migrated_engine, nums[:8], int(fake_clock.now.timestamp()))  # 20 % < порога 30 %
    run_phones(migrated_engine)
    assert events(migrated_engine, "phones_mass_drop") == []


def test_phone_offline_only_after_it_was_seen(migrated_engine, fake_clock):
    hs._reg_hist.clear()
    ts = int(fake_clock.now.timestamp())
    phones_setup(migrated_engine, ["3001", "3002"], ["3001"], ts)  # 3002 в сети не бывал
    run_phones(migrated_engine)
    set_online(migrated_engine, [], ts)
    fake_clock.advance(7 * 3600)  # меньше порога 8 часов
    run_phones(migrated_engine)
    assert events(migrated_engine, "phone_offline") == []
    fake_clock.advance(2 * 3600)
    run_phones(migrated_engine)
    (ev,) = events(migrated_engine, "phone_offline")
    assert ev.dedupe_key == "3001" and "3001" in ev.title and ev.level == "warning"
    set_online(migrated_engine, ["3001"], int(fake_clock.now.timestamp()))
    run_phones(migrated_engine)
    assert events(migrated_engine, "phone_offline")[0].resolved_at is not None


def test_closed_offline_phone_stays_hidden_until_registration_returns(migrated_engine, fake_clock):
    hs._reg_hist.clear()
    ts = int(fake_clock.now.timestamp())
    phones_setup(migrated_engine, ["3001"], ["3001"], ts)
    run_phones(migrated_engine)
    set_online(migrated_engine, [], ts)
    fake_clock.advance(9 * 3600)
    run_phones(migrated_engine)
    (ev,) = events(migrated_engine, "phone_offline")
    with Session(migrated_engine) as db:
        events_service.close(db, db.get(Event, ev.id))
        db.commit()
    fake_clock.advance(3600)
    run_phones(migrated_engine)
    (repeat,) = events(migrated_engine, "phone_offline")
    assert repeat.id == ev.id and repeat.resolved_at is not None and repeat.suppressed
    assert "10 ч" in repeat.title
    set_online(migrated_engine, ["3001"], int(fake_clock.now.timestamp()))
    run_phones(migrated_engine)
    assert not events(migrated_engine, "phone_offline")[0].suppressed
    set_online(migrated_engine, [], int(fake_clock.now.timestamp()))
    fake_clock.advance(9 * 3600)
    run_phones(migrated_engine)
    rows = events(migrated_engine, "phone_offline")
    assert len(rows) == 2 and rows[-1].resolved_at is None


def test_closed_mass_drop_recovers_after_monitor_history_reset(migrated_engine, fake_clock):
    hs._reg_hist.clear()
    numbers = [f"40{i:02d}" for i in range(10)]
    ts = int(fake_clock.now.timestamp())
    phones_setup(migrated_engine, numbers, numbers, ts)
    run_phones(migrated_engine)
    set_online(migrated_engine, numbers[:3], ts)
    run_phones(migrated_engine)
    (ev,) = events(migrated_engine, "phones_mass_drop")
    with Session(migrated_engine) as db:
        events_service.close(db, db.get(Event, ev.id))
        db.commit()
    hs._reg_hist.clear()  # restarting the monitor must preserve condition tracking
    run_phones(migrated_engine)
    (repeat,) = events(migrated_engine, "phones_mass_drop")
    assert repeat.id == ev.id and repeat.suppressed
    set_online(migrated_engine, numbers, ts)
    run_phones(migrated_engine)
    assert not events(migrated_engine, "phones_mass_drop")[0].suppressed
    set_online(migrated_engine, numbers[:3], ts)
    run_phones(migrated_engine)
    rows = events(migrated_engine, "phones_mass_drop")
    assert len(rows) == 2 and rows[-1].resolved_at is None


def test_phone_checks_can_be_switched_off(migrated_engine, fake_clock):
    hs._reg_hist.clear()
    ts = int(fake_clock.now.timestamp())
    phones_setup(
        migrated_engine,
        ["4001"],
        ["4001"],
        ts,
        monitoring__phone_offline_minutes=0,
        monitoring__phones_drop_percent=0,
    )
    run_phones(migrated_engine)
    set_online(migrated_engine, [], ts)
    fake_clock.advance(48 * 3600)
    run_phones(migrated_engine)
    assert events(migrated_engine, "phone_offline") == []
