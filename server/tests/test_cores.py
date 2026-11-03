import json
import os
import stat
import time

import pytest

from nodus import apply_service as ap
from nodus import cores_apply as ca
from nodus import cores_service as cs
from tests.helpers import login, login_admin, make_user


@pytest.fixture()
def env(tmp_path, monkeypatch):
    d = tmp_path / "cores"
    monkeypatch.setenv("NODUS_CORES_DIR", str(d))
    monkeypatch.setenv("NODUS_CORES_SYSCTL", str(tmp_path / "sysctl" / "90.conf"))
    monkeypatch.setenv("NODUS_CORES_DROPIN", str(tmp_path / "unit" / "nodus-cores.conf"))
    pat = tmp_path / "core_pattern"
    pat.write_text("|/lib/systemd/systemd-coredump %P")
    monkeypatch.setenv("NODUS_CORES_PATTERN", str(pat))
    monkeypatch.setenv("NODUS_CORES_STABLE_WAIT", "0")
    calls = []

    def fake_run(args, check=True, timeout=60):
        calls.append(args)

        class R:
            returncode, stdout, stderr = 0, "", ""

        return R()

    monkeypatch.setattr(ca, "run", fake_run)
    return d, pat, calls, tmp_path


def make_core(d, name, size=100, age_days=0, incoming=False):
    base = d / "incoming" if incoming else d
    base.mkdir(parents=True, exist_ok=True)
    p = base / name
    p.write_bytes(b"x" * size)
    t = time.time() - age_days * 86400
    os.utime(p, (t, t))
    return p


def test_enable_sets_pattern_limit_and_keeps_old_pattern(env):
    d, pat, calls, tmp = env
    ca.enable()
    assert pat.read_text() == f"{d}/incoming/core.%e.%p.%t"
    assert stat.S_IMODE(d.stat().st_mode) == 0o750
    assert stat.S_IMODE((d / "incoming").stat().st_mode) == 0o730  # писать можно, список не виден
    assert pat.read_text().startswith(str(d / "incoming"))
    assert ca.enabled()
    assert f"LimitCORE={ca.CORE_LIMIT}" in ca.dropin_file().read_text()
    assert ["systemctl", "enable", "--now", "nodus-cores.path"] in calls
    ca.enable()  # повторное включение не затирает прежний шаблон
    assert (d / ".old_pattern").read_text() == "|/lib/systemd/systemd-coredump %P"
    ca.disable()
    assert pat.read_text() == "|/lib/systemd/systemd-coredump %P"
    assert not ca.enabled() and not ca.dropin_file().exists()
    assert ["systemctl", "disable", "--now", "nodus-cores.path"] in calls


def test_process_makes_trace_without_gdb_and_prunes(env, monkeypatch):
    d, _, _, _ = env
    monkeypatch.setattr(ca.shutil, "which", lambda n: None)
    for i in range(5):
        make_core(d, f"core.asterisk.{100 + i}.{1000 + i}", age_days=5 - i, incoming=True)
    make_core(d, "core.asterisk.1.1", age_days=40, incoming=True)
    msg = ca.process()
    names = sorted(p.name for p in d.glob("core.*") if not p.name.endswith(".bt.txt"))
    assert len(names) == ca.KEEP and "core.asterisk.1.1" not in names
    assert all((d / (n + ".bt.txt")).is_file() for n in names)
    assert "gdb не установлен" in (d / (names[0] + ".bt.txt")).read_text()
    assert stat.S_IMODE((d / (names[0] + ".bt.txt")).stat().st_mode) == 0o640
    assert "удалено старых: 3" in msg
    assert ca.process().startswith("Разобрано дампов: 0")  # повторный запуск ничего не делает


def test_process_runs_gdb_when_present(env, monkeypatch):
    d, _, calls, _ = env
    monkeypatch.setattr(ca.shutil, "which", lambda n: "/usr/bin/gdb")

    def fake_run(args, check=True, timeout=60):
        calls.append(args)

        class R:
            returncode = 0
            stdout = "Thread 1\n#0  0x1 in ast_sip_session_alloc ()\n"
            stderr = ""

        return R()

    monkeypatch.setattr(ca, "run", fake_run)
    make_core(d, "core.asterisk.7.8", incoming=True)
    ca.process()
    assert "ast_sip_session_alloc" in (d / "core.asterisk.7.8.bt.txt").read_text()
    gdb = next(c for c in calls if "/usr/bin/gdb" in c)
    assert "thread apply all bt" in gdb and gdb[:3] == ["nice", "-n", "19"]


