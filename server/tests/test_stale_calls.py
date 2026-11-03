from datetime import timedelta

from sqlalchemy.orm import Session

from nodus import clock, stale_calls
from nodus.models import Cdr


def _cdr(db, uid, caller, callee, age):
    c = Cdr(uniqueid=uid, caller=caller, callee=callee, direction="internal",
            disposition="in_progress", started_at=clock.utcnow() - timedelta(seconds=age))  # fmt: skip
    db.add(c)
    db.flush()
    return c


def test_close_stale_closes_only_calls_without_channel(client):
    with Session(client.engine) as db:
        lost = _cdr(db, "u1", "6000", "7001", 300)  # приглашение без ответа: канала нет
        young = _cdr(db, "u2", "6000", "7002", 10)  # ещё соединяется
        alive = _cdr(db, "u3", "7000", "7003", 300)  # у 7003 есть канал
        byid = _cdr(db, "u4", "89001112233", "7009", 300)  # найдётся по Uniqueid
        n = stale_calls.close_stale(
            db,
            [{"Channel": "PJSIP/7003-0000001a", "Uniqueid": "x"},
             {"Channel": "PJSIP/trunk-1-0000001b", "Uniqueid": "u4"}],
        )  # fmt: skip
        assert n == 1
        assert lost.ended_at is not None and lost.disposition == "no_answer"
        assert young.ended_at is None and alive.ended_at is None and byid.ended_at is None
