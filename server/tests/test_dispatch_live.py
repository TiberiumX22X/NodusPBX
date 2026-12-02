from nodus import dispatch_live as live
from tests.test_dispatch import admin, call, fake, mk_ext, register  # noqa: F401


def channel(n, state="Up", bridge="b1", uid="", peer=""):
    return {"Channel": f"PJSIP/{n}-0000001a", "ChannelStateDesc": state, "BridgeId": bridge,
            "ConnectedLineNum": peer, "Uniqueid": uid or n, "Duration": "00:02:05"}


def test_live_bridge_overrides_unanswered_cdr_after_pickup(admin):  # noqa: F811
    from sqlalchemy.orm import Session

    for n in ("1001", "1002", "1003"):
        mk_ext(admin, n)
    register(admin, "1001", "1002", "1003")
    call(admin, "1001", "1002")  # Deliberately remains unanswered in the DB.
    rows = [channel("1001"), channel("1003")]
    with Session(admin.engine) as db:
        result = live.state(db, "1003", rows)
        board = {r["number"]: r for r in result["board"]}
        assert board["1001"]["state"] == board["1003"]["state"] == "talking"
        assert board["1002"]["state"] == "free"
        assert result["calls"][0]["peer"] == "1001"
        assert result["calls"][0]["can_transfer"] and result["calls"][0]["seconds"] == 125
        empty = live.state(db, "1003", [])
        assert empty["calls"] == [] and all(b["state"] == "free" for b in empty["board"])


def test_live_ringing_and_calling(admin):  # noqa: F811
    from sqlalchemy.orm import Session

    for n in ("1001", "1002"):
        mk_ext(admin, n)
    register(admin, "1001", "1002")
    rows = [channel("1001", "Ring", "", peer="1002"),
            channel("1002", "Ringing", "", peer="1001")]
    with Session(admin.engine) as db:
        result = live.state(db, "1002", rows)
        board = {r["number"]: r for r in result["board"]}
        assert board["1001"]["state"] == "calling"
        assert board["1002"]["state"] == "ringing"
        assert not result["calls"][0]["can_transfer"]


def test_multiple_calls_require_explicit_safe_selection(admin, fake):  # noqa: F811
    mk_ext(admin, "1001")
    mk_ext(admin, "1002")
    fake.channels = [{"Channel": "PJSIP/1001-00000001", "BridgeId": "b1"},
                     {"Channel": "PJSIP/1001-00000002", "BridgeId": "b2"}]
    body = {"ext": "1001", "target": "1002"}
    assert admin.post("/api/dispatch/transfer", json=body).status_code == 409
    assert admin.post("/api/dispatch/transfer", json={**body, "channel": "PJSIP/1002-00000001"}).status_code == 409
    assert admin.post("/api/dispatch/transfer", json={**body, "channel": "PJSIP/1001-00000002"}).status_code == 200
    assert fake.actions[-1][1]["Channel"] == "PJSIP/1001-00000002"


def test_state_uses_snapshot_and_reports_failure(admin, monkeypatch):  # noqa: F811
    mk_ext(admin, "1001")
    register(admin, "1001")
    monkeypatch.setattr(live, "snapshot", lambda _: [])
    assert admin.get("/api/dispatch/state?ext=1001").json()["live"] is True
    mk_ext(admin, "1002")
    monkeypatch.setattr(live, "snapshot", lambda _: [channel("1001"), channel("1002")])
    rows = admin.get("/api/dispatch/directory?q=1001").json()
    assert next(r for r in rows if r["number"] == "1001")["state"] == "talking"
    monkeypatch.setattr(live, "snapshot", lambda _: None)
    assert admin.get("/api/dispatch/state?ext=1001").json()["live"] is False
    assert admin.post("/api/dispatch/pickup", json={"ext": "1001", "target": "1002"}).status_code == 503


def test_ami_snapshot_cache_distinguishes_empty_and_unavailable(monkeypatch):
    from nodus.ami import AmiError

    monkeypatch.setattr(live, "_factory", None)
    monkeypatch.setattr(live, "_at", 0)
    calls = []

    class Ami:
        async def connect(self):
            calls.append("connect")

        async def action_list(self, name, timeout):
            assert name == "CoreShowChannels" and timeout == 2
            return []

        async def close(self):
            calls.append("close")

    assert live.snapshot(Ami) == []
    assert live.snapshot(Ami) == []
    assert calls == ["connect", "close"]

    def unavailable():
        raise AmiError("no connection")

    assert live.snapshot(unavailable) is None


def test_dispatch_exposes_same_frequency_and_participants_as_wallboard(admin, monkeypatch):  # noqa: F811
    from sqlalchemy.orm import Session

    from tests.test_wallboard import add_call

    for n in ("1001", "1002", "1003"):
        mk_ext(admin, n)
    register(admin, "1001", "1002", "1003")
    with Session(admin.engine) as db:
        add_call(db, answered_by="1003")
        db.commit()
    monkeypatch.setattr(live, "snapshot", lambda _: [channel("1001"), channel("1003")])
    data = admin.get("/api/dispatch/state?ext=1001").json()
    board = {b["number"]: b for b in data["board"]}
    assert data["usage_period_days"] == 7 and len(data["connections"]) == 1
    assert board["1001"]["calls_7d"] == board["1003"]["calls_7d"] == 1
    assert board["1002"]["calls_7d"] == 0
    assert board["1001"]["peers"][0]["number"] == "1003"
