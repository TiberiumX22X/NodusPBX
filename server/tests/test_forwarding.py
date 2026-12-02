from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from nodus import agi_server as agi
from nodus import forward_service as fwd
from tests.helpers import login, login_admin, make_user
from tests.test_callplan import internal, mk_ext, targets


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def today(c):
    with Session(c.engine) as db:
        return fwd.today(db)


def put(c, ext, dest, **kw):
    body = {"extension_ids": [ext["id"]], "condition": "always", "dest_type": "extension",
            "dest_id": dest["id"], **kw}  # fmt: skip
    r = c.post("/api/forwards", json=body)
    assert r.status_code == 201, r.text
    return r


def test_always_replaces_own_phone(admin):
    a, b, c = mk_ext(admin, "1001", "А"), mk_ext(admin, "1002", "Б"), mk_ext(admin, "1003", "В")
    put(admin, a, c)
    plan = internal(admin, "1002", "1001")
    assert targets(plan) == [["PJSIP/1003"]]
    assert internal(admin, "1001", "1002")["steps"][0]["targets"] == ["PJSIP/1002"]
    _ = b


def test_conditional_forward_goes_after_own_phone(admin):
    a, c = mk_ext(admin, "1001", "А"), mk_ext(admin, "1003", "В")
    mk_ext(admin, "1002", "Б")
    put(admin, a, c, condition="busy")
    plan = internal(admin, "1002", "1001")
    assert targets(plan) == [["PJSIP/1001"], ["PJSIP/1003"]]
    assert plan["steps"][1]["when"] == "BUSY"
    v = agi.plan_vars(plan)
    assert v["NODUS_W2"] == "BUSY" and "NODUS_W1" not in v
    put(admin, a, c, condition="unavailable")
    plan = internal(admin, "1002", "1001")
    assert [s.get("when") for s in plan["steps"]] == [None, "BUSY", "CHANUNAVAIL|CONGESTION"]


def test_ring_group_target_marks_continuation_steps(admin):
    a = mk_ext(admin, "1001", "А")
    m1, m2 = mk_ext(admin, "1002", "Б"), mk_ext(admin, "1003", "В")
    g = admin.post("/api/ring-groups", json={"number": "1200", "name": "Г", "strategy": "linear",
                   "timeout_seconds": 15, "member_ids": [m1["id"], m2["id"]]})  # fmt: skip
    assert g.status_code == 201, g.text
    r = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "condition": "no_answer",
                   "dest_type": "ring_group", "dest_id": g.json()["id"]})  # fmt: skip
    assert r.status_code == 201, r.text
    steps = internal(admin, "1002", "1001")["steps"]
    assert [s.get("when") for s in steps] == [None, "NOANSWER", "+"]


def test_period_and_enabled(admin):
    a, c = mk_ext(admin, "1001", "А"), mk_ext(admin, "1003", "В")
    mk_ext(admin, "1002", "Б")
    d = today(admin)
    put(admin, a, c, starts_on=(d + timedelta(days=2)).isoformat())
    rows = admin.get("/api/forwards").json()
    assert rows[0]["status"] == "scheduled" and rows[0]["status_label"] == "По расписанию"
    assert targets(internal(admin, "1002", "1001")) == [["PJSIP/1001"]]
    fid = rows[0]["id"]
    body = {"condition": "always", "dest_type": "extension", "dest_id": c["id"],
            "starts_on": (d - timedelta(days=3)).isoformat(),
            "ends_on": (d - timedelta(days=1)).isoformat()}  # fmt: skip
    assert admin.put(f"/api/forwards/{fid}", json=body).json()["status"] == "ended"
    body = {**body, "starts_on": d.isoformat(), "ends_on": d.isoformat()}
    assert admin.put(f"/api/forwards/{fid}", json=body).json()["status"] == "active"
    assert targets(internal(admin, "1002", "1001")) == [["PJSIP/1003"]]
    body["enabled"] = False
    assert admin.put(f"/api/forwards/{fid}", json=body).json()["status"] == "off"
    assert targets(internal(admin, "1002", "1001")) == [["PJSIP/1001"]]


