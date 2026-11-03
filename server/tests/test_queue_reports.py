# ruff: noqa: F811
import json
from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import clock
from nodus import queue_report_service as qrs
from nodus import webhook_service as ws
from nodus.models import CallWebhook, Cdr, WebhookOutbox
from nodus.security import decrypt
from nodus.stationtime import station_tz
from tests.helpers import login, make_user
from tests.test_media import admin, mk_ext  # noqa: F401


def mk_queue(c, number="1400", name="Поддержка"):
    r = c.post("/api/queues", json={"number": number, "name": name, "members": []})
    assert r.status_code == 201, r.text
    return r.json()


def log(c, qid, rows):
    with c.engine.begin() as conn:
        for ev, agent, d1, d2, d3 in rows:
            conn.execute(
                sa.text(
                    "insert into queue_log (queuename, agent, event, data1, data2, data3) "
                    "values (:q, :a, :e, :d1, :d2, :d3)"
                ),
                {"q": f"nodus-{qid}", "a": agent, "e": ev, "d1": d1, "d2": d2, "d3": d3},
            )


def test_report_numbers(admin):
    q = mk_queue(admin)
    mk_ext(admin, "1001", "Иван")
    log(
        admin,
        q["id"],
        [
            ("ENTERQUEUE", "NONE", "", "", ""),
            ("CONNECT", "PJSIP/1001", "5", "", ""),
            ("COMPLETEAGENT", "PJSIP/1001", "5", "60", ""),
            ("ENTERQUEUE", "NONE", "", "", ""),
            ("CONNECT", "PJSIP/1001", "40", "", ""),
            ("COMPLETECALLER", "PJSIP/1001", "40", "120", ""),
            ("ENTERQUEUE", "NONE", "", "", ""),
            ("ABANDON", "NONE", "1", "1", "30"),
            ("ENTERQUEUE", "NONE", "", "", ""),
            ("EXITWITHTIMEOUT", "NONE", "1", "1", "300"),
            ("RINGNOANSWER", "PJSIP/1001", "20000", "", ""),
        ],
    )
    r = admin.get("/api/queue-reports").json()
    assert r["sla_seconds"] == 20
    row = r["queues"][0]
    assert (row["entered"], row["answered"], row["lost"], row["abandoned"], row["timeout"]) == (
        4,
        2,
        2,
        1,
        1,
    )
    assert row["sla_pct"] == 25.0 and row["answered_pct"] == 50.0
    assert row["avg_wait"] == 22.5 and row["max_wait"] == 40 and row["avg_talk"] == 90.0
    assert row["avg_abandon_wait"] == 30.0
    ag = r["agents"][0]
    assert (ag["number"], ag["name"], ag["answered"], ag["talk_seconds"], ag["missed"]) == (
        "1001",
        "Иван",
        2,
        180,
        1,
    )
    assert sum(h["entered"] for h in r["hours"]) == 4
    assert r["total"]["entered"] == 4
    csv = admin.get("/api/queue-reports?format=csv")
    assert csv.status_code == 200 and "Поддержка" in csv.text
    assert admin.get(f"/api/queue-reports?queue_id={q['id'] + 5}").json()["queues"] == []
    assert (
        admin.get("/api/queue-reports?date_from=2026-02-01&date_to=2026-01-01").status_code == 422
    )
    admin.put("/api/settings/queues.sla_seconds", json={"value": 60})
    assert admin.get("/api/queue-reports").json()["queues"][0]["sla_pct"] == 50.0


def test_weekly_mail(admin):
    from nodus.models import NotificationChannel

    q = mk_queue(admin)
    log(admin, q["id"], [("ENTERQUEUE", "NONE", "", "", "")])
    sent = []
    with Session(admin.engine) as db:
        assert qrs.send_weekly(db, lambda ch, m: sent.append(m)) is False  # адреса нет
    admin.put("/api/settings/queues.report_email", json={"value": "a@b.ru, c@d.ru"})
    with Session(admin.engine) as db:
        db.add(
            NotificationChannel(
                name="m",
                kind="email",
                enabled=True,
                min_level="info",
                config={
                    "host": "h",
                    "port": 25,
                    "security": "none",
                    "from": "p@x.ru",
                    "to": ["a@b.ru"],
                },
            )
        )
        db.commit()
        now = clock.utcnow().astimezone(station_tz(db))
        # подгоняем часы под понедельник 09:00 по времени станции
        monday = now - timedelta(days=now.weekday())
        target = monday.replace(hour=9, minute=0)
        delta = target - now
        orig = clock.utcnow
        clock.utcnow = lambda: orig() + delta
        try:
            assert qrs.send_weekly(db, lambda ch, m: sent.append(m)) is True
            assert qrs.send_weekly(db, lambda ch, m: sent.append(m)) is False  # уже отправлено
        finally:
            clock.utcnow = orig
    assert len(sent) == 1 and sent[0]["To"] == "a@b.ru, c@d.ru"


