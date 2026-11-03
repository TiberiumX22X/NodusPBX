import pytest

from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def mk_ext(c, number, name):
    if not c.get("/api/ranges").json():
        c.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    r = c.post("/api/extensions", json={"number": number, "name": name})
    assert r.status_code == 201, r.text
    return r.json()


def mk_rg(c, number="1200", name="Поддержка", **kw):
    r = c.post("/api/ring-groups", json={"number": number, "name": name, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_ring_group_members_order_and_rules(admin):
    e = [mk_ext(admin, str(1001 + i), f"С{i}") for i in range(3)]
    g = mk_rg(admin, strategy="linear", timeout_seconds=30, member_ids=[e[2]["id"], e[0]["id"]])
    assert [m["number"] for m in g["members"]] == ["1003", "1001"]
    assert g["strategy"] == "linear" and g["fallback"] == "Отбой"
    upd = admin.put(
        f"/api/ring-groups/{g['id']}",
        json={"number": "1200", "name": "Поддержка", "member_ids": [e[1]["id"], e[0]["id"]],
              "fallback_type": "extension", "fallback_id": e[2]["id"]},
    )  # fmt: skip
    assert upd.status_code == 200 and [m["number"] for m in upd.json()["members"]] == [
        "1002",
        "1001",
    ]
    assert upd.json()["fallback"] == "1003 С2"
    bad = {"number": "1201", "name": "Х"}
    assert (
        admin.post("/api/ring-groups", json={**bad, "number": "9999"}).status_code == 422
    )  # вне диапазона
    assert (
        admin.post("/api/ring-groups", json={**bad, "number": "1001"}).status_code == 409
    )  # занят добавочным
    assert admin.post("/api/ring-groups", json={**bad, "name": "Поддержка"}).status_code == 409
    assert admin.post("/api/ring-groups", json={**bad, "member_ids": [9999]}).status_code == 422
    assert admin.post("/api/ring-groups", json={**bad, "strategy": "random"}).status_code == 422
    assert admin.post("/api/ring-groups", json={**bad, "timeout_seconds": 1}).status_code == 422
    assert admin.post("/api/ring-groups", json={**bad, "number": "12a"}).status_code == 422
    self_fb = admin.put(f"/api/ring-groups/{g['id']}", json={"number": "1200", "name": "Поддержка",
        "fallback_type": "ring_group", "fallback_id": g["id"]})  # fmt: skip
    assert self_fb.status_code == 422
    conf_fb = admin.put(f"/api/ring-groups/{g['id']}", json={"number": "1200", "name": "Поддержка",
        "fallback_type": "conference", "fallback_id": 1})  # fmt: skip
    assert conf_fb.status_code == 422


def test_extension_cannot_take_group_number(admin):
    mk_ext(admin, "1001", "Иванов")
    mk_rg(admin, "1200")
    r = admin.post("/api/extensions", json={"number": "1200", "name": "Двойник"})
    assert r.status_code == 409 and "группа вызова" in r.json()["detail"]


def test_schedule_state_hours_holidays_and_tz(admin):
    e1, e2 = mk_ext(admin, "1001", "Днём"), mk_ext(admin, "1002", "Ночью")
    body = {
        "name": "Офис",
        "timezone": "Asia/Yekaterinburg",
        "hours": {"1": [["09:00", "13:00"], ["14:00", "18:00"]], "2": [["09:00", "18:00"]]},
        "holidays": [{"day": "2026-11-04", "name": "День народного единства"}],
        "main_type": "extension", "main_id": e1["id"], "alt_type": "extension", "alt_id": e2["id"],
    }  # fmt: skip
    r = admin.post("/api/schedules", json=body)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert r.json()["main"] == "1001 Днём" and r.json()["holidays"][0]["name"].startswith("День")

    def at(iso):
        return admin.get(f"/api/schedules/{sid}/check", params={"at": iso}).json()

    assert at("2026-10-05T10:00:00+05:00")["open"] is True  # понедельник
    assert at("2026-10-05T10:00:00+05:00")["destination"] == "1001 Днём"
    assert at("2026-10-05T13:30:00+05:00")["open"] is False  # обед
    assert at("2026-10-05T18:00:00+05:00")["open"] is False  # конец — не включительно
    sat = at("2026-10-10T10:00:00+05:00")
    assert sat["open"] is False and sat["destination"] == "1002 Ночью"
    # то же мгновение в UTC: 05:00 UTC = 10:00 по Екатеринбургу
    assert at("2026-10-05T05:00:00+00:00")["open"] is True
    hol = at("2026-11-04T10:00:00+05:00")  # среда, но праздник
    assert hol["open"] is False and "Праздник" in hol["reason"]
    assert (
        admin.get(f"/api/schedules/{sid}/check", params={"at": "2026-10-05T10:00:00"}).status_code
        == 422
    )


def test_schedule_validation(admin):
    ok = {"name": "С"}
    assert admin.post("/api/schedules", json={**ok, "hours": {"8": []}}).status_code == 422
    assert (
        admin.post("/api/schedules", json={**ok, "hours": {"1": [["18:00", "09:00"]]}}).status_code
        == 422
    )
    assert (
        admin.post("/api/schedules", json={**ok, "hours": {"1": [["9:00", "10:00"]]}}).status_code
        == 422
    )
    assert (
        admin.post(
            "/api/schedules", json={**ok, "hours": {"1": [["09:00", "12:00"], ["11:00", "13:00"]]}}
        ).status_code
        == 422
    )
    assert admin.post("/api/schedules", json={**ok, "timezone": "Mars/Base"}).status_code == 422
    dup = {"holidays": [{"day": "2026-01-01", "name": "А"}, {"day": "2026-01-01", "name": "Б"}]}
    assert admin.post("/api/schedules", json={**ok, **dup}).status_code == 422
    assert (
        admin.post(
            "/api/schedules", json={**ok, "main_type": "extension", "main_id": 99}
        ).status_code
        == 422
    )
    assert admin.post("/api/schedules", json=ok).status_code == 201
    assert admin.post("/api/schedules", json=ok).status_code == 409


def test_station_timezone_used_by_default(admin):
    e = mk_ext(admin, "1001", "Иванов")
    admin.put("/api/settings", json={"values": {"station.timezone": "Asia/Yekaterinburg"}})
    sid = admin.post("/api/schedules", json={"name": "С", "hours": {"1": [["09:00", "18:00"]]},
        "main_type": "extension", "main_id": e["id"]}).json()["id"]  # fmt: skip
    got = admin.get(
        f"/api/schedules/{sid}/check", params={"at": "2026-10-05T05:00:00+00:00"}
    ).json()
    assert got["open"] is True and got["local_time"] == "05.10.2026 10:00"


def test_rooms(admin):
    mk_ext(admin, "1001", "Иванов")
    r = admin.post(
        "/api/conference-rooms", json={"number": "1300", "name": "Планёрка", "pin": "4321"}
    )
    assert r.status_code == 201 and r.json()["max_participants"] == 20
    rid = r.json()["id"]
    for bad in (
        {"pin": "12"},
        {"pin": "12ab"},
        {"max_participants": 1},
        {"number": "1001"},
        {"number": "99"},
    ):
        body = {"number": "1301", "name": "Х", **bad}
        assert admin.post("/api/conference-rooms", json=body).status_code in (409, 422), bad
    upd = admin.put(
        f"/api/conference-rooms/{rid}",
        json={"number": "1300", "name": "Планёрка", "pin": "", "enabled": False},
    )
    assert upd.json()["pin"] is None and upd.json()["enabled"] is False
    assert admin.delete(f"/api/conference-rooms/{rid}").status_code == 200


def test_inbound_routes_to_new_destinations_and_delete_guards(admin):
    e = mk_ext(admin, "1001", "Иванов")
    g = mk_rg(admin, member_ids=[e["id"]])
    room = admin.post("/api/conference-rooms", json={"number": "1300", "name": "Планёрка"}).json()
    sch = admin.post("/api/schedules", json={"name": "Офис", "main_type": "ring_group", "main_id": g["id"],
        "alt_type": "conference", "alt_id": room["id"]}).json()  # fmt: skip
    # группа и комната заняты расписанием
    assert "расписание «Офис»" in admin.delete(f"/api/ring-groups/{g['id']}").json()["detail"]
    assert admin.delete(f"/api/conference-rooms/{room['id']}").status_code == 409
    r = admin.post(
        "/api/inbound-routes",
        json={"pattern": "83476XXXXX", "dest_type": "schedule", "dest_id": sch["id"]},
    )
    assert r.status_code == 201 and r.json()["destination"] == "Расписание «Офис»"
    assert (
        admin.post(
            "/api/inbound-routes",
            json={"pattern": "111", "dest_type": "ring_group", "dest_id": g["id"]},
        )
        .json()["destination"]
        .startswith("Группа вызова 1200")
    )
    assert (
        admin.post(
            "/api/inbound-routes",
            json={"pattern": "222", "dest_type": "conference", "dest_id": room["id"]},
        ).status_code
        == 201
    )
    assert (
        admin.post(
            "/api/inbound-routes", json={"pattern": "333", "dest_type": "schedule", "dest_id": 999}
        ).status_code
        == 422
    )
    assert (
        admin.post(
            "/api/inbound-routes", json={"pattern": "333", "dest_type": "schedule"}
        ).status_code
        == 422
    )
    got = admin.get("/api/routes/check-inbound", params={"number": "8347612345"}).json()
    assert got["matched"] and got["destination"] == "Расписание «Офис»"
    assert "входящие маршруты" in admin.delete(f"/api/schedules/{sch['id']}").json()["detail"]
    for r in admin.get("/api/inbound-routes").json():
        admin.delete(f"/api/inbound-routes/{r['id']}")
    assert admin.delete(f"/api/schedules/{sch['id']}").status_code == 200
    assert admin.delete(f"/api/ring-groups/{g['id']}").status_code == 200
    assert admin.delete(f"/api/conference-rooms/{room['id']}").status_code == 200


def test_permissions(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    login(client, "op")
    for path in ("/api/ring-groups", "/api/schedules", "/api/conference-rooms"):
        assert client.get(path).status_code == 403, path
