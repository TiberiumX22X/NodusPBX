# ruff: noqa: F811
from datetime import timedelta

from sqlalchemy.orm import Session

from nodus import clock
from nodus import wallboard_service as ws
from nodus.models import Cdr
from tests.test_dispatch import admin, mk_ext, register  # noqa: F401


def add_call(db, caller="1001", callee="1002", **kw):
    now = clock.utcnow()
    values = dict(caller=caller, callee=callee, direction="internal", started_at=now,
                  answered_at=now, ended_at=now, disposition="answered", billsec=60)
    values.update(kw)
    db.add(Cdr(**values))


def test_frequency_counts_only_answered_calls_and_actual_participants(admin, fake_clock):
    for n in ("1001", "1002", "1003"):
        mk_ext(admin, n)
    now = clock.utcnow()
    with Session(admin.engine) as db:
        add_call(db, answered_by="1003")
        add_call(db, callee="1001", billsec=10)  # Same number must not count twice.
        add_call(db, caller="79001112233", answered_by="1002", billsec=30)
        add_call(db, started_at=now - timedelta(days=8))
        add_call(db, disposition="no_answer", answered_at=None, billsec=0)
        add_call(db, disposition="in_progress", ended_at=None)
        add_call(db, started_at=now + timedelta(days=1))
        db.commit()
        data = ws.usage(db)
        assert data == {"1001": {"calls_7d": 2, "talk_seconds_7d": 70},
                        "1002": {"calls_7d": 1, "talk_seconds_7d": 30},
                        "1003": {"calls_7d": 1, "talk_seconds_7d": 60}}
        add_call(db)
        db.commit()
        assert ws.usage(db) == data  # One shared query per minute.
        fake_clock.advance(61)
        assert ws.usage(db)["1001"]["calls_7d"] == 3


def channel(number, bridge="b1", peer="", uid="u1"):
    return {"Channel": f"PJSIP/{number}-0000001a", "BridgeId": bridge,
            "ChannelStateDesc": "Up", "ConnectedLineNum": peer,
            "Uniqueid": number, "Linkedid": uid, "Duration": "00:01:15"}


def test_wallboard_uses_live_peers_after_pickup_and_excludes_answered_waiting(admin, monkeypatch):
    for n in ("1001", "1002", "1003"):
        mk_ext(admin, n)
    register(admin, "1001", "1002", "1003")
    with Session(admin.engine) as db:
        add_call(db, caller="79001112233", callee="1002", uniqueid="u1", direction="inbound",
                 disposition="in_progress", answered_at=None, ended_at=None)
        db.commit()
    monkeypatch.setattr("nodus.dispatch_live.snapshot", lambda _: [channel("1001"), channel("1003")])
    data = admin.get("/api/wallboard").json()
    assert data["live"] and data["waiting"] == [] and data["summary"]["calls_now"] == 1
    assert {p["number"] for p in data["connections"][0]["participants"]} == {"1001", "1003"}
    board = {b["number"]: b for b in data["board"]}
    assert board["1002"]["state"] == "free"
    assert board["1001"]["peers"][0]["number"] == "1003"
    assert board["1001"]["active_calls"] == 1 and board["1001"]["calls_7d"] == 0
    monkeypatch.setattr("nodus.dispatch_live.snapshot", lambda _: None)
    failed = admin.get("/api/wallboard").json()
    assert failed["live"] is False and failed["connections"] == []


def test_conferences_multiple_calls_and_external_peer_are_not_lost():
    board = [{"number": n, "name": n} for n in ("1001", "1002", "1003")]
    rows = [channel("1001"), channel("1002"), channel("1003"),
            channel("1001", "b2", peer="79001112233")]
    # Outbound caller ID on a trunk is not the called number.
    rows.append({"Channel": "PJSIP/trunk-00000001", "BridgeId": "b2", "ChannelStateDesc": "Up",
                 "CallerIDNum": "74950000000"})
    pairs = ws.conversations(rows, board)
    assert len(pairs) == 2 and len(pairs[0]["participants"]) == 3
    assert pairs[1]["participants"][1]["number"] == "79001112233"
    ws.enrich(board, pairs, {})
    assert board[0]["active_calls"] == 2
    assert {p["number"] for p in board[0]["peers"]} == {"1002", "1003", "79001112233"}


def test_unknown_peer_is_explicit_not_guessed_from_caller_id():
    pairs = ws.conversations([channel("1001")], [{"number": "1001", "name": "Первый"}])
    assert pairs[0]["participants"][1] == {"number": "", "name": "Собеседник не определён"}


def test_wallboard_requires_login(client):
    assert client.get("/api/wallboard").status_code == 401
