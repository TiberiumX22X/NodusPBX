"""Общий IP: без реальных изменений сети, с моделированием ARP и сбоев команд."""

import json
import subprocess
from pathlib import Path

import pytest

from nodus import os_apply as oa
from nodus import vip_apply as v

CFG = {"interface": "eth0", "address": "10.1.1.50", "prefix": 24}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(oa, "ROOT", tmp_path / "root")
    monkeypatch.setattr(oa, "STATE_DIR", tmp_path / "state")
    monkeypatch.setattr(v, "CONF_PATH", str(tmp_path / "ha.conf"))
    monkeypatch.setattr(v.shutil, "which", lambda _: "arping")
    main = oa._p("etc/network/interfaces")
    main.parent.mkdir(parents=True)
    main.write_text("auto eth0\niface eth0 inet dhcp\n")

    class Runner:
        backend = "ifupdown"
        occupied = False
        fail = None
        addresses = {"10.1.1.10"}

        def __init__(self):
            self.calls = []
            self.addresses = {"10.1.1.10"}

        def __call__(self, args, check=True):
            self.calls.append(args)
            if self.fail and args[:len(self.fail)] == self.fail:
                if check:
                    self.fail = None  # разовый сбой, откат должен иметь возможность отработать
                    raise oa.OsError("моделируемый сбой")
                return subprocess.CompletedProcess(args, 1, "", "")
            out = ""
            rc = 0
            if args[:5] == ["ip", "-j", "-4", "address", "show"]:
                out = json.dumps([{"ifname": "eth0", "flags": ["UP"], "addr_info": [
                    {"local": a, "prefixlen": 24} for a in self.addresses]}])
            elif args[:3] == ["ip", "address", "add"]:
                self.addresses.add(args[3].split("/")[0])
            elif args[:3] == ["ip", "address", "del"]:
                self.addresses.discard(args[3].split("/")[0])
            elif args[:2] == ["arping", "-V"]:
                out = "arping from iputils 20240905\n"
            elif args[:2] == ["arping", "-D"]:
                rc = int(self.occupied)
            elif args[:4] == ["nmcli", "-g", "GENERAL.CON-UUID", "device"]:
                out = "12345678-abcd-abcd-abcd-123456789abc\n"
            elif args[:3] == ["env", "LC_ALL=C", "networkctl"]:
                out = "Network File: /run/systemd/network/10-eth0.network\n"
            return subprocess.CompletedProcess(args, rc, out, "")

    r = Runner()
    monkeypatch.setattr(oa, "run", r)
    monkeypatch.setattr(oa, "detect_backend", lambda _: r.backend)
    return r


@pytest.mark.parametrize("over", [{"address": "127.0.0.1"}, {"address": "224.0.0.1"},
                                   {"address": "10.1.1.255"}, {"address": "0.0.0.0"},  # noqa: S104
                                   {"interface": "eth0;reboot"}, {"interface": "lo"},
                                   {"prefix": 32}, {"prefix": 7}])
def test_invalid(env, over):
    with pytest.raises(oa.OsError):
        v.save(CFG | over)
    assert not v.read_state()


def test_prepare_never_claims_even_occupied_address(env):
    env.occupied = True
    v.save(CFG)
    assert v.read_state()["draft"] == CFG
    assert env.addresses == {"10.1.1.10"}
    assert not any(c[0] in ("arping", "systemd-run", "nmcli") for c in env.calls)


@pytest.mark.parametrize("backend", ["ifupdown", "networkd", "networkmanager"])
def test_enable_confirm_disable_preserves_primary_and_gateway(env, backend):
    env.backend = backend
    v.save(CFG)
    v.change(True, 60)
    st = v.read_state()
    assert st["change"]["state"] == "pending"
    assert env.addresses == {"10.1.1.10", "10.1.1.50"}
    if backend != "networkmanager":
        assert not oa._p(st["active"]["file"]).exists()  # до подтверждения не переживёт reboot
    v.confirm()
    assert v.read_state()["change"]["state"] == "confirmed"
    if backend != "networkmanager":
        assert "10.1.1.50/24" in oa._p(st["active"]["file"]).read_text()
    v.change(False, 60)
    assert env.addresses == {"10.1.1.10"}
    v.confirm()
    assert v.read_state()["active"] is None
    assert "iface eth0 inet dhcp" in oa._p("etc/network/interfaces").read_text()
    assert not any(c[:2] in (["systemctl", "restart"], ["nmcli", "up"])
                   or c[:3] == ["ip", "route", "add"] for c in env.calls)


