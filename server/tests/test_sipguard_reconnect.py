"""Recovery logging must distinguish reconnects from unexpected failures."""

import asyncio
import logging

import pytest

from nodus import sipguard_service as sg
from nodus.ami import AmiError


@pytest.fixture(autouse=True)
def enable_logger(monkeypatch):
    # Alembic fileConfig in earlier DB tests may disable already imported loggers.
    monkeypatch.setattr(sg.log, "disabled", False)


def test_watch_logs_recovery_and_closes_failed_connections(monkeypatch, caplog):
    clients = []

    class FakeAmi:
        closed = True

        async def connect(self):
            if len(clients) == 1:
                raise AmiError("Соединение с AMI потеряно")
            self.on_event({"Event": "InvalidPassword"})

        async def close(self):
            self.was_closed = True

    def factory():
        ami = FakeAmi()
        clients.append(ami)
        return ami

    async def noop(*args):
        pass

    async def pause(seconds):
        if len(clients) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(sg, "apply_acl", noop)
    monkeypatch.setattr(sg.hints_service, "apply_hints", noop)
    monkeypatch.setattr(sg.asyncio, "sleep", pause)
    with caplog.at_level(logging.INFO, logger="nodus.sipguard"):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(sg.watch(None, factory=factory))
    assert len(clients) == 2 and all(c.was_closed for c in clients)
    records = [r for r in caplog.records if r.name == "nodus.sipguard"]
    assert any("связь с AMI установлена" in r.message for r in records)
    assert sum(r.levelno == logging.WARNING for r in records) == 2
    assert not any(r.exc_info or r.levelno >= logging.ERROR for r in records)


def test_watch_preserves_traceback_for_unexpected_errors(monkeypatch, caplog):
    class BrokenAmi:
        async def connect(self):
            raise ValueError("unexpected failure")

        async def close(self):
            pass

    async def stop(seconds):
        raise asyncio.CancelledError

    monkeypatch.setattr(sg.asyncio, "sleep", stop)
    with caplog.at_level(logging.INFO, logger="nodus.sipguard"):
        with pytest.raises(asyncio.CancelledError):
            asyncio.run(sg.watch(None, factory=BrokenAmi))
    assert any(r.levelno == logging.ERROR and r.exc_info for r in caplog.records)
