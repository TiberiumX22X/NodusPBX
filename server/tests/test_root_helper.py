# ruff: noqa: S603, S607
"""Помощник от root (deploy/root-helper.sh) на заглушках: настоящие update.sh и systemctl не нужны."""

import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

from nodus import release as rl

from .test_release import make_archive

ROOT = Path(__file__).resolve().parents[2]
HELPER = ROOT / "deploy" / "root-helper.sh"


def script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


@pytest.fixture()
def env(tmp_path):
    prefix, etc = tmp_path / "prefix", tmp_path / "etc"
    req, st, mark = tmp_path / "req", tmp_path / "state", tmp_path / "mark"
    (req / "files").mkdir(parents=True)
    etc.mkdir()
    app = prefix / "app" / "deploy"
    # настоящий модуль release нужен помощнику: venv-обёртка вызывает python проекта
    script(prefix / "venv" / "bin" / "python",
           f'export PYTHONPATH={ROOT / "server"}\nexec {sys.executable} "$@"\n')  # fmt: skip
    script(app / "asterisk-setup.sh", f'echo "setup $@" >> {mark}\nexit ${{SETUP_RC:-0}}\n')
    script(app / "update.sh", f'echo "installed-update $@" >> {mark}\n')
    script(app / "restore.sh", f'echo "installed-restore $@" >> {mark}\n')
    bin_ = tmp_path / "bin"
    script(bin_ / "systemctl", f'echo "systemctl $@" >> {mark}\n')
    script(bin_ / "systemd-run", f'echo "systemd-run $@" >> {mark}\n')

    class E:
        pass

    e = E()
    e.prefix, e.etc, e.req, e.st, e.mark, e.tmp = prefix, etc, req, st, mark, tmp_path
    e.env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}",
             "NODUS_HELPER_REQ_DIR": str(req), "NODUS_HELPER_STATE": str(st)}  # fmt: skip

    def run(request, **extra_env):
        (req / "request").write_text(
            json.dumps(request) if not isinstance(request, str) else request
        )
        r = subprocess.run(["bash", str(HELPER), str(etc), str(prefix)], env={**e.env, **extra_env},
                           capture_output=True, text=True, check=False)  # fmt: skip
        assert r.returncode == 0, r.stderr
        assert not (req / "request").exists()
        return json.loads((st / "status.json").read_text())

    e.run = run
    e.marks = lambda: e.mark.read_text().splitlines() if e.mark.exists() else []
    e.log = lambda: (st / "last.log").read_text()
    return e


def stage(env, archive, name="update.tar.gz"):
    shutil.copy(archive, env.req / "files" / name)


def test_apply_network_ok(env):
    # настройки меняются: setup кладёт новый файл в каталог Asterisk
    script(env.prefix / "app" / "deploy" / "asterisk-setup.sh",
           f'echo "setup $@" >> {env.mark}\nmkdir -p "$NODUS_AST_ETC"; echo "x$RANDOM" > "$NODUS_AST_ETC/pjsip.conf"\n')  # fmt: skip
    s = env.run(
        {"action": "apply-network", "fp": "0123456789abcdef"}, NODUS_AST_ETC=str(env.tmp / "ast")
    )
    assert (
        s["state"] == "ok" and s["action"] == "apply-network" and s["applied"] == "0123456789abcdef"
    )
    assert any(m.startswith("setup --env") for m in env.marks())
    assert "systemctl restart asterisk.service" in env.marks()


def test_apply_network_does_not_restart_asterisk_without_changes(env):
    s = env.run(
        {"action": "apply-network", "fp": "0123456789abcdef"}, NODUS_AST_ETC=str(env.tmp / "ast")
    )
    assert s["state"] == "ok"
    assert "systemctl restart asterisk.service" not in env.marks()
    assert "перезапуск не нужен" in env.log()


def test_apply_network_restarts_when_asterisk_is_not_running(env):
    script(env.tmp / "bin" / "systemctl",
           f'echo "systemctl $@" >> {env.mark}\n[ "$1" = is-active ] && exit 3\nexit 0\n')  # fmt: skip
    env.run(
        {"action": "apply-network", "fp": "0123456789abcdef"}, NODUS_AST_ETC=str(env.tmp / "ast")
    )
    assert "systemctl restart asterisk.service" in env.marks()


