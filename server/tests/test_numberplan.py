import pytest
from sqlalchemy.orm import Session

from nodus import antifraud_service as af
from nodus import cdr_review, numberplan
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def mk_ext(c, number):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    assert (
        c.post("/api/extensions", json={"number": number, "name": f"С {number}"}).status_code == 201
    )


@pytest.mark.parametrize(
    "raw",
    ["1902491488", "5795771352", "3197020414", "4660500106", "6705175158", "8587379751",
     "+99999999999", "12345678901234567"],
)  # fmt: skip
def test_bad_numbers(raw):
    r = numberplan.classify(raw)
    assert not r.valid and r.kind == "bad"


@pytest.mark.parametrize(
    ("raw", "kind"),
    [("3476355579", "ru_geo"), ("89123456701", "ru_mobile"), ("+79123456701", "ru_mobile"),
     ("7021403281", "kz"), ("+77011234567", "kz"), ("+49301234567", "foreign"),
     ("810498123456", "foreign"), ("anonymous", "hidden"), ("7179", "internal")],
)  # fmt: skip
def test_good_numbers(raw, kind):
    r = numberplan.classify(raw)
    assert r.valid and r.kind == kind, r


class FakeReg:
    def has_code(self, c):
        return c == "866"

    def in_ranges(self, c, tail):
        return 1000000 <= tail <= 1999999


def test_registry_ranges():
    assert numberplan.classify("8661500000", FakeReg()).valid
    assert not numberplan.classify("8665555325", FakeReg()).valid
    assert numberplan.classify("8665555325").valid  # без реестра — только код зоны


REG = "АВС/DEF;От;До;Емкость;Оператор;Регион\n866;1000000;1999999;1000000;ООО Тест;Республика\n"


def test_registry_upload_and_check(admin):
    st = admin.get("/api/antifraud/numberplan").json()
    assert not st["loaded"] and st["builtin_codes"] > 100
    r = admin.post(
        "/api/antifraud/numberplan",
        content=REG.encode("cp1251"),
    )
    assert r.status_code == 200 and r.json()["added"] == 1 and r.json()["loaded"]
    chk = lambda n: admin.get("/api/antifraud/numberplan/check", params={"number": n}).json()  # noqa: E731
    assert chk("8661500000")["valid"] and not chk("8665555325")["valid"]
    assert admin.post("/api/antifraud/numberplan", content="мусор".encode()).status_code == 422
    assert admin.delete("/api/antifraud/numberplan").json()["loaded"] is False
    assert chk("8665555325")["valid"]


def test_bad_number_rule_modes(admin, client):
    mk_ext(admin, "1001")
    with Session(client.engine) as db:
        res = af.on_incoming(db, "1902491488", "1001")
        db.commit()
    assert res["signals"] == ["bad_number"] and res["action"] == "marked"
    admin.put("/api/settings", json={"values": {"antifraud.mode": "enforce"}})
    with Session(client.engine) as db:
        assert af.on_incoming(db, "1902491488", "1001")["action"] == "rejected"
        assert af.on_incoming(db, "7021403281", "1001")["signals"] == []  # Казахстан
        assert af.on_incoming(db, "+49301234567", "1001")["signals"] == []  # иностранный
        assert af.on_incoming(db, "3476355579", "1001", external_line=False)["signals"] == []
        db.commit()
    r = admin.put(
        "/api/antifraud/rules/bad_number",
        json={"enabled": True, "params": {"foreign_policy": "signal"}},
    )
    assert r.status_code == 200
    with Session(client.engine) as db:  # иностранный — только пометка, даже при блокировке
        res = af.on_incoming(db, "+49301234567", "1001")
        db.commit()
    assert res["signals"] == ["foreign_number"] and res["action"] == "marked"
    assert (
        admin.put(
            "/api/antifraud/rules/bad_number",
            json={"enabled": True, "params": {"foreign_policy": "x"}},
        ).status_code
        == 422
    )
    admin.put("/api/antifraud/rules/bad_number", json={"enabled": False})
    with Session(client.engine) as db:
        assert af.on_incoming(db, "1902491488", "1001")["signals"] == []
        db.commit()
    ev = admin.get("/api/antifraud/events").json()
    assert {s["code"] for e in ev for s in e["signals"]} == {"bad_number", "foreign_number"}
    assert all(s["title"] != s["code"] for e in ev for s in e["signals"])


