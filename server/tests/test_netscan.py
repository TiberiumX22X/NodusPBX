import pytest

from nodus import netscan_service as ns
from tests.helpers import login, login_admin, make_user
from tests.test_phones import mk_model

GS = "Server: Grandstream\n<title>GXP2170</title>"


@pytest.fixture(autouse=True)
def _clean():
    ns.reset()
    yield
    ns.reset()


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def fake_probe(ip):
    return {
        "192.168.5.10": {"port": 80, "text": GS, "server": "GS"},
        "192.168.5.11": {"port": 80, "text": "Yealink SIP-T46U", "server": ""},
        "192.168.5.12": {"port": 80, "text": "<html>printer</html>", "server": "x"},
    }.get(ip)


ARP = {
    "192.168.5.10": "000b82aabb01",
    "192.168.5.13": "c074ad000001",
    "192.168.9.9": "aaaaaaaaaaaa",
}


def run(cidr="192.168.5.0/24", **kw):
    return ns.start(cidr, probe=fake_probe, arp=lambda: ARP, ping=lambda ip: None, wait=True, **kw)


@pytest.mark.parametrize("raw", ["8.8.8.0/24", "127.0.0.0/24", "10.0.0.0/16", "abc", "::1/128", ""])
def test_parse_rejects(raw):
    with pytest.raises(ns.ScanError):
        ns.parse_cidr(raw)


def test_parse_ok():
    assert str(ns.parse_cidr("192.168.5.77/24")) == "192.168.5.0/24"
    assert ns.parse_cidr("10.1.0.0/21").num_addresses == 2048


def test_fingerprint():
    assert ns.fingerprint(GS) == ("Grandstream", "GXP2170")
    assert ns.fingerprint("Yealink SIP-T46U") == ("Yealink", "SIP-T46U")
    assert ns.fingerprint("<html>router</html>") == ("", "")


def test_scan_rows_and_arp(tmp_path):
    job = run()
    assert job.state == "done" and job.done == 254
    rows = {r["ip"]: r for r in ns.describe(job)}
    assert set(rows) == {"192.168.5.10", "192.168.5.11", "192.168.5.12", "192.168.5.13"}
    assert (
        rows["192.168.5.10"]["vendor"] == "Grandstream"
        and rows["192.168.5.10"]["model"] == "GXP2170"
    )
    assert rows["192.168.5.10"]["mac"] == "000b82aabb01"
    assert rows["192.168.5.11"]["mac"] is None and rows["192.168.5.11"]["is_phone"]
    assert not rows["192.168.5.12"]["is_phone"]
    assert (
        rows["192.168.5.13"]["vendor"] == "Grandstream" and not rows["192.168.5.13"]["web"]
    )  # по OUI


def test_arp_file(tmp_path):
    f = tmp_path / "arp"
    f.write_text(
        "IP address HW type Flags HW address Mask Device\n"
        "10.0.0.5 0x1 0x2 00:0b:82:aa:bb:01 * eth0\n"
        "10.0.0.6 0x1 0x0 00:00:00:00:00:00 * eth0\n"
    )
    assert ns.read_arp(str(f)) == {"10.0.0.5": "000b82aabb01"}
    assert ns.read_arp(str(tmp_path / "none")) == {}


def test_api_flow_and_registered(admin, monkeypatch):
    monkeypatch.setattr(ns, "http_probe", fake_probe)
    monkeypatch.setattr(ns, "read_arp", lambda: ARP)
    monkeypatch.setattr(ns, "_ping", lambda ip: None)
    m = mk_model(admin, name="GXP2170")
    assert admin.post("/api/network-scan", json={"cidr": "8.8.8.0/24"}).status_code == 422
    r = admin.post("/api/network-scan", json={"cidr": "192.168.5.0/24"})
    assert r.status_code == 202 and r.json()["total"] == 254
    for _ in range(100):
        out = admin.get("/api/network-scan").json()
        if out["state"] != "running":
            break
    assert out["state"] == "done"
    row = next(x for x in out["rows"] if x["ip"] == "192.168.5.10")
    assert (
        row["mac"] == "00:0B:82:AA:BB:01" and row["model_id"] == m["id"] and not row["registered"]
    )
    assert (
        admin.post("/api/devices", json={"mac": row["mac"], "model_id": m["id"]}).status_code == 201
    )
    out = admin.get("/api/network-scan").json()
    assert next(x for x in out["rows"] if x["ip"] == "192.168.5.10")["registered"]
    assert admin.get("/api/network-scan/suggest").status_code == 200


def test_one_scan_at_a_time(admin):
    import threading

    gate = threading.Event()
    ns.start("192.168.5.0/30", probe=lambda ip: gate.wait(3) and None, arp=lambda: {},
             ping=lambda ip: None)  # fmt: skip
    with pytest.raises(ns.ScanError, match="уже идёт"):
        ns.start("192.168.5.0/30", probe=fake_probe, arp=lambda: {}, ping=lambda ip: None)
    r = admin.post("/api/network-scan", json={"cidr": "192.168.5.0/24"})
    assert r.status_code == 409
    gate.set()


def test_permission(client):
    make_user(client.engine, "op", role="auditor", totp=False)
    login(client, "op")
    assert client.post("/api/network-scan", json={"cidr": "192.168.5.0/24"}).status_code in (
        401,
        403,
    )
    assert client.get("/api/network-scan").status_code in (401, 403)