def test_apply_network_failure_keeps_old_applied(env):
    env.run({"action": "apply-network", "fp": "0123456789abcdef"})
    s = env.run({"action": "apply-network", "fp": "ffffffffffffffff"}, SETUP_RC="3")
    assert s["state"] == "failed" and s["applied"] == "0123456789abcdef"


def test_legacy_request_without_action_is_network(env):
    assert env.run({"fp": "0123456789abcdef"})["action"] == "apply-network"


def test_unknown_action_refused_and_nothing_runs(env):
    s = env.run({"action": "rm -rf /"})
    assert s["state"] == "failed" and "Недопустимое" in s["message"]
    assert env.marks() == []
    assert env.run("not json")["state"] == "failed"


def test_update_runs_new_update_sh_from_unpacked_archive(env):
    files = {
        "deploy/update.sh": 'echo "archive-update $@ from $0" >> "$MARK"\n',
        "alembic.ini": "x",
    }
    stage(env, make_archive(env.tmp / "a.tar.gz", files))
    s = env.run({"action": "update"}, MARK=str(env.mark))
    assert s["state"] == "ok", s
    line = env.marks()[0]
    assert f"--prefix {env.prefix} --etc {env.etc}" in line
    assert (
        "/nodus-job." in line and "/src/NodusPBX/deploy/update.sh" in line
    )  # из распакованной копии
    assert not (env.req / "files" / "update.tar.gz").exists()  # чистим за собой
    assert (env.st / "kept-update.tar.gz").is_file()  # копия для второго узла пары


def test_update_failure_reports_log(env):
    files = {"deploy/update.sh": "#!/bin/bash\necho 'postgresql://u:SECRET@h/db упало'\nexit 5\n",
             "alembic.ini": "x"}  # fmt: skip
    stage(env, make_archive(env.tmp / "a.tar.gz", files))
    s = env.run({"action": "update"})
    assert s["state"] == "failed" and "автооткат" in s["message"]
    assert "SECRET" not in env.log() and "***" in env.log()  # пароль в журнале скрыт


def test_update_not_an_archive(env):
    (env.req / "files" / "update.tar.gz").write_bytes(b"junk")
    s = env.run({"action": "update"})
    assert s["state"] == "failed" and "не распакован" in s["message"]


def test_update_without_file(env):
    assert "не найден" in env.run({"action": "update"})["message"]


def test_symlink_in_transfer_dir_refused(env):
    (env.tmp / "secret.tar.gz").write_bytes(b"x")
    (env.req / "files" / "update.tar.gz").symlink_to(env.tmp / "secret.tar.gz")
    assert env.run({"action": "update"})["state"] == "failed"


def test_signature_required_when_key_shipped(env):
    rl.keygen(env.tmp / "k", env.tmp / "k.pub")
    shutil.copy(env.tmp / "k.pub", env.prefix / "app" / "deploy" / "release.pub")
    a = make_archive(env.tmp / "a.tar.gz")
    stage(env, a)
    assert "Нужна подпись" in env.run({"action": "update"})["message"]
    stage(env, a)
    (env.req / "files" / "update.sig").write_text("AAAA")
    assert "Проверка подписи" in env.run({"action": "update"})["message"]
    stage(env, a)
    rl.sign(env.tmp / "k", a, env.req / "files" / "update.sig")
    assert env.run({"action": "update"})["state"] == "ok"


def test_rollback_validates_stamp_and_runs_from_copy(env):
    assert env.run({"action": "rollback"})["state"] == "failed"
    assert env.run({"action": "rollback", "stamp": "../../etc"})["state"] == "failed"
    s = env.run({"action": "rollback", "stamp": "20261005-201500"})
    assert s["state"] == "ok"
    assert "installed-update --rollback 20261005-201500" in " ".join(env.marks())


def test_restore_passes_key_flag(env):
    stage(env, make_archive(env.tmp / "a.tar.gz"), "restore.tar.gz")
    assert env.run({"action": "restore", "restore_key": True})["state"] == "ok"
    line = [m for m in env.marks() if m.startswith("installed-restore")][0]
    assert "--restore-key" in line
    stage(env, make_archive(env.tmp / "a.tar.gz"), "restore.tar.gz")
    env.mark.write_text("")
    env.run({"action": "restore"})
    assert "--restore-key" not in env.marks()[0]
    assert "--keep-station" not in env.marks()[0]
    stage(env, make_archive(env.tmp / "a.tar.gz"), "restore.tar.gz")
    env.run({"action": "restore", "keep_station": True})
    assert "--keep-station" in env.marks()[-1]


