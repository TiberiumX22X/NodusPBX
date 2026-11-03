import json
import subprocess

import pytest

from nodus import os_apply as oa

IFACES = """\
# loopback
auto lo
iface lo inet loopback

allow-hotplug ens33
iface ens33 inet static
    address 10.0.0.5/24
    gateway 10.0.0.1
    dns-nameservers 8.8.8.8

auto ens34
iface ens34 inet dhcp
"""
NEW = {"interface": "ens33", "address": "10.0.0.20", "prefix": 24, "gateway": "10.0.0.1",
       "dns": ["10.0.0.2", "10.0.0.3"], "wait": 60}  # fmt: skip


class Runner:
    def __init__(self):
        self.calls, self.fail_on, self.active = [], None, {"networking.service"}

    def __call__(self, args, check=True):
        self.calls.append(args)
        if self.fail_on and args[:2] == self.fail_on:
            if check:
                raise oa.OsError("сбой " + " ".join(args))
            return subprocess.CompletedProcess(args, 1, "", "сбой")
        out = ""
        if args[:2] == ["systemctl", "is-active"]:
            ok = args[-1] in self.active
            return subprocess.CompletedProcess(args, 0 if ok else 3, "", "")
        if args[:3] == ["ip", "-j", "-4"]:
            out = json.dumps([{"addr_info": [{"local": "10.0.0.5"}]}])
        if args[:1] == ["nmcli"] and "GENERAL.CONNECTION" in args:
            out = "Wired connection 1\n"
        return subprocess.CompletedProcess(args, 0, out, "")

    def names(self):
        return [" ".join(c[:3]) for c in self.calls]