def test_loops_are_rejected_and_chain_is_followed(admin):
    a, b, c = mk_ext(admin, "1001", "А"), mk_ext(admin, "1002", "Б"), mk_ext(admin, "1003", "В")
    mk_ext(admin, "1004", "Г")
    r = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "dest_type": "extension",
                   "dest_id": a["id"]})  # fmt: skip
    assert r.status_code == 422
    put(admin, a, b)
    r = admin.post("/api/forwards", json={"extension_ids": [b["id"]], "dest_type": "extension",
                   "dest_id": a["id"]})  # fmt: skip
    assert r.status_code == 409
    put(admin, b, c)  # цепочка А → Б → В
    assert targets(internal(admin, "1004", "1001")) == [["PJSIP/1003"]]


def test_external_validation_and_unroutable_falls_back(admin):
    a = mk_ext(admin, "1001", "А")
    mk_ext(admin, "1002", "Б")
    bad = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "dest_type": "external",
                     "dest_number": "abc"})  # fmt: skip
    assert bad.status_code == 422
    ok = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "dest_type": "external",
                    "dest_number": "8 900-111-22-33"})  # fmt: skip
    assert ok.status_code == 201
    row = admin.get("/api/forwards").json()[0]
    assert row["external"] is True and row["target"]["number"] == "89001112233"
    # маршрута на внешний номер нет — звонок остаётся на своём телефоне
    assert targets(internal(admin, "1002", "1001")) == [["PJSIP/1001"]]


def test_bulk_filters_audit_and_permission(admin):
    a, b, c = (
        mk_ext(admin, "1001", "Иванов"),
        mk_ext(admin, "1002", "Петров"),
        mk_ext(admin, "1003", "Сидоров"),
    )
    r = admin.post("/api/forwards", json={"extension_ids": [a["id"], b["id"]],
                   "dest_type": "extension", "dest_id": c["id"], "note": "отпуск"})  # fmt: skip
    assert r.json() == {"count": 2, "created": 2}
    again = admin.post(
        "/api/forwards",
        json={"extension_ids": [a["id"]], "dest_type": "extension", "dest_id": c["id"]},
    ).json()
    assert again["created"] == 0  # правило того же условия заменяется
    assert len(admin.get("/api/forwards").json()) == 2
    assert [x["number"] for x in admin.get("/api/forwards?q=петров").json()] == ["1002"]
    assert [x["number"] for x in admin.get("/api/forwards?q=сидоров").json()] == ["1001", "1002"]
    assert admin.get("/api/forwards?status=ended").json() == []
    assert admin.get("/api/forwards?condition=busy").json() == []
    fid = admin.get("/api/forwards?q=1002").json()[0]["id"]
    assert admin.delete(f"/api/forwards/{fid}").status_code == 200
    assert admin.delete(f"/api/forwards/{fid}").status_code == 404
    from sqlalchemy import func, select

    from nodus.models import AuditLog

    with Session(admin.engine) as db:
        n = db.scalar(select(func.count()).select_from(AuditLog)
                      .where(AuditLog.action.in_(("forward_set", "forward_removed"))))  # fmt: skip
    assert n == 4


def test_operator_cannot_manage_forwarding(client, fake_clock):
    make_user(client.engine, "op", role="operator")
    assert login(client, "op").status_code == 200
    assert client.get("/api/forwards").status_code == 403


@pytest.mark.parametrize("cond", ["sometimes", ""])
def test_bad_condition(admin, cond):
    a, b = mk_ext(admin, "1001", "А"), mk_ext(admin, "1002", "Б")
    r = admin.post("/api/forwards", json={"extension_ids": [a["id"]], "condition": cond,
                   "dest_type": "extension", "dest_id": b["id"]})  # fmt: skip
    assert r.status_code == 422