def test_versions_listing(env):
    b = env.prefix / "backups" / "20261001-101010"
    (b / "app" / "server" / "nodus").mkdir(parents=True)
    (b / "db.dump").write_text("x")
    (b / "app" / "server" / "nodus" / "__init__.py").write_text('__version__ = "0.9.9"\n')
    (b / "app" / "BUILD").write_text("B1\n")
    (env.prefix / "backups" / "мусор").mkdir()
    (env.prefix / "backups" / "history.log").write_text("a\nb\n")
    env.run({"action": "list"})
    v = json.loads((env.st / "versions.json").read_text())
    assert v["versions"] == [
        {"stamp": "20261001-101010", "version": "0.9.9", "build": "B1", "complete": True}
    ]
    assert v["history"] == ["a", "b"]


# ---- пара узлов (ha-*) ---------------------------------------------------------------------

HA_PARAMS = {
    "node_name": "pbx2", "self_address": "10.0.0.2", "peer_address": "10.0.0.1", "vip": "10.0.0.10",
    "interface": "eth0", "vip_prefix": 24, "vrrp_id": 51, "priority": 100, "auth_pass": "ab12cd34",
    "watch": "10.0.0.254", "env": "NODUS_SECRET_KEY=abc\nNODUS_DB_PASSWORD=pw\n",
}  # fmt: skip


@pytest.fixture()
def ha(env):
    mark = env.mark
    script(env.tmp / "nodus-ha", f'echo "ha $@" >> {mark}\n[ "$1" = keepalived-conf ] && echo conf\n'
           'exit ${HA_RC:-0}\n')  # fmt: skip
    (env.etc / "nodus.env").write_text("NODUS_SECRET_KEY=old\n")
    env.env |= {"NODUS_HELPER_HA": str(env.tmp / "nodus-ha"),
                "NODUS_HELPER_KEEPALIVED": str(env.tmp / "keepalived.conf")}  # fmt: skip
    return env


def put_params(ha_env, **over):
    env = ha_env
    (env.req / "files" / "ha.json").write_text(json.dumps(HA_PARAMS | over))


def test_ha_join_runs_steps_in_order_and_takes_keys(ha):
    put_params(ha)
    s = ha.run({"action": "ha-join"})
    assert s["state"] == "ok", s
    m = ha.marks()
    assert m[0].startswith("ha init --node-name=pbx2 --self-address=10.0.0.2")
    assert "--auth-pass=ab12cd34" in m[0] and "--priority=100" in m[0]
    assert m[1:4] == ["ha prepare", "ha make-standby --yes-wipe", "ha keepalived-conf"]
    assert "systemctl enable --now keepalived" in m
    assert "NODUS_SECRET_KEY=abc" in (ha.etc / "nodus.env").read_text()
    assert (ha.etc / "nodus.env.pre-join").read_text() == "NODUS_SECRET_KEY=old\n"
    assert (ha.tmp / "keepalived.conf").read_text() == "conf\n"
    assert not (ha.req / "files" / "ha.json").exists()  # ключи после работы не остаются


def test_ha_create_does_not_touch_env_or_start_keepalived(ha):
    put_params(ha, **{"env": ""})
    s = ha.run({"action": "ha-create"})
    assert s["state"] == "ok"
    assert ha.marks() == [ha.marks()[0], "ha prepare"] and ha.marks()[0].startswith("ha init")
    assert (ha.etc / "nodus.env").read_text() == "NODUS_SECRET_KEY=old\n"


def test_ha_bad_params_refused_before_anything_runs(ha):
    for bad in ({"vip": "10.0.0.2"}, {"interface": "eth0; reboot"}, {"auth_pass": "x y"},
                {"env": "A=1\nrm -rf /\n"}, {"env": "NODUS_X=1\n"}):  # fmt: skip
        put_params(ha, **bad)
        s = ha.run({"action": "ha-join"})
        assert s["state"] == "failed", bad
    assert ha.marks() == []
    assert (ha.etc / "nodus.env").read_text() == "NODUS_SECRET_KEY=old\n"


