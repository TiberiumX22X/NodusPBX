"""Минимальный клиент AMI (интерфейс управления Asterisk): вход и вызов (Originate).

Слушает только 127.0.0.1; секрет и порт берутся из окружения (NODUS_AMI_SECRET, NODUS_AMI_PORT).
Один клиент — одно соединение; вызовы идут асинхронно, итог каждого приходит событием
OriginateResponse с тем же ActionID.
"""

from __future__ import annotations

import asyncio
import itertools
import os
from collections.abc import Callable
from typing import Any

USER = "nodus"
# Reason из OriginateResponse: 4 — ответили, 5 — занято, 1 и 0 — не ответили
REASONS = {"4": "answered", "5": "busy", "1": "no_answer", "0": "no_answer"}


class AmiError(Exception):
    pass


def settings_from_env() -> tuple[str, int, str]:
    secret = os.environ.get("NODUS_AMI_SECRET", "")
    if not secret:
        raise AmiError("Не задан NODUS_AMI_SECRET (его записывает asterisk-setup.sh)")
    return "127.0.0.1", int(os.environ.get("NODUS_AMI_PORT", "5038")), secret


class Ami:
    def __init__(self, host: str, port: int, secret: str, user: str = USER) -> None:
        self.host, self.port, self.secret, self.user = host, port, secret, user
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._ids = itertools.count(1)
        self._waiters: dict[str, asyncio.Future[dict[str, str]]] = {}
        self._orig: dict[str, asyncio.Future[dict[str, str]]] = {}
        # списковые действия: события копятся до «EventList: Complete»
        self._lists: dict[str, tuple[list[dict[str, str]], asyncio.Future[Any]]] = {}
        self._task: asyncio.Task[None] | None = None
        self.closed = False  # соединение закрыто или потеряно
        self.on_event: Callable[[dict[str, str]], None] | None = None  # прочие события AMI

    async def connect(self, timeout: float = 10.0) -> None:
        try:
            self._reader, self._writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port), timeout
            )
            await asyncio.wait_for(self._reader.readline(), timeout)  # «Asterisk Call Manager/…»
        except (OSError, TimeoutError) as e:
            raise AmiError(f"Нет связи с Asterisk (AMI {self.host}:{self.port}): {e}") from e
        self._task = asyncio.create_task(self._read_loop())
        res = await self.action("Login", Username=self.user, Secret=self.secret)
        if res.get("Response") != "Success":
            await self.close()
            raise AmiError("AMI: вход отклонён: " + res.get("Message", "неверный секрет"))

    async def close(self) -> None:
        if self._task:
            self._task.cancel()
        if self._writer:
            self._writer.close()
        self._fail_all(AmiError("Соединение с AMI закрыто"))

    def _fail_all(self, exc: Exception) -> None:
        for fut in (*self._waiters.values(), *self._orig.values()):
            if not fut.done():
                fut.set_exception(exc)
        for _, lfut in self._lists.values():
            if not lfut.done():
                lfut.set_exception(exc)
        self._waiters.clear()
        self._orig.clear()
        self._lists.clear()

    async def _read_loop(self) -> None:
        reader = self._reader
        if reader is None:
            return
        msg: dict[str, str] = {}
        try:
            while True:
                raw = await reader.readline()
                if not raw:
                    break
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line:
                    key, _, value = line.partition(":")
                    key = key.strip()
                    if (
                        key == "Output" and "Output" in msg
                    ):  # вывод команды приходит строками «Output:»
                        msg[key] += "\n" + value.removeprefix(" ")
                    else:
                        msg[key] = value.strip() if key != "Output" else value.removeprefix(" ")
                    continue
                if msg:
                    self._dispatch(msg)
                    msg = {}
        except (OSError, asyncio.IncompleteReadError):
            pass
        self.closed = True
        self._fail_all(AmiError("Соединение с AMI потеряно"))

    def _dispatch(self, msg: dict[str, str]) -> None:
        aid = msg.get("ActionID", "")
        if aid in self._lists:
            events, lfut = self._lists[aid]
            if msg.get("Response") == "Error":
                self._lists.pop(aid)
                lfut.set_exception(AmiError(msg.get("Message", "AMI: ошибка")))
            elif msg.get("EventList") == "Complete":
                self._lists.pop(aid)
                lfut.set_result(events)
            elif "Event" in msg:
                events.append(msg)
            return
        if msg.get("Event") == "OriginateResponse":
            fut = self._orig.pop(aid, None)
        elif "Response" in msg and "Event" not in msg:
            # у событий безопасности (ChallengeResponseFailed, InvalidPassword) есть заголовок
            # «Response» (дайджест клиента): ответ на действие — только сообщение без «Event»
            fut = self._waiters.pop(aid, None)
        else:
            if self.on_event is not None and "Event" in msg:
                try:
                    self.on_event(msg)
                except Exception:  # noqa: BLE001, S110
                    pass  # ошибка обработчика не должна рвать чтение AMI
            return
        if fut is not None and not fut.done():
            fut.set_result(msg)

    async def _send(self, name: str, aid: str, fields: dict[str, Any]) -> None:
        if self._writer is None:
            raise AmiError("AMI не подключён")
        lines = [f"Action: {name}", f"ActionID: {aid}"]
        for k, v in fields.items():
            for item in v if isinstance(v, list) else [v]:
                text = str(item)
                if "\r" in text or "\n" in text:
                    raise AmiError("Перевод строки в поле AMI")
                lines.append(f"{k}: {text}")
        self._writer.write(("\r\n".join(lines) + "\r\n\r\n").encode())
        await self._writer.drain()

    async def action(self, name: str, timeout: float = 15.0, **fields: Any) -> dict[str, str]:
        aid = f"a{next(self._ids)}"
        fut: asyncio.Future[dict[str, str]] = asyncio.get_running_loop().create_future()
        self._waiters[aid] = fut
        await self._send(name, aid, fields)
        try:
            return await asyncio.wait_for(fut, timeout)
        except TimeoutError as e:
            self._waiters.pop(aid, None)
            raise AmiError(f"AMI: {name}: нет ответа") from e

    async def command(self, command: str, timeout: float = 20.0) -> str:
        """Выполнить команду консоли Asterisk и вернуть её вывод."""
        res = await self.action("Command", timeout=timeout, Command=command)
        if res.get("Response") == "Error":
            raise AmiError(res.get("Message", "Asterisk не выполнил команду"))
        return res.get("Output", "")

    async def action_list(
        self, name: str, timeout: float = 15.0, **fields: Any
    ) -> list[dict[str, str]]:
        """Действие, которое отвечает списком событий (ConfbridgeList, CoreShowChannels)."""
        aid = f"l{next(self._ids)}"
        fut: asyncio.Future[list[dict[str, str]]] = asyncio.get_running_loop().create_future()
        self._lists[aid] = ([], fut)
        await self._send(name, aid, fields)
        try:
            return await asyncio.wait_for(fut, timeout)
        except TimeoutError as e:
            self._lists.pop(aid, None)
            raise AmiError(f"AMI: {name}: нет ответа") from e

    async def originate(self, wait: float, **fields: Any) -> str:
        """Звонит и ждёт итог: answered, busy, no_answer или failed."""
        aid = f"o{next(self._ids)}"
        loop = asyncio.get_running_loop()
        done: asyncio.Future[dict[str, str]] = loop.create_future()
        queued: asyncio.Future[dict[str, str]] = loop.create_future()
        self._orig[aid] = done
        self._waiters[aid] = queued
        await self._send("Originate", aid, {**fields, "Async": "true"})
        try:
            first = await asyncio.wait_for(queued, 15)
            if first.get("Response") != "Success":
                return "failed"
            res = await asyncio.wait_for(done, wait)
        except TimeoutError:
            return "no_answer"
        finally:
            self._orig.pop(aid, None)
            self._waiters.pop(aid, None)
        if res.get("Response") == "Success":
            return "answered"
        return REASONS.get(res.get("Reason", ""), "failed")

    async def originate_queued(self, **fields: Any) -> bool:
        """Ставит вызов в очередь и не ждёт ответа абонента (звонок продолжится без нас)."""
        aid = f"o{next(self._ids)}"
        queued: asyncio.Future[dict[str, str]] = asyncio.get_running_loop().create_future()
        self._waiters[aid] = queued
        await self._send("Originate", aid, {**fields, "Async": "true"})
        try:
            first = await asyncio.wait_for(queued, 15)
        except TimeoutError as e:
            self._waiters.pop(aid, None)
            raise AmiError("AMI: Originate: нет ответа") from e
        return first.get("Response") == "Success"