def hook(c, **kw):
    body = {
        "name": "CRM",
        "url": "http://crm.local/hook",
        "events": ["started", "ended"],
        "secret": "k3y",
    }
    body.update(kw)
    r = c.post("/api/call-webhooks", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_webhook_crud(admin):
    h = hook(admin)
    assert h["has_secret"] and "secret" not in h
    assert (
        admin.post(
            "/api/call-webhooks", json={"name": "CRM", "url": "http://x/y", "events": ["ended"]}
        ).status_code
        == 409
    )
    for bad in ({"url": "ftp://x"}, {"events": []}, {"events": ["x"]}, {"name": " "}):
        body = {"name": "Н", "url": "http://x/y", "events": ["ended"], **bad}
        assert admin.post("/api/call-webhooks", json=body).status_code == 422
    r = admin.put(
        f"/api/call-webhooks/{h['id']}",
        json={
            "name": "CRM",
            "url": "https://crm/h",
            "events": ["ended", "answered"],
            "secret": "-",
        },
    )
    assert r.json()["has_secret"] is False and r.json()["events"] == ["answered", "ended"]
    assert admin.delete(f"/api/call-webhooks/{h['id']}").status_code == 200
    assert admin.delete(f"/api/call-webhooks/{h['id']}").status_code == 404


def test_webhook_events_delivery_and_signature(admin):
    mk_ext(admin, "1001")
    mk_ext(admin, "1002")
    h = hook(admin)
    with Session(admin.engine) as db:
        v = agi.handle_route(db, "internal", ["1002", "1001", "u1"])
    cdr_id = int(v["NODUS_CDR"])
    with Session(admin.engine) as db:
        agi.handle_route(db, "ringanswer", [str(cdr_id), "PJSIP/1001-0000000a"])  # не в подписке
        agi.handle_route(
            db, "hangup", ["", "30", str(cdr_id), "35", "ANSWER", "PJSIP/1001-0000000a", "", ""]
        )
        events = [r.event for r in db.query(WebhookOutbox).order_by(WebhookOutbox.id)]
        assert events == ["started", "ended"]  # «ответ» не подписан
    got = []

    def sender(hook_row, body, headers):
        got.append((hook_row.url, json.loads(body), headers))

    with Session(admin.engine) as db:
        assert ws.deliver(db, sender) == {"sent": 2, "failed": 0}
        assert ws.deliver(db, sender) == {"sent": 0, "failed": 0}
        secret = decrypt(db.get(CallWebhook, h["id"]).secret_encrypted)
    assert got[0][1]["event"] == "call.started" and got[1][1]["call"]["disposition"] == "answered"
    import hashlib
    import hmac

    body = json.dumps(got[1][1], ensure_ascii=False).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    assert got[1][2]["X-Nodus-Signature"] == sig and got[1][2]["X-Nodus-Event"] == "call.ended"


def test_webhook_answer_event_and_failure(admin):
    mk_ext(admin, "1001")
    mk_ext(admin, "1002")
    hook(admin, events=["answered"])
    with Session(admin.engine) as db:
        v = agi.handle_route(db, "internal", ["1002", "1001", "u2"])
        cid = v["NODUS_CDR"]
        agi.handle_route(db, "ringanswer", [cid, "1001"])
        assert db.get(Cdr, int(cid)).answered_at is not None

    def boom(h, body, headers):
        raise OSError("нет связи")

    with Session(admin.engine) as db:
        assert ws.deliver(db, boom) == {"sent": 0, "failed": 1}
        hk = db.query(CallWebhook).one()
        hid = hk.id
        assert "нет связи" in hk.last_error
        row = db.query(WebhookOutbox).one()
        assert row.attempts == 1 and row.payload["call"]["answered_by"] == "1001"
        assert ws.deliver(db, lambda *a: None) == {"sent": 1, "failed": 0}
    r = admin.post(f"/api/call-webhooks/{hid}/test")
    assert r.status_code == 200 and r.json()["ok"] is False


def test_permissions(admin):
    hook(admin)
    make_user(admin.engine, "oper", role="operator")
    admin.post("/api/auth/logout")
    assert login(admin, "oper").status_code == 200
    assert admin.get("/api/call-webhooks").status_code == 403