def test_ha_failed_step_stops_the_rest(ha):
    put_params(ha)
    s = ha.run({"action": "ha-join"}, HA_RC="2")
    assert s["state"] == "failed"
    assert not any("make-standby" in m for m in ha.marks())


def test_ha_rejoin_needs_wipe_confirmation(ha):
    assert ha.run({"action": "ha-rejoin"})["state"] == "failed"
    assert ha.marks() == []
    assert ha.run({"action": "ha-rejoin", "wipe": True})["state"] == "ok"
    assert ha.marks() == ["ha make-standby --yes-wipe", "systemctl start keepalived"]


def test_ha_switchover_follow_start(ha):
    assert ha.run({"action": "ha-switchover"})["state"] == "ok"
    assert ha.run({"action": "ha-follow"})["state"] == "ok"
    assert ha.run({"action": "ha-start"})["state"] == "ok"
    assert ha.marks()[:3] == ["ha switchover", "ha follow", "systemctl start keepalived"]


# ---- хранилище архива ----------------------------------------------------------------------

SMB = {"type": "smb", "host": "nas.local", "share": "pbx", "user": "svc", "password": "pw"}


@pytest.fixture()
def nas(env):
    bin_ = env.tmp / "bin"
    for tool in ("mount", "umount", "mount.cifs", "mount.nfs", "apt-get", "mountpoint"):
        script(bin_ / tool, f'echo "{tool} $@" >> {env.mark}\n[ "$0" = "{bin_ / "mount"}" ] && exit ${{MOUNT_RC:-0}}\nexit 0\n')  # fmt: skip
    env.fstab = env.tmp / "fstab"
    env.fstab.write_text("UUID=1 / ext4 defaults 0 1\n")
    env.env |= {"NODUS_HELPER_FSTAB": str(env.fstab), "NODUS_HELPER_MOUNTPOINT": str(env.tmp / "mnt"),
                "NODUS_HELPER_CRED": str(env.tmp / "archive.cred"),
                "NODUS_HELPER_PROBE_USER": "нет-такого"}  # fmt: skip
    return env


def put_archive(env, d):
    (env.req / "files" / "archive.json").write_text(json.dumps(d))


def test_archive_mount_ok_writes_fstab_and_credentials(nas):
    put_archive(nas, SMB)
    s = nas.run({"action": "archive-mount"})
    assert s["state"] == "ok", s
    tab = nas.fstab.read_text()
    assert tab.startswith("UUID=1 / ext4 defaults 0 1\n")
    assert "# nodus-archive\n//nas.local/pbx " in tab and "cifs" in tab
    cred = nas.tmp / "archive.cred"
    assert (
        cred.read_text() == "username=svc\npassword=pw\n" and (cred.stat().st_mode & 0o777) == 0o600
    )
    assert f"mount {nas.tmp / 'mnt'}" in nas.marks()
    assert not (nas.req / "files" / "archive.json").exists()
    assert "pw" not in nas.log()


def test_archive_mount_fails_when_service_user_cannot_write(nas):
    nas.env |= {"NODUS_HELPER_PROBE_USER": "root"}
    script(nas.tmp / "bin" / "runuser", "exit 1\n")
    put_archive(nas, SMB)
    s = nas.run({"action": "archive-mount"})
    assert s["state"] == "failed"
    assert nas.fstab.read_text() == "UUID=1 / ext4 defaults 0 1\n"


def test_archive_mount_is_idempotent(nas):
    for _ in range(2):
        put_archive(nas, SMB)
        assert nas.run({"action": "archive-mount"})["state"] == "ok"
    assert nas.fstab.read_text().count("# nodus-archive") == 1


def test_archive_mount_failure_restores_fstab(nas):
    put_archive(nas, SMB)
    s = nas.run({"action": "archive-mount"}, MOUNT_RC="32")
    assert s["state"] == "failed" and "настройки возвращены" in s["message"]
    assert nas.fstab.read_text() == "UUID=1 / ext4 defaults 0 1\n"
    assert not (nas.tmp / "archive.cred").exists()


def test_archive_mount_bad_params_change_nothing(nas):
    put_archive(nas, SMB | {"share": "a b"})
    assert nas.run({"action": "archive-mount"})["state"] == "failed"
    assert nas.fstab.read_text() == "UUID=1 / ext4 defaults 0 1\n"
    assert not any(m.startswith("mount ") for m in nas.marks())