def test_preview_read_only_and_replacement(admin):
    a, b = mk_ext(admin, '1001', 'А'), mk_ext(admin, '1002', 'Б')
    put(admin, a, b)
    before = admin.get('/api/forwards').json()
    body = {'extension_ids': [a['id']], 'condition': 'always', 'dest_type': 'external',
            'dest_number': '89001112233'}
    r = admin.post('/api/forwards/preview', json=body)
    assert r.status_code == 200 and r.json()['ok'] is False
    item = r.json()['items'][0]
    assert item['replace'] is True and item['previous']['dest_id'] == b['id']
    assert item['errors'] and 'маршрут' in item['errors'][0].lower()
    assert admin.get('/api/forwards').json() == before
    body['enabled'] = False
    result = admin.post('/api/forwards/preview', json=body).json()
    assert result['ok'] is True and result['items'][0]['warnings']


def test_preview_checks_each_owner_and_loops(admin):
    a, b = mk_ext(admin, '1001', 'А'), mk_ext(admin, '1002', 'Б')
    put(admin, b, a)
    body = {'extension_ids': [a['id'], b['id']], 'dest_type': 'extension', 'dest_id': b['id']}
    result = admin.post('/api/forwards/preview', json=body).json()
    assert result['ok'] is False
    assert all(item['errors'] for item in result['items'])
    assert len(admin.get('/api/forwards').json()) == 1


def test_disable_all_preserves_rules_and_audits(admin):
    from sqlalchemy import func, select

    from nodus.models import AuditLog
    a, b = mk_ext(admin, '1001', 'А'), mk_ext(admin, '1002', 'Б')
    put(admin, a, b, note='Замещение')
    put(admin, a, b, condition='busy')
    before = admin.get('/api/forwards').json()
    assert admin.post(f"/api/forwards/extension/{a['id']}/disable").json() == {'count': 2}
    after = admin.get('/api/forwards').json()
    assert len(after) == 2 and all(not r['enabled'] for r in after)
    assert [(r['id'], r['dest_id'], r['note']) for r in before] == [(r['id'], r['dest_id'], r['note']) for r in after]
    with Session(admin.engine) as db:
        assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == 'forward_disabled')) == 2
    assert admin.post(f"/api/forwards/extension/{a['id']}/disable").json() == {'count': 0}


def test_forwarding_only_permission_catalog(admin, fake_clock):
    client = admin
    mk_ext(admin, "1001", "Сотрудник")
    from sqlalchemy import select

    from nodus.models import Permission, Role, RolePermission
    with Session(client.engine) as db:
        role = Role(name='forwarding_only')
        db.add(role)
        db.flush()
        permission_id = db.scalar(select(Permission.id).where(Permission.code == 'forwarding.edit'))
        db.add(RolePermission(role_id=role.id, permission_id=permission_id))
        db.commit()
    make_user(client.engine, 'forwarder', role='forwarding_only')
    assert login(client, 'forwarder').status_code == 200
    assert client.get('/api/extensions').status_code == 403
    r = client.get('/api/forwards/catalog')
    assert r.status_code == 200 and set(r.json()) == {'extensions', 'groups'}
    assert set(r.json()['extensions'][0]) == {'id', 'number', 'name'}
    assert client.get('/api/forwards').status_code == 200


def test_forwarding_endpoints_require_permission(client, fake_clock):
    make_user(client.engine, 'viewer', role='operator')
    login(client, 'viewer')
    assert client.get('/api/forwards/catalog').status_code == 403
    assert client.post('/api/forwards/preview', json={'extension_ids': [1], 'dest_type': 'external', 'dest_number': '89001112233'}).status_code == 403
    assert client.post('/api/forwards/extension/1/disable').status_code == 403

