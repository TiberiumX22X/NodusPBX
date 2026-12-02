import pytest

from nodus import provisioning as pv
from nodus.provisioning_fanvil import FANVIL_J6_EXAMPLE as example


@pytest.mark.parametrize("offset,code", [("+5", 20), ("+5:30", 22), ("-3:30", -14), ("+0", 0)])
def test_fanvil_datetime_subsection_and_zone(offset, code):
    ctx = pv.sample_context(18)
    ctx["tz_utc"] = offset
    ctx["ntp_server"] = "192.0.2.2"
    text = pv.render(example["template_body"], example["content_type"], ctx)
    block = text.split("<PHONE FEATURE MODULE>")[1].split("<SIP CONFIG MODULE>")[0]
    assert "--DateTime Config--:" in block
    assert "Enable SNTP :1" in block
    assert "SNTP Server :192.0.2.2" in block
    assert f"Time Zone :{code}\n" in block
    assert "DST Type :0" in block


def test_fanvil_auto_keeps_existing_zone():
    ctx = pv.sample_context(18)
    ctx["tz_utc"] = ""
    text = pv.render(example["template_body"], example["content_type"], ctx)
    assert "Time Zone :" not in text


@pytest.mark.parametrize("percent,level", [(0, 1), (1, 1), (50, 8), (75, 12), (100, 16)])
def test_fanvil_screen_params(percent, level):
    ctx = pv.sample_context(18)
    ctx.update(brightness=percent, screensaver=True, language="en", auto_answer=True)
    text = pv.render(example["template_body"], example["content_type"], ctx)
    assert f"LCD Luminance Level:{level}\n" in text
    assert "Timeout To Screensaver :7200" in text
    assert "Default Language :en" in text
    assert "SIP1 Auto Answer :1" in text and "SIP2 Auto Answer :1" in text
    ctx.update(screensaver=False, auto_answer=False, number2=None, language="ru")
    text = pv.render(example["template_body"], example["content_type"], ctx)
    assert "Timeout To Screensaver :0" in text
    assert "SIP1 Auto Answer :0" in text and "SIP2 Auto Answer :0" in text
    assert "Default Language :ru" in text


@pytest.mark.parametrize("fmt,code", list(enumerate([0, 2, 4, 6, 8, 9])))
@pytest.mark.parametrize("time", [0, 1])
def test_fanvil_date_time_formats(fmt, code, time):
    ctx = pv.sample_context(18)
    ctx.update(date_format=fmt, time_format=time)
    text = pv.render(example["template_body"], example["content_type"], ctx)
    assert f"Date Display Style :{code}\n" in text
    assert f"Time Display Style :{1 - time}\n" in text


def test_fanvil_profile_and_device_precedence():
    from types import SimpleNamespace

    from nodus.phone_profiles import effective_params

    class Db:
        def get(self, model, identity):
            return SimpleNamespace(
                params={
                    "brightness": 50,
                    "screensaver": True,
                    "language": "en",
                    "auto_answer": True,
                }
            )

    model = SimpleNamespace(params={"brightness": 100, "auto_answer": False})
    device = SimpleNamespace(profile_id=1, params={"brightness": 0, "screensaver": False})
    params = effective_params(Db(), device, model)
    ctx = pv.sample_context(18)
    ctx.update(params)
    text = pv.render(example["template_body"], example["content_type"], ctx)
    assert "LCD Luminance Level:1" in text
    assert "Timeout To Screensaver :0" in text
    assert "Default Language :en" in text
    assert "SIP1 Auto Answer :1" in text


def test_fanvil_migration_updates_only_stock(monkeypatch):
    import importlib.util
    from pathlib import Path

    import sqlalchemy as sa

    path = Path(__file__).resolve().parents[2] / "migrations/versions/0077_fanvil_params.py"
    spec = importlib.util.spec_from_file_location("fanvil_migration_sql", path)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = sa.create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "CREATE TABLE phone_models (id integer, vendor text, is_deleted boolean, template_body text, params text)"
            )
        )
        rows = [
            {"id": i, "vendor": "Fanvil", "deleted": False, "body": old}
            for i, old in enumerate(migration.KNOWN_BODIES, 1)
        ]
        rows += [
            {"id": 100, "vendor": "Fanvil", "deleted": False, "body": "custom"},
            {"id": 101, "vendor": "Other", "deleted": False, "body": migration.KNOWN_BODIES[0]},
            {"id": 102, "vendor": "Fanvil", "deleted": True, "body": migration.KNOWN_BODIES[0]},
        ]
        for row in rows:
            conn.execute(
                sa.text("INSERT INTO phone_models VALUES (:id,:vendor,:deleted,:body,'preserved')"),
                row,
            )
        monkeypatch.setattr(migration.op, "get_bind", lambda: conn)
        migration.upgrade()
        migration.upgrade()
        got = conn.execute(sa.text("SELECT id,template_body,params FROM phone_models")).all()
        for identity, body, params in got:
            assert params == "preserved"
            if identity < 100:
                assert body == example["template_body"]
            else:
                assert body == next(r["body"] for r in rows if r["id"] == identity)
    engine.dispose()
