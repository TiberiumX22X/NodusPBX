"""Lifecycle regression tests on a local SQLite database; no station required.

SQLite type adapters are test-only. PostgreSQL migrations/index predicates need
separate validation on PostgreSQL before deployment.
"""

from datetime import timedelta

import pytest
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, dialect
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import Session

from nodus import clock, events_service
from nodus.models import Event


@compiles(JSONB, "sqlite")
def _jsonb_sqlite(element, compiler, **kw):
    return "JSON"


@compiles(sa.BigInteger, "sqlite")
def _bigint_sqlite(element, compiler, **kw):
    return "INTEGER"


@pytest.fixture()
def lifecycle_engine(tmp_path):
    engine = sa.create_engine("sqlite:///" + str(tmp_path / "events.db"))
    Event.__table__.create(engine)
    # Reuse the production PostgreSQL partial-index DDL: without the predicate
    # SQLite would turn postgresql_where into an unconditional unique index.
    index = next(i for i in Event.__table__.indexes if i.name == "uq_events_open")
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP INDEX uq_events_open")
        conn.exec_driver_sql(str(sa.schema.CreateIndex(index).compile(dialect=dialect())))
    yield engine
    engine.dispose()


def emit(db, key="7001", **kw):
    return events_service.emit(db, "phones", "phone_offline", "Телефон недоступен",
                               dedupe_key=key, recovery_managed=True, **kw)


def test_close_survives_new_session_and_escalation(lifecycle_engine):
    with Session(lifecycle_engine) as db:
        ev = emit(db)
        events_service.close(db, ev)
        eid = ev.id
        closed = ev.resolved_at
        db.commit()
    with Session(lifecycle_engine) as db:
        ev = emit(db, level="error")
        assert ev.id == eid and ev.count == 2
        assert ev.resolved_at is not None and ev.suppressed
        assert ev.resolved_at.replace(tzinfo=None) == closed.replace(tzinfo=None)
        assert db.scalar(sa.select(sa.func.count()).select_from(Event)
                         .where(Event.resolved_at.is_(None))) == 0
        other = emit(db, "7002")
        assert other.id != eid and other.resolved_at is None


def test_recovery_allows_new_incident_without_reopening_history(lifecycle_engine):
    with Session(lifecycle_engine) as db:
        ev = emit(db)
        events_service.close(db, ev)
        closed = ev.resolved_at
        assert events_service.resolve(db, "phone_offline", "7001") == 0
        assert not ev.suppressed and ev.resolved_at == closed
        # Re-closing an already closed historical row must not silence future incidents.
        events_service.close(db, ev)
        assert not ev.suppressed
        new = emit(db)
        assert new.id != ev.id and new.resolved_at is None


def test_automatic_resolution_and_ack_keep_existing_behavior(lifecycle_engine):
    with Session(lifecycle_engine) as db:
        ev = emit(db)
        events_service.acknowledge(db, ev.id, 1)
        repeated = emit(db)
        assert repeated.acknowledged_at is not None and repeated.resolved_at is None
        assert events_service.resolve(db, "phone_offline", "7001") == 1
        assert events_service.resolve(db, "phone_offline", "7001") == 0
        assert emit(db).id != ev.id


def test_discrete_new_incidents_are_not_suppressed(lifecycle_engine):
    with Session(lifecycle_engine) as db:
        ev = events_service.emit(db, "system", "unexpected_reboot", "Перезагрузка")
        events_service.close(db, ev)
        assert not ev.suppressed
        new = events_service.emit(db, "system", "unexpected_reboot", "Перезагрузка")
        assert new.id != ev.id and new.resolved_at is None


def test_purge_preserves_suppression_until_recovery(lifecycle_engine, monkeypatch):
    monkeypatch.setattr(events_service, "get_setting", lambda db, key: 30)
    with Session(lifecycle_engine) as db:
        ev = emit(db)
        events_service.close(db, ev)
        ev.resolved_at = clock.utcnow() - timedelta(days=100)
        assert events_service.purge(db) == 0
        assert emit(db).id == ev.id
        events_service.resolve(db, "phone_offline", "7001")
        assert events_service.purge(db) == 1


def test_repeat_refreshes_duration_and_details(lifecycle_engine):
    with Session(lifecycle_engine) as db:
        ev = emit(db)
        repeated = events_service.emit(db, "phones", "phone_offline", "Нет связи 200 ч",
                                       dedupe_key="7001", details={"hours": 200},
                                       recovery_managed=True)
        assert repeated.id == ev.id
        assert repeated.title == "Нет связи 200 ч" and repeated.details == {"hours": 200}


def test_existing_event_adopts_recovery_tracking(lifecycle_engine):
    with Session(lifecycle_engine) as db:
        ev = events_service.emit(db, "phones", "phone_offline", "Нет связи", dedupe_key="7001")
        assert not ev.recovery_managed
        assert emit(db).recovery_managed
        events_service.close(db, ev)
        assert emit(db).resolved_at is not None