def test_preview_disabled_destination_and_empty_group(admin):
    from nodus.models import Extension, RingGroup
    a, b = mk_ext(admin, '1001', 'А'), mk_ext(admin, '1002', 'Б')
    with Session(admin.engine) as db:
        db.get(Extension, b['id']).status = 'disabled'
        g = RingGroup(number='2000', name='Пустая группа')
        db.add(g)
        db.commit()
        gid = g.id
    for kind, target in [('extension', b['id']), ('ring_group', gid)]:
        body = {'extension_ids': [a['id']], 'dest_type': kind, 'dest_id': target}
        result = admin.post('/api/forwards/preview', json=body).json()
        assert result['ok'] is False and result['items'][0]['errors']
    assert admin.get('/api/forwards').json() == []

def test_temporary_returns_original_without_worker(admin, fake_clock):
    from datetime import timedelta

    from nodus import clock
    from nodus.stationtime import station_tz
    a, b, c = mk_ext(admin,'1001','А'), mk_ext(admin,'1002','Б'), mk_ext(admin,'1003','В')
    put(admin,a,b)
    with Session(admin.engine) as db:
        now=clock.utcnow().astimezone(station_tz(db)).replace(tzinfo=None)
    body={'extension_ids':[a['id']],'dest_type':'extension','dest_id':c['id'],'temporary_mode':True,
          'starts_at':(now+timedelta(minutes=1)).isoformat(),'ends_at':(now+timedelta(minutes=2)).isoformat()}
    assert admin.post('/api/forwards',json=body).status_code==201
    with Session(admin.engine) as db:
        assert fwd.active_rules(db,a['id'])['always'].dest_id==b['id']
    fake_clock.advance(60)
    with Session(admin.engine) as db:
        assert fwd.active_rules(db,a['id'])['always'].dest_id==c['id']
    fake_clock.advance(60)
    with Session(admin.engine) as db:
        assert fwd.active_rules(db,a['id'])['always'].dest_id==b['id']
    assert admin.get('/api/forwards').json()[0]['dest_id']==b['id']


def test_individual_no_answer_timer(admin):
    a,b=mk_ext(admin,'1001','А'),mk_ext(admin,'1002','Б')
    put(admin,a,b,condition='no_answer',timeout_seconds=17)
    plan=internal(admin,'1002','1001')
    assert plan['steps'][0]['timeout']==17
    bad=admin.post('/api/forwards',json={'extension_ids':[a['id']],'dest_type':'extension','dest_id':b['id'],'timeout_seconds':1})
    assert bad.status_code==422

def test_new_temporary_and_cancel(admin, fake_clock):
    from datetime import timedelta

    from nodus import clock
    from nodus.stationtime import station_tz
    a,b=mk_ext(admin,'1001','А'),mk_ext(admin,'1002','Б')
    with Session(admin.engine) as db:
        end=clock.utcnow().astimezone(station_tz(db)).replace(tzinfo=None)+timedelta(minutes=1)
    body={'extension_ids':[a['id']],'dest_type':'extension','dest_id':b['id'],'temporary_mode':True,'ends_at':end.isoformat()}
    assert admin.post('/api/forwards',json=body).status_code==201
    row=admin.get('/api/forwards').json()[0]
    assert row['temporary_active'] is True and row['enabled'] is False
    assert admin.put(f"/api/forwards/{row['id']}",json={'dest_type':'extension','cancel_temporary':True}).status_code==200
    with Session(admin.engine) as db:
        assert fwd.active_rules(db,a['id'])=={}
    assert admin.post('/api/forwards',json=body).status_code==201
    assert admin.post(f"/api/forwards/extension/{a['id']}/disable").json()=={'count':1}
    with Session(admin.engine) as db:
        assert fwd.active_rules(db,a['id'])=={}
    body.pop('ends_at')
    assert admin.post('/api/forwards',json=body).status_code==422