def test_conflict_and_missing_probe_fail_before_mutation(env, monkeypatch):
    v.save(CFG)
    env.occupied = True
    with pytest.raises(oa.OsError, match="занят"):
        v.change(True)
    assert not v.read_state().get("change")
    monkeypatch.setattr(v.shutil, "which", lambda _: None)
    with pytest.raises(oa.OsError, match="iputils-arping"):
        v.change(True)
    assert env.addresses == {"10.1.1.10"}


def test_existing_node_address_not_adopted(env):
    v.save(CFG | {"address": "10.1.1.10"})
    with pytest.raises(oa.OsError, match="уже назначен"):
        v.change(True)
    assert env.addresses == {"10.1.1.10"}


def test_activation_failure_rolls_back_and_keeps_primary(env):
    v.save(CFG)
    env.fail = ["arping", "-U"]
    with pytest.raises(oa.OsError):
        v.change(True)
    assert env.addresses == {"10.1.1.10"}
    assert v.read_state()["active"] is None
    assert v.read_state()["change"]["state"] == "rolled_back"


def test_timer_is_armed_before_address_change(env):
    v.save(CFG)
    v.change(True)
    assert next(i for i, c in enumerate(env.calls) if c[0] == "systemd-run") < next(
        i for i, c in enumerate(env.calls) if c[:3] == ["ip", "address", "add"])
    v.revert(auto=True)
    assert env.addresses == {"10.1.1.10"}


def test_pending_disable_rollback_restores_vip(env):
    v.save(CFG)
    v.change(True)
    v.confirm()
    v.change(False)
    v.revert(auto=True)
    assert v.read_state()["active"]["address"] == CFG["address"]
    assert env.addresses == {"10.1.1.10", "10.1.1.50"}


def test_reboot_unconfirmed_activation_does_not_persist(env):
    v.save(CFG)
    v.change(True)
    env.addresses = {"10.1.1.10"}  # runtime исчез при reboot
    v.revert(auto=True)
    assert env.addresses == {"10.1.1.10"}
    assert v.read_state()["active"] is None


def test_expired_confirmation_is_rejected(env, monkeypatch):
    v.save(CFG)
    v.change(True)
    deadline = v.read_state()["change"]["deadline"]
    monkeypatch.setattr(v.time, "time", lambda: deadline + 1)
    with pytest.raises(oa.OsError, match="истекло"):
        v.confirm()
    assert env.addresses == {"10.1.1.10"}


def test_ha_and_main_network_interlock(env, tmp_path):
    v.save(CFG)
    v.change(True)
    with pytest.raises(oa.OsError, match="общий IP"):
        oa.apply_network({})
    with pytest.raises(oa.OsError):
        v.save(CFG | {"address": "10.1.1.60"})
    (tmp_path / "ha.conf").write_text("configured")
    with pytest.raises(oa.OsError, match="HA"):
        v.change(False)


def test_confirm_cannot_persist_missing_address(env):
    v.save(CFG)
    v.change(True)
    env.addresses.discard(CFG["address"])
    with pytest.raises(oa.OsError, match="отсутствует"):
        v.confirm()
    assert v.read_state()["change"]["state"] == "pending"
    v.revert(auto=True)


def test_timer_failure_does_not_change_addresses(env):
    v.save(CFG)
    env.fail = ["systemd-run"]
    with pytest.raises(oa.OsError):
        v.change(True)
    assert env.addresses == {"10.1.1.10"}
    assert v.read_state()["change"]["state"] == "rolled_back"


def test_helper_keeps_vip_parameters_with_the_request(tmp_path, monkeypatch, capsys):
    helper = Path(__file__).resolve().parents[2] / "deploy/root-helper.sh"
    code = helper.read_text(encoding="utf-8").split('<<\'P\'\n', 1)[1].split('\nP\n', 1)[0]
    request = tmp_path / "request.json"
    request.write_text(json.dumps({"action": "vip-save", "vip": CFG}))
    monkeypatch.setattr("sys.argv", ["helper", str(request)])
    exec(compile(code, "helper-request", "exec"), {})  # noqa: S102
    fields = capsys.readouterr().out.split()
    assert fields[0] == "vip-save"
    assert len(fields) == 14
    assert json.loads(bytes.fromhex(fields[-1])) == CFG