def test_archive_unmount_removes_entry(nas):
    put_archive(nas, {"type": "nfs", "host": "10.0.0.5", "share": "/volume1/pbx"})
    assert nas.run({"action": "archive-mount"})["state"] == "ok"
    assert "nfs" in nas.fstab.read_text()
    assert nas.run({"action": "archive-unmount"})["state"] == "ok"
    assert nas.fstab.read_text() == "UUID=1 / ext4 defaults 0 1\n"


# ---- сертификат и HTTPS ---------------------------------------------------------------------


@pytest.fixture()
def tlsenv(env):
    bin_ = env.tmp / "bin"
    script(bin_ / "curl", f'echo "curl $@" >> {env.mark}\nexit ${{CURL_RC:-0}}\n')
    script(
        env.tmp / "cli", f'echo "cli $@" >> {env.mark}\n[ "$1" = tls-enable ] && echo off\nexit 0\n'
    )
    (env.etc / "nodus.env").write_text("NODUS_PORT=8123\n")
    env.env |= {"NODUS_HELPER_CLI": str(env.tmp / "cli"), "NODUS_HELPER_TLS_WAIT": "1"}
    return env


def test_tls_enable_ok_checks_https_and_updates_sip(tlsenv):
    s = tlsenv.run({"action": "tls-apply", "enable": True})
    assert s["state"] == "ok" and "HTTPS включён" in s["message"]
    m = tlsenv.marks()
    assert m[0] == "cli tls-enable on"
    assert "systemctl restart nodus.service" in m
    assert any(x.startswith("curl") and "https://127.0.0.1:8123/api/health" in x for x in m)
    assert not any("tls-enable off" in x for x in m)  # откат не понадобился


def test_tls_enable_failure_restores_previous_state(tlsenv):
    s = tlsenv.run({"action": "tls-apply", "enable": True}, CURL_RC="7")
    assert s["state"] == "failed" and "прежнее состояние возвращено" in s["message"]
    m = tlsenv.marks()
    assert m[0] == "cli tls-enable on" and "cli tls-enable off" in m
    assert m.count("systemctl restart nodus.service") == 2


def test_tls_disable_checks_plain_http(tlsenv):
    s = tlsenv.run({"action": "tls-apply", "enable": False})
    assert s["state"] == "ok" and "HTTPS выключен" in s["message"]
    assert any("http://127.0.0.1:8123/api/health" in x for x in tlsenv.marks())


# ---- перезапуск служб ------------------------------------------------------------------------


def test_service_restart_runs_systemctl_for_whitelisted_unit(env):
    s = env.run({"action": "service-restart", "unit": "asterisk"}, NODUS_HELPER_SVC_WAIT="0")
    assert s["state"] == "ok" and "asterisk" in s["message"]
    assert env.marks() == [
        "systemctl restart asterisk.service",
        "systemctl is-active --quiet asterisk.service",
    ]


@pytest.mark.parametrize("unit", ["sshd", "nodus; reboot", "", "../x", "nodus.service"])
def test_service_restart_refuses_other_units(env, unit):
    s = env.run({"action": "service-restart", "unit": unit}, NODUS_HELPER_SVC_WAIT="0")
    assert s["state"] == "failed" and env.marks() == []


# ---- настройки ОС ----------------------------------------------------------------------------


@pytest.fixture()
def osenv(env):
    script(
        env.tmp / "osapply",
        f'echo "os $@" >> {env.mark}\n'
        f'[ -n "$2" ] && cat "$2" >> {env.mark}\n'
        '[ -n "$OS_FAIL" ] && { echo "Адрес занят" >&2; exit 1; }\n'
        'echo "Применено, ожидает подтверждения"\n',
    )
    env.env |= {"NODUS_HELPER_OS": str(env.tmp / "osapply")}
    return env


def test_os_network_passes_params_file_and_reports(osenv):
    (osenv.req / "files" / "os.json").write_text('{"address":"10.0.0.5"}')
    s = osenv.run({"action": "os-network"})
    assert s["state"] == "ok" and "ожидает подтверждения" in s["message"]
    m = osenv.marks()
    assert m[0].startswith("os network ") and '{"address":"10.0.0.5"}' in m[1]
    assert not (osenv.req / "files" / "os.json").exists()


