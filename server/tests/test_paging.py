import asyncio
import io
import socket
import struct
import time
import wave

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from nodus import paging_service as ps
from nodus.ami import Ami, AmiError
from nodus.models import PageJob
from tests.helpers import login_admin, make_user


@pytest.fixture()
def admin(client, fake_clock, tmp_path):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.post("/api/ranges", json={"range_start": "1000", "range_end": "1999"})
    client.put("/api/settings/ivr.sounds_dir", json={"value": str(tmp_path / "sounds")})
    return client


def wav_bytes(seconds=0.1):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"\x10\x00" * int(8000 * seconds))
    return buf.getvalue()


def mk_ext(c, number, group_ids=()):
    r = c.post(
        "/api/extensions",
        json={"number": number, "name": f"Т{number}", "group_ids": list(group_ids)},
    )
    assert r.status_code == 201, r.text
    return r.json()


def register(c, *numbers):
    exp = int(time.time()) + 3600
    with c.engine.begin() as conn:
        for n in numbers:
            conn.execute(
                sa.text(
                    "insert into ps_contacts (id, uri, endpoint, expiration_time) "
                    "values (:i, :u, :e, :x)"
                ),
                {"i": f"{n};@x", "u": f"sip:{n}@127.0.0.1", "e": n, "x": exp},
            )


def upload(c, name="Сообщение"):
    r = c.post("/api/sounds", params={"name": name}, content=wav_bytes())
    assert r.status_code == 201, r.text
    return r.json()


