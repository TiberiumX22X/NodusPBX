from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from nodus import agi_server
from nodus import numbering_service as ns
from nodus.models import AuditLog, Cdr
from tests.helpers import login, make_user
from tests.test_numbering import mk_ext, mk_range

pytest_plugins = ("tests.test_numbering",)


def setup_rights(admin):
    mk_range(admin)
    dirs = {d["name"]: d for d in admin.get("/api/directions").json()}
    city, intl = dirs["Город"], dirs["Международные"]
    admin.put(
        f"/api/directions/{city['id']}",
        json={"name": city["name"], "prefixes": ["8"], "sort_order": city["sort_order"]},
    )
    admin.put(
        f"/api/directions/{intl['id']}",
        json={"name": intl["name"], "prefixes": ["810"], "sort_order": intl["sort_order"]},
    )
    p = admin.post("/api/profiles", json={"name": "Офис", "max_call_seconds": 600}).json()
    admin.put(
        f"/api/profiles/{p['id']}/matrix",
        json={"cells": {d["id"]: d["name"] != "Международные" for d in dirs.values()}},
    )
    mk_ext(admin, "101", profile_id=p["id"])
    return dirs, p


def test_reorder_changes_display_but_keeps_longest_prefix(admin):
    dirs, p = setup_rights(admin)
    state = admin.get("/api/numbering/workspace").json()
    reordered = list(reversed(state["directions"]))
    result = admin.put(
        "/api/numbering/directions",
        json={"version": state["direction_version"], "directions": reordered},
    )
    assert result.status_code == 200, result.text
    assert [d["id"] for d in result.json()["directions"]] == [d["id"] for d in reordered]
    check = admin.get(
        "/api/numbering/check", params={"caller": "101", "dialled": "81012345"}
    ).json()
    assert not check["access"]["allowed"]
    assert check["access"]["direction"] == "Международные"
    assert "810" in str(check["access"]["trace"])


def test_direction_save_is_atomic_and_checks_version_and_duplicates(admin):
    dirs, p = setup_rights(admin)
    state = admin.get("/api/numbering/workspace").json()
    rows = state["directions"]
    rows[0]["name"] = rows[1]["name"]
    response = admin.put(
        "/api/numbering/directions",
        json={"version": state["direction_version"], "directions": rows},
    )
    assert response.status_code == 409
    assert admin.get("/api/directions").json()[0]["name"] == "Внутренние"
    state = admin.get("/api/numbering/workspace").json()
    city = dirs["Город"]
    admin.put(f"/api/directions/{city['id']}", json={"name": "Город", "prefixes": ["7"]})
    assert (
        admin.put(
            "/api/numbering/directions",
            json={"version": state["direction_version"], "directions": state["directions"]},
        ).status_code
        == 409
    )
    assert (
        admin.post("/api/directions", json={"name": "Копия", "prefixes": ["7"]}).status_code == 409
    )
    assert "Копия" not in [d["name"] for d in admin.get("/api/directions").json()]


def test_batch_can_swap_direction_names_without_unique_failure(admin):
    setup_rights(admin)
    state = admin.get("/api/numbering/workspace").json()
    rows = state["directions"]
    rows[1]["name"], rows[2]["name"] = rows[2]["name"], rows[1]["name"]
    r = admin.put(
        "/api/numbering/directions",
        json={"version": state["direction_version"], "directions": rows},
    )
    assert r.status_code == 200, r.text
    assert r.json()["directions"][1]["name"] == rows[1]["name"]


def test_matrix_batch_validation_does_not_partially_change_rights(admin):
    dirs, p = setup_rights(admin)
    admin.post("/api/profiles", json={"name": "Другой"})
    state = admin.get("/api/numbering/workspace").json()
    payload = [
        {"id": row["id"], "cells": {d["id"]: False for d in state["directions"]}}
        for row in state["profiles"]
    ]
    payload[1]["cells"] = {999: True}
    r = admin.put(
        "/api/numbering/matrix", json={"version": state["matrix_version"], "profiles": payload}
    )
    assert r.status_code == 422
    assert admin.get("/api/dial/check", params={"caller": "101", "dialled": "8917"}).json()[
        "allowed"
    ]
    payload[1]["cells"] = {d["id"]: False for d in state["directions"]}
    r = admin.put(
        "/api/numbering/matrix", json={"version": state["matrix_version"], "profiles": payload}
    )
    assert r.status_code == 200, r.text
    assert not admin.get("/api/dial/check", params={"caller": "101", "dialled": "8917"}).json()[
        "allowed"
    ]
    assert (
        admin.put(
            "/api/numbering/matrix", json={"version": state["matrix_version"], "profiles": payload}
        ).status_code
        == 409
    )