@pytest.fixture()
def env(tmp_path, monkeypatch):
    root = tmp_path / "root"
    (root / "etc/network").mkdir(parents=True)
    (root / "etc/network/interfaces").write_text(IFACES)
    (root / "etc/resolv.conf").write_text("search corp.local\nnameserver 8.8.8.8\n")
    (root / "etc/hosts").write_text("127.0.0.1\tlocalhost\n127.0.1.1\told\n")
    (tmp_path / "nodus.env").write_text("NODUS_HOST=10.0.0.5\nNODUS_PORT=8000\n")
    r = Runner()
    monkeypatch.setattr(oa, "ROOT", root)
    monkeypatch.setattr(oa, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(oa, "BACKUP_DIR", tmp_path / "bk")
    monkeypatch.setattr(oa, "ENV_FILE", tmp_path / "nodus.env")
    monkeypatch.setattr(oa, "run", r)
    r.root, r.tmp = root, tmp_path
    return r


@pytest.mark.parametrize("bad", [
    {"address": "10.0.0.300"}, {"gateway": "10.1.0.1"}, {"gateway": "10.0.0.20"},
    {"prefix": 31}, {"prefix": 4}, {"interface": "lo"}, {"interface": "eth0;reboot"},
    {"dns": ["a.b"]}, {"dns": ["1.1.1.1"] * 4}, {"wait": 5}, {"wait": 5000}, {"address": "127.0.0.1"},
    {"address": "10.0.0.255"},
])  # fmt: skip
def test_validate_rejects(bad):
    with pytest.raises(oa.OsError):
        oa.validate_network(NEW | bad)


def test_validate_ok():
    assert oa.validate_network(NEW)["dns"] == ["10.0.0.2", "10.0.0.3"]


def test_strip_iface_removes_only_that_interface():
    out = oa.strip_iface(IFACES, "ens33")
    assert "ens33" not in out and "address 10.0.0.5/24" not in out
    assert (
        "iface lo inet loopback" in out and "auto ens34" in out and "iface ens34 inet dhcp" in out
    )
    assert oa.strip_iface("auto a b\niface a inet dhcp\n", "a").splitlines()[0] == "auto b"


def test_detect_backend(env):
    assert oa.detect_backend("ens33") == "ifupdown"
    with pytest.raises(oa.OsError):
        oa.detect_backend("ens99")
    env.active.add("systemd-networkd.service")
    assert oa.detect_backend("ens99") == "networkd"


def test_apply_ifupdown_rewrites_files_and_sets_timer_before_restart(env):
    msg = oa.apply_network(NEW)
    assert "60" in msg
    cfg = (env.root / "etc/network/interfaces").read_text()
    assert "address 10.0.0.20/24" in cfg and "10.0.0.5/24" not in cfg and "auto ens33" in cfg
    assert (env.root / "etc/resolv.conf").read_text().splitlines()[:2] == [
        "nameserver 10.0.0.2",
        "nameserver 10.0.0.3",
    ]
    assert "search corp.local" in (env.root / "etc/resolv.conf").read_text()
    assert "NODUS_HOST=10.0.0.20" in (env.tmp / "nodus.env").read_text()
    names = env.names()
    assert names.index("systemd-run --unit=nodus-net-rollback --on-active=60s") < names.index(
        "systemctl restart networking.service")  # fmt: skip
    assert "systemctl restart nodus.service" in names
    # DHCP-клиент интерфейса остановлен до перезапуска сети, иначе адресом продолжит управлять DHCP
    assert names.index("dhcpcd -k ens33") < names.index("systemctl restart networking.service")
    assert names.count("dhcpcd -k ens33") == 1
    st = oa.read_state()
    assert st["state"] == "pending" and st["backend"] == "ifupdown" and st["deadline"] > 0


def test_confirm_stops_timer(env):
    oa.apply_network(NEW)
    oa.confirm()
    assert oa.read_state()["state"] == "confirmed"
    assert "systemctl stop nodus-net-rollback.timer" in env.names()
    with pytest.raises(oa.OsError):
        oa.confirm()


def test_revert_restores_everything(env):
    oa.apply_network(NEW)
    oa.revert(auto=True)
    assert (env.root / "etc/network/interfaces").read_text() == IFACES
    assert (env.root / "etc/resolv.conf").read_text() == "search corp.local\nnameserver 8.8.8.8\n"
    assert (env.tmp / "nodus.env").read_text() == "NODUS_HOST=10.0.0.5\nNODUS_PORT=8000\n"
    st = oa.read_state()
    assert st["state"] == "rolled_back" and "Подтверждения не было" in st["message"]


def test_auto_revert_without_pending_is_harmless(env):
    assert oa.revert(auto=True) == "Откат не нужен"
    with pytest.raises(oa.OsError):
        oa.revert()


def test_guard_rolls_back_unconfirmed_after_reboot(env):
    oa.apply_network(NEW)
    assert "возвращены" in oa.guard()
    assert (env.root / "etc/network/interfaces").read_text() == IFACES
    assert oa.guard() == "Ничего не ожидает подтверждения"


def test_failure_during_apply_restores_and_reports(env):
    env.fail_on = ["systemctl", "restart"]
    with pytest.raises(oa.OsError, match="прежние настройки возвращены"):
        oa.apply_network(NEW)
    assert (env.root / "etc/network/interfaces").read_text() == IFACES
    assert oa.read_state()["state"] == "failed"
    assert "systemctl stop nodus-net-rollback.timer" in env.names()


def test_second_change_blocked_while_pending(env):
    oa.apply_network(NEW)
    with pytest.raises(oa.OsError, match="не подтверждено"):
        oa.apply_network(NEW | {"address": "10.0.0.21"})


def test_networkd_writes_dropin_and_reconfigures(env):
    env.active.add("systemd-networkd.service")
    (env.root / "etc/network/interfaces").write_text("auto lo\niface lo inet loopback\n")
    oa.apply_network(NEW)
    f = env.root / "etc/systemd/network/05-nodus-ens33.network"
    assert "Address=10.0.0.20/24" in f.read_text() and "DNS=10.0.0.2" in f.read_text()
    assert "networkctl reconfigure ens33" in env.names()
    oa.revert()
    assert not f.exists()


def test_networkmanager_uses_nmcli(env, monkeypatch):
    env.active.add("NetworkManager.service")
    real = env.__call__

    def with_state(args, check=True):
        if args[:1] == ["nmcli"] and "GENERAL.STATE" in args:
            env.calls.append(args)
            return subprocess.CompletedProcess(args, 0, "100 (connected)\n", "")
        return real(args, check)

    monkeypatch.setattr(oa, "run", with_state)
    oa.apply_network(NEW)
    mod = [c for c in env.calls if c[:3] == ["nmcli", "connection", "modify"]][0]
    assert "ipv4.addresses" in mod and "10.0.0.20/24" in mod and "Wired connection 1" in mod
    assert any(c[:3] == ["nmcli", "connection", "up"] for c in env.calls)


def test_system_settings(env):
    env.active.discard("chrony.service")
    msg = oa.system_settings({"timezone": "Asia/Yekaterinburg", "hostname": "pbx1",
                              "ntp_servers": ["ntp1.local", "10.0.0.2"]})  # fmt: skip
    assert "часовой пояс" in msg and "имя хоста" in msg and "серверы времени" in msg
    names = env.names()
    assert "timedatectl set-timezone Asia/Yekaterinburg" in names
    assert "hostnamectl set-hostname pbx1" in names
    assert "127.0.1.1\tpbx1" in (env.root / "etc/hosts").read_text()
    assert (
        env.root / "etc/systemd/timesyncd.conf.d/nodus.conf"
    ).read_text() == "[Time]\nNTP=ntp1.local 10.0.0.2\n"


def test_system_settings_chrony_and_validation(env):
    env.active.add("chrony.service")
    oa.system_settings({"ntp_servers": ["ntp1.local"]})
    assert (
        env.root / "etc/chrony/sources.d/nodus.sources"
    ).read_text() == "server ntp1.local iburst\n"
    for bad in ({"timezone": "Mars/Base"}, {"hostname": "Bad_Name"}, {"hostname": "-x"},
                {"ntp_servers": ["a b"]}, {"ntp_servers": ["a"] * 5}, {}):  # fmt: skip
        with pytest.raises(oa.OsError):
            oa.system_settings(bad)


def test_main_reports_errors_on_stderr(env, tmp_path, capsys):
    f = tmp_path / "p.json"
    f.write_text(json.dumps(NEW | {"gateway": "1.1.1.1"}))
    assert oa.main(["network", str(f)]) == 1
    assert "Шлюз" in capsys.readouterr().err
    f.write_text(json.dumps(NEW))
    assert oa.main(["network", str(f)]) == 0
    assert oa.main(["confirm"]) == 0


def test_busy_address_refused_by_arp(env, monkeypatch):
    monkeypatch.setattr(oa.shutil, "which", lambda n: "/usr/sbin/arping")
    orig = env.__call__

    def arp(args, check=True):
        if args[:2] == ["arping", "-V"]:
            return subprocess.CompletedProcess(args, 0, "arping from iputils 20240117", "")
        if args[:2] == ["arping", "-D"]:
            return subprocess.CompletedProcess(args, 1, "", "")
        return orig(args, check)

    monkeypatch.setattr(oa, "run", arp)
    with pytest.raises(oa.OsError, match="занят"):
        oa.apply_network(NEW)
    assert oa.read_state() is None