class FakeAmi:
    """Сервер AMI: принимает вход и вызовы, отвечает по правилам results[номер]."""

    def __init__(self, results):
        self.results, self.calls, self.active, self.peak = results, [], 0, 0
        self.server = None

    async def start(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        return self.server.sockets[0].getsockname()[1]

    async def handle(self, r, w):
        w.write(b"Asterisk Call Manager/9.0.0\r\n")
        while True:
            msg = {}
            while True:
                line = (await r.readline()).decode().strip()
                if not line:
                    break
                k, _, v = line.partition(":")
                if k.strip() == "Variable":
                    msg.setdefault("Vars", []).append(v.strip())
                    msg.setdefault("Variable", v.strip())
                    continue
                msg[k.strip()] = v.strip()
            if not msg:
                return
            aid = msg["ActionID"]
            if msg["Action"] == "Login":
                ok = msg["Secret"] == "s3cret"
                w.write(
                    f"Response: {'Success' if ok else 'Error'}\r\nActionID: {aid}\r\n\r\n".encode()
                )
            elif msg["Action"] == "Originate":
                number = msg["Channel"].split("/")[1]
                self.calls.append(msg)
                w.write(f"Response: Success\r\nActionID: {aid}\r\n\r\n".encode())
                asyncio.create_task(self.finish(w, aid, number))
            await w.drain()

    async def finish(self, w, aid, number):
        self.active += 1
        self.peak = max(self.peak, self.active)
        await asyncio.sleep(0.05)
        res = self.results.get(number, "answered")
        reason = {"answered": "4", "busy": "5", "no_answer": "1"}[res]
        ok = "Success" if res == "answered" else "Failure"
        w.write(
            f"Event: OriginateResponse\r\nActionID: {aid}\r\nResponse: {ok}\r\n"
            f"Reason: {reason}\r\n\r\n".encode()
        )
        await w.drain()
        self.active -= 1


def run(coro):
    return asyncio.run(coro)


def test_ami_login_and_originate_results():
    async def go():
        fake = FakeAmi({"1002": "busy", "1003": "no_answer"})
        port = await fake.start()
        ami = Ami("127.0.0.1", port, "s3cret")
        await ami.connect()
        out = [await ami.originate(5, Channel=f"PJSIP/{n}") for n in ("1001", "1002", "1003")]
        await ami.close()
        bad = Ami("127.0.0.1", port, "wrong")
        with pytest.raises(AmiError):
            await bad.connect()
        with pytest.raises(AmiError):
            await Ami("127.0.0.1", 1, "x").connect(timeout=1)
        return out

    assert run(go()) == ["answered", "busy", "no_answer"]


def test_audience_and_start_validation(admin):
    g = admin.post("/api/groups", json={"name": "Цех", "paging_priority": 5}).json()
    mk_ext(admin, "1001", [g["id"]])
    mk_ext(admin, "1002")
    register(admin, "1001")
    info = admin.get("/api/paging/audience").json()
    assert info["all"] == {"total": 2, "online": 1}
    grp = [x for x in info["groups"] if x["name"] == "Цех"][0]
    assert (grp["total"], grp["online"]) == (1, 1)
    s = upload(admin)
    assert admin.post("/api/paging", json={"sound_id": 999}).status_code == 422
    assert (
        admin.post("/api/paging", json={"sound_id": s["id"], "group_ids": [999]}).status_code == 422
    )
    assert admin.post("/api/paging", json={"sound_id": s["id"], "mode": "x"}).status_code == 422
    # multicast без адреса
    assert (
        admin.post("/api/paging", json={"sound_id": s["id"], "mode": "multicast"}).status_code
        == 409
    )
    r = admin.post("/api/paging", json={"sound_id": s["id"], "group_ids": [g["id"]]})
    assert r.status_code == 201 and r.json()["total"] == 1 and r.json()["status"] == "queued"
    jid = r.json()["id"]
    assert admin.get(f"/api/paging/jobs/{jid}").json()["items"] == [
        {"number": "1001", "result": None}
    ]
    assert admin.post(f"/api/paging/jobs/{jid}/cancel").json()["status"] == "cancelled"
    assert admin.post(f"/api/paging/jobs/{jid}/cancel").status_code == 409
    # нет никого на связи
    with admin.engine.begin() as c:
        c.execute(sa.text("delete from ps_contacts"))
    assert admin.post("/api/paging", json={"sound_id": s["id"]}).status_code == 409


def test_run_job_pool_and_results(admin):
    nums = [f"10{i:02d}" for i in range(1, 9)]
    for n in nums:
        mk_ext(admin, n)
    register(admin, *nums)
    admin.put("/api/settings/paging.sip_pool", json={"value": 3})
    s = upload(admin)
    jid = admin.post("/api/paging", json={"sound_id": s["id"]}).json()["id"]

    async def go():
        fake = FakeAmi({"1002": "busy", "1003": "no_answer"})
        port = await fake.start()
        await ps.run_job(admin.engine, jid, lambda: Ami("127.0.0.1", port, "s3cret"))
        return fake

    fake = run(go())
    assert len(fake.calls) == 8 and fake.peak <= 3
    c = fake.calls[0]
    assert c["Context"] == "nodus-page" and c["Variable"].startswith("NODUS_SOUND=")
    assert c["Timeout"] == "20000" and c["Channel"] == "PJSIP/1001"
    job = admin.get(f"/api/paging/jobs/{jid}").json()
    assert job["status"] == "done"
    assert (job["answered"], job["busy"], job["no_answer"], job["failed"]) == (6, 1, 1, 0)
    assert {i["number"]: i["result"] for i in job["items"]}["1002"] == "busy"


def test_run_job_ami_down_and_cancel(admin):
    for n in ("1001", "1002"):
        mk_ext(admin, n)
    register(admin, "1001", "1002")
    s = upload(admin)
    jid = admin.post("/api/paging", json={"sound_id": s["id"]}).json()["id"]
    run(ps.run_job(admin.engine, jid, lambda: Ami("127.0.0.1", 1, "x")))
    job = admin.get(f"/api/paging/jobs/{jid}").json()
    assert job["status"] == "failed" and "Нет связи с Asterisk" in job["error"]
    # отмена до начала: остальные адресаты пропущены
    jid2 = admin.post("/api/paging", json={"sound_id": s["id"]}).json()["id"]
    with Session(admin.engine) as db:
        db.get(PageJob, jid2).cancel_requested = True
        db.commit()

    async def go():
        fake = FakeAmi({})
        port = await fake.start()
        await ps.run_job(admin.engine, jid2, lambda: Ami("127.0.0.1", port, "s3cret"))
        return fake

    fake = run(go())
    job = admin.get(f"/api/paging/jobs/{jid2}").json()
    assert job["status"] == "cancelled" and len(fake.calls) <= 2


def test_ulaw_and_multicast_stream(admin, tmp_path):
    assert ps._ulaw(0) == 0xFF and ps._ulaw(-1) == 0x7F and ps._ulaw(32767) == 0x80
    p = tmp_path / "m.wav"
    p.write_bytes(wav_bytes(0.1))
    frames = ps.pcmu_frames(str(p))
    assert len(frames) == 5 and all(len(f) == 160 for f in frames)
    rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    rx.bind(("", 0))  # noqa: S104
    port = rx.getsockname()[1]
    mreq = struct.pack("4s4s", socket.inet_aton("224.0.1.75"), socket.inet_aton("0.0.0.0"))  # noqa: S104
    try:
        rx.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    except OSError:
        pytest.skip("в этой среде нет multicast")
    rx.settimeout(2)
    sent = run(ps.send_multicast(str(p), "224.0.1.75", port, 1))
    assert sent == 5
    data, _ = rx.recvfrom(2000)
    assert len(data) == 172 and data[0] == 0x80 and data[1] & 0x7F == 0  # RTP, PCMU
    rx.close()


def test_multicast_job_and_settings_validation(admin):
    mk_ext(admin, "1001")
    register(admin, "1001")
    assert (
        admin.put("/api/settings/paging.multicast_address", json={"value": "10.0.0.1"}).status_code
        == 422
    )
    assert (
        admin.put(
            "/api/settings/paging.multicast_address", json={"value": "224.0.1.75"}
        ).status_code
        == 200
    )
    s = upload(admin)
    r = admin.post("/api/paging", json={"sound_id": s["id"], "mode": "multicast"})
    assert r.status_code == 201 and r.json()["audience"]["kind"] == "all"
    jid = r.json()["id"]
    admin.put("/api/settings/paging.multicast_port", json={"value": 45004})
    run(ps.run_job(admin.engine, jid))
    assert admin.get(f"/api/paging/jobs/{jid}").json()["status"] == "done"