def test_os_network_failure_is_reported(osenv):
    (osenv.req / "files" / "os.json").write_text("{}")
    s = osenv.run({"action": "os-network"}, OS_FAIL="1")
    assert s["state"] == "failed" and "Адрес занят" in s["message"]


def test_os_network_without_params_fails_without_running(osenv):
    s = osenv.run({"action": "os-system"})
    assert s["state"] == "failed" and osenv.marks() == []


@pytest.mark.parametrize("act", ["confirm", "revert"])
def test_os_confirm_and_revert(osenv, act):
    s = osenv.run({"action": f"os-{act}"})
    assert s["state"] == "ok" and osenv.marks()[0].startswith(f"os {act}")


@pytest.fixture()
def coresenv(env):
    script(
        env.tmp / "cores",
        f'echo "cores $@" >> {env.mark}\n'
        '[ -n "$CORES_FAIL" ] && { echo "нет прав на папку" >&2; exit 1; }\n'
        'echo "Сбор дампов падений Asterisk включён"\n',
    )
    env.env |= {"NODUS_HELPER_CORES": str(env.tmp / "cores")}
    return env


@pytest.mark.parametrize("act,arg", [("cores-on", "on"), ("cores-off", "off")])
def test_cores_actions_run_module_with_mode(coresenv, act, arg):
    s = coresenv.run({"action": act})
    assert s["state"] == "ok" and "Сбор дампов" in s["message"]
    assert coresenv.marks() == [f"cores {arg}"]


def test_cores_failure_is_reported(coresenv):
    s = coresenv.run({"action": "cores-on"}, CORES_FAIL="1")
    assert s["state"] == "failed" and "нет прав" in s["message"]


def test_reboot_goes_through_systemd_run_timer(env):
    """Перезагрузка планируется отдельным таймером systemd, а не фоновой командой службы:
    иначе systemd убивает её вместе со службой и сервер не перезагружается."""
    s = env.run({"action": "reboot"}, NODUS_HELPER_REBOOT_WAIT="3")
    assert s["state"] == "ok" and "перезагружается" in s["message"]
    line = next(m for m in env.marks() if m.startswith("systemd-run"))
    assert "--on-active=3s" in line and line.endswith("systemctl reboot")


def test_reboot_fallback_without_systemd_run(env):
    s = env.run({"action": "reboot"}, NODUS_HELPER_REBOOT_WAIT="0", NODUS_HELPER_NO_SYSTEMD_RUN="1")
    assert s["state"] == "ok"
    for _ in range(50):  # перезагрузка уходит в фон
        if "systemctl reboot" in env.marks():
            break
        time.sleep(0.1)
    assert "systemctl reboot" in env.marks()
    assert not any(m.startswith("systemd-run") for m in env.marks())


@pytest.fixture()
def astenv(env):
    script(env.tmp / "astbuild", f'echo "build $@" >> {env.mark}\nexit ${{AST_FAIL:-0}}\n')
    env.env |= {
        "NODUS_HELPER_AST_BUILD": str(env.tmp / "astbuild"),
        "NODUS_HELPER_NO_SYSTEMD_RUN": "1",
        "NODUS_AST_OPT": str(env.tmp / "opt"),
    }
    (env.tmp / "opt").mkdir()
    return env


def test_ast_build_passes_only_checked_fields(astenv):
    sha = "ab" * 32
    s = astenv.run({"action": "ast-build", "ver": "22.10.1", "src": "upload", "sha": sha})
    assert s["state"] == "ok" and astenv.marks() == [f"build 22.10.1 upload {sha}"]
    astenv.mark.unlink()
    astenv.run({"action": "ast-build", "ver": "22.10.1", "src": "download"})
    assert astenv.marks() == ["build 22.10.1 download -"]


@pytest.mark.parametrize(
    "ver,src",
    [("22.10.1; id", "download"), ("21.1.1", "download"), ("22.10.1", "ftp"), ("22.10.1", "")],
)
def test_ast_build_rejects_bad_fields(astenv, ver, src):
    s = astenv.run({"action": "ast-build", "ver": ver, "src": src})
    assert s["state"] == "failed" and not astenv.marks()