def test_exact_exception_does_not_open_longer_number_and_prefix_legacy_unchanged(admin):
    setup_rights(admin)
    r = admin.post("/api/exceptions", json={"pattern": "112", "allow": True, "match_type": "exact"})
    assert r.status_code == 201, r.text

    def check(n):
        return admin.get("/api/numbering/check", params={"caller": "101", "dialled": n}).json()[
            "access"
        ]

    assert check("112")["allowed"]
    assert not check("1123")["allowed"]
    assert (
        admin.put(
            f"/api/exceptions/{r.json()['id']}",
            json={"pattern": "112", "allow": True, "match_type": "prefix"},
        ).status_code
        == 200
    )
    assert check("1123")["allowed"]


def test_exact_exception_precedence_and_invalid_match_type(admin):
    dirs, p = setup_rights(admin)
    admin.post("/api/exceptions", json={"pattern": "8917", "allow": True, "profile_id": p["id"]})
    admin.post("/api/exceptions", json={"pattern": "8917", "allow": False, "match_type": "exact"})
    assert not admin.get("/api/dial/check", params={"caller": "101", "dialled": "8917"}).json()[
        "allowed"
    ]
    assert admin.get("/api/dial/check", params={"caller": "101", "dialled": "89170"}).json()[
        "allowed"
    ]
    assert (
        admin.post("/api/exceptions", json={"pattern": "1", "match_type": "unknown"}).status_code
        == 422
    )


def test_preview_is_read_only_and_separates_rights_from_route(admin):
    dirs, p = setup_rights(admin)
    with Session(admin.engine) as db:
        before = (
            db.scalar(select(func.count()).select_from(Cdr)),
            db.scalar(select(func.count()).select_from(AuditLog)),
        )
    result = admin.get("/api/numbering/check", params={"caller": "101", "dialled": "8917"}).json()
    assert result["access"]["allowed"] and not result["routing"]["usable"]
    assert result["routing"]["route"] is None
    assert result["access"]["profile_source"] == "личный профиль"
    assert result["access"]["profiles"][0]["name"] == "Офис"
    with Session(admin.engine) as db:
        assert before == (
            db.scalar(select(func.count()).select_from(Cdr)),
            db.scalar(select(func.count()).select_from(AuditLog)),
        )


def test_assignment_details_and_real_agi_profile_limit(admin):
    dirs, p = setup_rights(admin)
    mk_ext(admin, "102")
    admin.post("/api/groups", json={"name": "Отдел", "profile_id": p["id"]})
    details = next(
        row
        for row in admin.get("/api/numbering/workspace").json()["profiles"]
        if row["id"] == p["id"]
    )
    assert details["assigned_extensions"][0]["number"] == "101"
    assert details["assigned_groups"][0]["name"] == "Отдел"
    admin.put("/api/settings/calls.max_duration_seconds", json={"value": 900})
    with Session(admin.engine) as db:
        assert agi_server._limits(db, "101")["NODUS_MAXDUR"] == "600"
        assert agi_server._limits(db, "102")["NODUS_MAXDUR"] == "900"
        assert agi_server._limits(db)["NODUS_MAXDUR"] == "900"
        assert ns.effective_max_duration(db, "101") == 600


def test_exact_migration_blocks_unsafe_downgrade(admin):
    import pytest
    from alembic import command

    from tests.conftest import alembic_config

    setup_rights(admin)
    config = alembic_config(str(admin.engine.url))
    command.downgrade(config, "0071")
    command.upgrade(config, "head")
    admin.post("/api/exceptions", json={"pattern": "112", "allow": True, "match_type": "exact"})
    with pytest.raises(RuntimeError, match="точные исключения"):
        command.downgrade(config, "0071")
    with admin.engine.connect() as conn:
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0072"


def test_old_config_import_defaults_to_prefix(admin):
    from nodus import config_service
    from nodus.models import DialRule

    setup_rights(admin)
    admin.post("/api/exceptions", json={"pattern": "112", "allow": True})
    with Session(admin.engine) as db:
        payload = config_service.export_payload(db)
        for row in payload["sections"]["dial_rules"]:
            row.pop("match_type")
        config_service.apply(db, payload)
        db.commit()
        assert all(r.match_type == "prefix" for r in db.scalars(select(DialRule)))


def test_workspace_requires_numbering_permission(client, fake_clock):
    make_user(client.engine, "plain", role="operator")
    login(client, "plain")
    assert client.get("/api/numbering/workspace").status_code == 403
    assert (
        client.get("/api/numbering/check", params={"caller": "101", "dialled": "112"}).status_code
        == 403
    )
    assert (
        client.put(
            "/api/numbering/directions", json={"version": "old", "directions": []}
        ).status_code
        == 403
    )
    assert (
        client.put("/api/numbering/matrix", json={"version": "old", "profiles": []}).status_code
        == 403
    )
    assert (
        client.put(
            "/api/exceptions/1", json={"pattern": "112", "match_type": "exact", "allow": True}
        ).status_code
        == 403
    )