def test_wave_rule(admin, client):
    for n in range(1001, 1007):
        mk_ext(admin, str(n))
    r = admin.put(
        "/api/antifraud/rules/wave",
        json={"enabled": True, "window_seconds": 600, "threshold": 4,
              "params": {"min_callees": 3, "reject": False}},
    )  # fmt: skip
    assert r.status_code == 200 and r.json()["params"]["min_callees"] == 3
    admin.put("/api/settings", json={"values": {"antifraud.mode": "enforce"}})
    out = []
    for i in range(5):
        with Session(client.engine) as db:
            out.append(af.on_incoming(db, f"8912000000{i}", str(1001 + i)))
            db.commit()
    assert [o["signals"] for o in out] == [[], [], [], ["wave"], ["wave"]]
    assert {o["action"] for o in out[3:]} == {"marked"}  # волна по умолчанию не блокирует
    admin.put(
        "/api/antifraud/rules/wave",
        json={"enabled": True, "window_seconds": 600, "threshold": 4,
              "params": {"min_callees": 3, "reject": True}},
    )  # fmt: skip
    with Session(client.engine) as db:
        assert af.on_incoming(db, "89120000009", "1006")["action"] == "rejected"
        db.commit()
    bad = admin.put(
        "/api/antifraud/rules/wave",
        json={"enabled": True, "window_seconds": 600, "threshold": 4, "params": {"min_callees": 0}},
    )
    assert bad.status_code == 422


def cdr_csv():
    head = "Time,Caller Name,Caller Number,Callee Name,Callee Number,Status,Talk Duration,"
    head += "Communication Type,Recordfile\n"
    lines = ["2026-09-30 19:53:06,,3476355579,Инж,7179,ANSWERED,00:00:51,Inbound,a.wav"]
    for i in range(10):
        lines.append(
            f"2026-09-30 10:0{i}:00,,1902491{i:03d},Абонент,70{i:02d},NO ANSWER,00:00:00,Inbound,"
        )
    lines.append("2026-09-30 11:00:00,,7021403281,Инж,7179,NO ANSWER,00:00:00,Inbound,")
    lines.append("2026-09-30 12:00:00,,5795771352,Инж,7179,ANSWERED,00:00:20,Inbound,b.wav")
    lines.append("2026-09-30 13:00:00,,3476355579,Инж,7179,ANSWERED,00:00:20,Outbound,c.wav")
    return "\n".join([head.strip(), *lines]).encode()


def test_cdr_review_function():
    out = cdr_review.review(cdr_csv())
    assert out["total"] == 13  # исходящий пропущен
    assert out["counts"]["мошенник вероятно"] == 10
    assert out["counts"]["прослушать запись"] == 1  # плохой номер, но с ответом
    assert out["bad_numbers"] == 11 and out["waves"] >= 8
    callers = {r["caller"] for r in out["rows"]}
    assert "7021403281" not in callers and "3476355579" not in callers
    with pytest.raises(cdr_review.ReviewError):
        cdr_review.review(b"a,b\n1,2\n")
    with pytest.raises(cdr_review.ReviewError):
        cdr_review.review(b"")


def test_cdr_review_api(admin, client):
    r = admin.post("/api/antifraud/cdr-review", content=cdr_csv())
    assert r.status_code == 200 and r.json()["bad_numbers"] == 11
    assert admin.post("/api/antifraud/cdr-review", content=b"x,y\n1,2\n").status_code == 422
    with Session(client.engine) as db:  # просмотр ничего не пишет в журнал входящих
        from sqlalchemy import func, select

        from nodus.models import InboundAttempt

        assert db.scalar(select(func.count()).select_from(InboundAttempt)) == 0


def test_numberplan_permissions(client):
    make_user(client.engine, "op", role="operator", totp=False)
    from tests.helpers import login

    login(client, "op")
    assert client.post("/api/antifraud/numberplan", content=REG.encode()).status_code in (401, 403)