def test_ast_drop_removes_only_non_current_version(astenv):
    opt = astenv.tmp / "opt"
    for v in ("22.5.2", "22.10.1"):
        (opt / v / "sbin").mkdir(parents=True)
    (opt / "current").symlink_to(opt / "22.5.2")
    s = astenv.run({"action": "ast-drop", "ver": "22.5.2"})
    assert s["state"] == "failed" and (opt / "22.5.2").exists()
    s = astenv.run({"action": "ast-drop", "ver": "22.10.1"})
    assert s["state"] == "ok" and not (opt / "22.10.1").exists() and (opt / "22.5.2").exists()
    s = astenv.run({"action": "ast-drop", "ver": "22.1.1"})
    assert s["state"] == "failed"


def test_ast_switch_actions_pass_checked_fields(astenv):
    script(astenv.tmp / "astsw", f'echo "sw $@" >> {astenv.mark}\nexit ${{AST_FAIL:-0}}\n')
    astenv.env |= {"NODUS_HELPER_AST_SWITCH": str(astenv.tmp / "astsw")}
    s = astenv.run({"action": "ast-switch", "ver": "22.10.1", "wait": "600"})
    assert s["state"] == "ok" and astenv.marks() == ["sw switch 22.10.1 600"]
    astenv.mark.unlink()
    astenv.run({"action": "ast-switch", "ver": "legacy", "wait": "5; id"})  # мусор -> по умолчанию
    assert astenv.marks() == ["sw switch legacy 300"]
    astenv.mark.unlink()
    for a in ("ast-confirm", "ast-revert"):
        astenv.run({"action": a})
    assert astenv.marks() == ["sw confirm", "sw revert"]
    s = astenv.run({"action": "ast-switch", "ver": "22.10.1"}, AST_FAIL="1")
    assert s["state"] == "failed"
    s = astenv.run({"action": "ast-switch", "ver": "22;id"})
    assert s["state"] == "failed"


def test_ast_drop_refuses_previous_version(astenv):
    opt = astenv.tmp / "opt"
    (opt / "22.10.1" / "sbin").mkdir(parents=True)
    (astenv.st).mkdir(exist_ok=True)
    (astenv.st / "asterisk-switch.json").write_text(json.dumps({"previous": "22.10.1"}))
    s = astenv.run({"action": "ast-drop", "ver": "22.10.1"})
    assert s["state"] == "failed" and (opt / "22.10.1").exists()


def test_ast_prepare_action(astenv):
    script(astenv.tmp / "astsw", f'echo "sw $@" >> {astenv.mark}\nexit ${{AST_FAIL:-0}}\n')
    astenv.env |= {"NODUS_HELPER_AST_SWITCH": str(astenv.tmp / "astsw")}
    s = astenv.run({"action": "ast-prepare", "ver": "22.10.1"})
    assert s["state"] == "ok" and astenv.marks() == ["sw prepare 22.10.1"]
    assert astenv.run({"action": "ast-prepare", "ver": "x;id"})["state"] == "failed"


@pytest.mark.parametrize(
    "pcmd,asked",
    [
        ("build_22.10.1", "request build 22.10.1"),
        ("prepare_22.10.1", "request prepare 22.10.1"),
        ("drop_22.5.2", "request drop 22.5.2"),
        ("confirm", "request confirm"),
        ("revert", "request revert"),
        ("follow", "request follow"),
    ],
)
def test_peer_ast_passes_only_listed_commands(astenv, pcmd, asked):
    script(astenv.tmp / "peer", f'echo "peer $@" >> {astenv.mark}\nexit ${{AST_FAIL:-0}}\n')
    astenv.env |= {"NODUS_HELPER_PEER": str(astenv.tmp / "peer")}
    s = astenv.run({"action": "peer-ast", "pcmd": pcmd})
    assert s["state"] == "ok" and astenv.marks() == [f"peer ask {asked}"]


@pytest.mark.parametrize(
    "pcmd",
    [
        "",
        "switch_22.10.1",
        "build_22.10",
        "build_22.10.1;id",
        "confirm now",
        "build 22.10.1",
        "../x",
        "follow;id",
        "follow_now",
    ],
)
def test_peer_ast_rejects_bad_commands(astenv, pcmd):
    script(astenv.tmp / "peer", f'echo "peer $@" >> {astenv.mark}\n')
    astenv.env |= {"NODUS_HELPER_PEER": str(astenv.tmp / "peer")}
    s = astenv.run({"action": "peer-ast", "pcmd": pcmd})
    assert s["state"] == "failed" and not astenv.marks()