def test_service_lists_and_hides_secrets(env, monkeypatch):
    d, _, _, _ = env
    make_core(d, "core.asterisk.7.8")
    (d / "core.asterisk.7.8.bt.txt").write_text("#0 f (password=hunter2)\n")
    make_core(d, "core.evil;rm.1.2")  # чужое имя — не показывается
    (d / "core.asterisk.7.8.bt.txt").chmod(0o640)
    st = cs.status()
    assert [i["name"] for i in st["items"]] == ["core.asterisk.7.8"] and st["items"][0]["trace"]
    text = cs.trace_text("core.asterisk.7.8")
    assert "hunter2" not in text and "***" in text
    with pytest.raises(cs.CoresError):
        cs.trace_text("../../etc/passwd")
    with pytest.raises(cs.CoresError):
        cs.trace_text("core.asterisk.9.9")  # трассировки нет


@pytest.fixture()
def api(client, fake_clock, env, monkeypatch):
    d, _, _, tmp = env
    req = tmp / "req"
    req.mkdir()
    (tmp / "st").mkdir()
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(tmp / "st" / "status.json"))
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    client.req, client.cores = req, d
    return client


def test_api_switch_and_trace(api, monkeypatch):
    r = api.get("/api/maintenance/cores")
    assert r.status_code == 200 and r.json()["enabled"] is False and r.json()["helper"] is True
    assert api.post("/api/maintenance/cores", json={"enabled": True}).status_code == 202
    assert json.loads((api.req / "request").read_text())["action"] == "cores-on"
    (api.req / "request").unlink()
    make_core(api.cores, "core.asterisk.3.4")
    (api.cores / "core.asterisk.3.4.bt.txt").write_text("#0 crash\n")
    t = api.get("/api/maintenance/cores/core.asterisk.3.4/trace")
    assert t.status_code == 200 and "#0 crash" in t.text
    assert api.get("/api/maintenance/cores/core.nope.1.1/trace").status_code == 404
    import io
    import zipfile

    rep = api.get("/api/maintenance/support-report")
    z = zipfile.ZipFile(io.BytesIO(rep.content))
    assert "crashes/core.asterisk.3.4.bt.txt" in z.namelist()
    assert not any(n.endswith("3.4") for n in z.namelist())  # самого дампа в отчёте нет


def test_api_requires_permission_and_helper(client, fake_clock, tmp_path, monkeypatch):
    monkeypatch.setenv("NODUS_APPLY_DIR", str(tmp_path / "нет"))
    monkeypatch.setenv("NODUS_CORES_DIR", str(tmp_path / "c"))
    assert client.get("/api/maintenance/cores").status_code == 401
    make_user(client.engine, "ann", role="operator")
    login(client, "ann")
    assert client.get("/api/maintenance/cores").status_code == 403
    assert client.post("/api/maintenance/cores", json={"enabled": True}).status_code == 403
    client.cookies.clear()
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    assert client.post("/api/maintenance/cores", json={"enabled": True}).status_code == 503
    assert "cores-on" in ap.ACTIONS


def test_untrusted_incoming_is_never_followed(env, monkeypatch, tmp_path):
    """Asterisk — недоверенный процесс: ссылки, чужие имена и дубли ссылок root не разбирает."""
    d, _, _, _ = env
    monkeypatch.setattr(ca.shutil, "which", lambda n: None)
    inc = d / "incoming"
    inc.mkdir(parents=True)
    secret = tmp_path / "secret.txt"
    secret.write_text("не трогать")
    (inc / "core.asterisk.5.6").symlink_to(secret)  # ссылка под видом дампа
    (inc / "core.asterisk.5.7.bt.tmp").symlink_to(secret)
    (inc / "passwd").write_text("чужой файл")
    os.link(secret, inc / "core.asterisk.8.10")  # жёсткая ссылка на чужой файл
    ca.process()
    assert secret.read_text() == "не трогать" and secret.is_file()
    names = {p.name for p in d.iterdir()}
    assert "core.asterisk.5.6" not in names and not (inc / "core.asterisk.5.6").exists()
    assert not (inc / "passwd").exists()
    assert list(inc.iterdir()) == []
    assert "core.asterisk.8.10" not in names  # файл с двумя ссылками не принят и не прочитан


def test_foreign_core_names_are_dropped(env, monkeypatch):
    d, _, _, _ = env
    monkeypatch.setattr(ca.shutil, "which", lambda n: None)
    make_core(d, "core.python3.100.200", incoming=True)
    make_core(d, "core.asterisk.100.200", incoming=True)
    ca.process()
    assert not (d / "core.python3.100.200").exists()
    assert (d / "core.asterisk.100.200.bt.txt").is_file()
    assert stat.S_IMODE((d / "core.asterisk.100.200").stat().st_mode) == 0o600
