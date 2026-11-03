from nodus import phone_catalog as pc
from tests.helpers import login_admin, make_user


def test_catalog_lookup_and_totals():
    assert pc.find("grp2613")["blf_keys"] == 24 and pc.find("grp2613")["expansion"] is None
    assert pc.total_keys(pc.find("GRP2613"), modules=2) == 24  # модулей у модели нет
    assert pc.total_keys(pc.find("GRP2615"), modules=2) == 40 + 80
    assert pc.total_keys(pc.find("GRP2615"), modules=9) == 40 + 4 * 40  # не больше 4 модулей
    assert pc.total_keys(pc.find("GXP2170")) is None  # число неизвестно — не выдумываем
    assert pc.find("нет такой") is None


def test_catalog_has_no_invented_numbers_for_conflicts():
    m = pc.find("GRP2636")
    assert m["line_keys"] is None and m["note"]  # расхождение источников отмечено


def test_catalog_endpoint(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    r = client.get("/api/phone-catalog")
    assert r.status_code == 200 and {c["model"] for c in r.json()} >= {"GRP2613", "GRP2636"}
    client.cookies.clear()
    assert client.get("/api/phone-catalog").status_code == 401
