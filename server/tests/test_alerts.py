# ruff: noqa: F811
import sqlalchemy as sa

from nodus import paging_service as ps
from nodus.ami import Ami
from tests.helpers import login, make_user
from tests.test_paging import FakeAmi, admin, mk_ext, register, run, upload  # noqa: F401


def mk_scn(c, sound, **kw):
    body = {"name": "Пожар", "kind": "fire", "sound_id": sound["id"]}
    body.update(kw)
    r = c.post("/api/alerts/scenarios", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def test_scenario_crud_and_validation(admin):
    s = upload(admin)
    sc = mk_scn(admin, s, repeat_count=3, repeat_pause=10)
    assert sc["kind_title"] == "Пожар" and sc["audience"] == ["Все телефоны"]
    assert sc["sound"] == "Сообщение" and sc["active"] is False
    url = "/api/alerts/scenarios"
    base = {"name": "Х", "kind": "fire", "sound_id": s["id"]}
    assert admin.post(url, json={**base, "name": "Пожар"}).status_code == 409
    assert admin.post(url, json={**base, "kind": "x"}).status_code == 422
    assert admin.post(url, json={**base, "mode": "x"}).status_code == 422
    assert admin.post(url, json={**base, "repeat_count": 11}).status_code == 422
    assert admin.post(url, json={**base, "repeat_pause": 1}).status_code == 422
    assert admin.post(url, json={**base, "sound_id": 999}).status_code == 422
    assert admin.post(url, json={**base, "group_ids": [999]}).status_code == 422
    r = admin.put(f"{url}/{sc['id']}", json={**base, "name": "Пожар 2", "kind": "drill"})
    assert r.status_code == 200 and r.json()["kind_title"] == "Учебная тревога"
    assert len(admin.get(url).json()) == 1
    assert admin.delete(f"{url}/{sc['id']}").status_code == 200
    assert admin.delete(f"{url}/{sc['id']}").status_code == 404


def test_launch_priority_clear_and_log(admin):
    for n in ("1001", "1002"):
        mk_ext(admin, n)
    register(admin, "1001", "1002")
    s, bye = upload(admin), upload(admin, "Отбой")
    plain = admin.post("/api/paging", json={"sound_id": s["id"]}).json()
    sc = mk_scn(admin, s, clear_sound_id=bye["id"])
    r = admin.post(f"/api/alerts/scenarios/{sc['id']}/launch")
    assert r.status_code == 201 and r.json()["kind"] == "fire" and r.json()["total"] == 2
    assert admin.post(f"/api/alerts/scenarios/{sc['id']}/launch").status_code == 409
    assert admin.get(f"/api/paging/jobs/{plain['id']}").json()["status"] == "cancelled"
    with admin.engine.begin() as c:
        row = c.execute(
            sa.text("select priority, scenario_name from page_jobs where kind='fire'")
        ).one()
    assert tuple(row) == (100, "Пожар")
    assert [j["scenario"] for j in admin.get("/api/alerts/active").json()] == ["Пожар"]
    assert admin.get("/api/alerts/scenarios").json()[0]["active"] is True
    assert admin.delete(f"/api/alerts/scenarios/{sc['id']}").status_code == 409
    c = admin.post(f"/api/alerts/scenarios/{sc['id']}/clear").json()
    assert c == {"stopped": 1, "clear_message": True}
    log = admin.get("/api/alerts/log").json()
    assert [x["kind_title"] for x in log] == ["Отбой", "Пожар"]
    sc2 = mk_scn(admin, s, name="Выкл", enabled=False)
    assert admin.post(f"/api/alerts/scenarios/{sc2['id']}/launch").status_code == 409


def test_launch_without_listeners_and_sound(admin):
    s = upload(admin)
    sc = mk_scn(admin, s)
    assert admin.post(f"/api/alerts/scenarios/{sc['id']}/launch").status_code == 409
    sc2 = admin.post("/api/alerts/scenarios", json={"name": "Без звука", "kind": "info"}).json()
    assert admin.post(f"/api/alerts/scenarios/{sc2['id']}/launch").status_code == 422


def test_permissions(admin):
    s = upload(admin)
    sc = mk_scn(admin, s)
    make_user(admin.engine, "disp", role="dispatcher")
    make_user(admin.engine, "oper", role="operator")
    admin.post("/api/auth/logout")
    assert login(admin, "disp").status_code == 200
    assert admin.get("/api/alerts/scenarios").status_code == 200
    r = admin.post("/api/alerts/scenarios", json={"name": "Z", "kind": "info"})
    assert r.status_code == 403
    assert admin.post(f"/api/alerts/scenarios/{sc['id']}/launch").status_code in (201, 409)
    admin.post("/api/auth/logout")
    assert login(admin, "oper").status_code == 200
    assert admin.get("/api/alerts/scenarios").status_code == 403
    assert admin.post(f"/api/alerts/scenarios/{sc['id']}/launch").status_code == 403


def test_run_job_repeats_unanswered(admin, monkeypatch):
    for n in ("1001", "1002"):
        mk_ext(admin, n)
    register(admin, "1001", "1002")
    s = upload(admin)
    sc = mk_scn(admin, s, repeat_count=2, repeat_pause=5)
    jid = admin.post(f"/api/alerts/scenarios/{sc['id']}/launch").json()["id"]

    async def fast(stop, seconds):
        return None

    monkeypatch.setattr(ps, "_pause", fast)

    async def go():
        fake = FakeAmi({"1002": "no_answer"})
        port = await fake.start()
        await ps.run_job(admin.engine, jid, lambda: Ami("127.0.0.1", port, "s3cret"))
        return fake

    fake = run(go())
    nums = sorted(c["Channel"] for c in fake.calls)
    assert nums == ["PJSIP/1001", "PJSIP/1002", "PJSIP/1002"]
    assert any("Alert-Info" in v for v in fake.calls[0]["Vars"])
    job = admin.get(f"/api/paging/jobs/{jid}").json()
    assert (job["answered"], job["no_answer"], job["failed"]) == (1, 1, 0)


def test_wallboard(admin):
    for n in ("1001", "1002"):
        mk_ext(admin, n)
    register(admin, "1001")
    s = upload(admin)
    sc = mk_scn(admin, s)
    r = admin.get("/api/wallboard")
    assert r.status_code == 200
    d = r.json()
    assert d["counts"]["free"] == 1 and d["counts"]["offline"] == 1
    assert d["alerts"] == [] and d["waiting"] == []
    assert {b["number"] for b in d["board"]} == {"1001", "1002"}
    admin.post(f"/api/alerts/scenarios/{sc['id']}/launch")
    assert admin.get("/api/wallboard").json()["alerts"][0]["scenario"] == "Пожар"
