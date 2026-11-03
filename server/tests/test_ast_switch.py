import json
import stat
import time
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from nodus import ast_switch as sw
from nodus import asterisk_versions as av

BASE_CONF = """[directories](!)
astetcdir => /etc/asterisk
astmoddir => /usr/lib/asterisk/modules
astvarlibdir => /var/lib/asterisk
astdatadir => /var/lib/asterisk
astsbindir => /usr/sbin

[directories]
[options]
"""


def script(path: Path, body: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/usr/bin/env bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def asterisk_stub(
    path: Path, version: str, broken_module: str = "", endpoints: int = 0, selftest: str = "none"
) -> None:
    script(
        path,
        f'''
cmd="${{@: -1}}"
case "$cmd" in
  "core show version") echo "Asterisk {version} built by x";;
  "module show like "*) m=${{cmd#module show like }}
     if [ "{broken_module}.so" = "$m" ]; then echo "0 modules loaded";
     else echo "$m  0  Running  core"; fi;;
  "odbc show") echo "Connected: yes";;
  "pjsip list endpoints") echo "Objects found: {endpoints}";;
  "dialplan show s@nodus-selftest") [ "{selftest}" != none ] && echo "[ Context 'nodus-selftest' ]";;
  "database get nodus selftest") [ "{selftest}" = ok ] && echo "Value: $(date +%s):ok";;
esac
''',
    )


@pytest.fixture()
def box(tmp_path, monkeypatch):
    class B:
        pass

    b = B()
    b.opt, b.etc, b.st = tmp_path / "opt", tmp_path / "etc", tmp_path / "state"
    b.drop, b.var, b.mark = tmp_path / "drop", tmp_path / "var", tmp_path / "mark"
    for d in (b.opt, b.etc, b.st, b.var / "sounds"):
        d.mkdir(parents=True, exist_ok=True)
    (b.var / "documentation").mkdir()
    (b.etc / "asterisk.conf").write_text(BASE_CONF)
    b.legacy = tmp_path / "usr-sbin-asterisk"
    asterisk_stub(b.legacy, "22.5.2")
    bin_ = tmp_path / "bin"
    script(bin_ / "systemctl", f'echo "systemctl $@" >> {b.mark}\nexit 0\n')
    script(bin_ / "systemd-run", f'echo "systemd-run $@" >> {b.mark}\nexit 0\n')
    monkeypatch.setenv("PATH", f"{bin_}:/usr/bin:/bin")
    for k, v in (
        ("NODUS_AST_OPT", b.opt),
        ("NODUS_AST_ETC", b.etc),
        ("NODUS_OS_STATE", b.st),
        ("NODUS_AST_DROPIN", b.drop),
        ("NODUS_AST_VARLIB", b.var),
        ("NODUS_AST_LEGACY_BIN", b.legacy),
        ("NODUS_HA_CONF", tmp_path / "no-ha"),
        ("NODUS_APPLY_STATE", b.st / "status.json"),
        ("NODUS_APPLY_DIR", tmp_path / "req"),
    ):
        monkeypatch.setenv(k, str(v))
    (tmp_path / "req").mkdir()
    monkeypatch.setattr(sw, "START_WAIT", 2)

    def build(ver, ok=True, broken_module="", endpoints=0, selftest="none"):
        asterisk_stub(b.opt / ver / "sbin" / "asterisk", ver, broken_module, endpoints, selftest)
        (b.opt / ver / "datadir-own" / "documentation").mkdir(parents=True)
        (b.st / f"asterisk-{ver}.json").write_text(json.dumps({"ok": ok, "checks": []}))

    b.build = build
    b.marks = lambda: b.mark.read_text().splitlines() if b.mark.exists() else []
    return b


def test_version_conf_replaces_and_adds_paths(box):
    box.build("22.10.1")
    sw.write_version_conf("22.10.1")
    text = (box.etc / "versions" / "22.10.1.conf").read_text()
    assert f"astmoddir => {box.opt}/22.10.1/lib/asterisk/modules" in text
    assert f"astsbindir => {box.opt}/22.10.1/sbin" in text
    assert f"astdatadir => {box.opt}/22.10.1/data" in text
    assert "astetcdir => /etc/asterisk" in text and "/usr/lib/asterisk" not in text
    # шаблон «(!)» Asterisk игнорирует, версия брала бы каталоги работающей: раздел должен быть настоящим и один
    assert "(!)" not in text and text.count("[directories]") == 1
    (box.etc / "asterisk.conf").write_text(
        "[directories](!)\nastetcdir => /etc/asterisk\n[options]\n"
    )
    sw.write_version_conf("22.10.1")  # ключей путей не было: добавляются в раздел
    assert "astdatadir =>" in (box.etc / "versions" / "22.10.1.conf").read_text()
    (box.etc / "asterisk.conf").write_text("[options]\n")
    with pytest.raises(sw.SwitchError):
        sw.write_version_conf("22.10.1")


def test_switch_confirm_and_revert_cycle(box):
    box.build("22.10.1")
    msg = sw.switch("22.10.1", 300)
    assert "22.10.1" in msg
    st = sw.read_state()
    assert st["state"] == "pending" and st["active"] == "22.10.1" and st["previous"] == "legacy"
    assert (box.opt / "current").resolve() == (box.opt / "22.10.1").resolve()
    drop = (box.drop / "10-nodus-version.conf").read_text()
    assert (
        f"ExecStart={box.opt}/22.10.1/sbin/asterisk -f -C {box.etc}/versions/22.10.1.conf" in drop
    )
    data = box.opt / "22.10.1" / "data"
    assert (data / "sounds").resolve() == (box.var / "sounds").resolve()
    assert (data / "documentation").resolve() == (
        box.opt / "22.10.1/datadir-own/documentation"
    ).resolve()
    marks = box.marks()
    assert any(
        m.startswith("systemd-run --unit=nodus-ast-rollback --on-active=300s") for m in marks
    )
    assert "systemctl restart asterisk.service" in marks
    # прошлая служба таймера убирается (иначе «Unit ... already loaded»), окружение передаётся явно
    i = next(i for i, m in enumerate(marks) if m.startswith("systemd-run"))
    assert "systemctl stop nodus-ast-rollback.service" in marks[:i]
    assert any(m.startswith("systemctl reset-failed nodus-ast-rollback") for m in marks[:i])
    assert "--setenv=NODUS_APP_DIR=" in marks[i] and "--setenv=NODUS_AST_OPT=" in marks[i]
    with pytest.raises(sw.SwitchError, match="ещё не подтверждено"):
        sw.switch("legacy", 300)
    sw.confirm()
    assert (
        sw.read_state()["state"] == "confirmed"
        and "systemctl stop nodus-ast-rollback.timer" in box.marks()
    )
    assert sw.revert() == "Возвращена версия legacy"
    st = sw.read_state()
    assert st["state"] == "rolled_back" and st["active"] == "legacy" and not st["previous"]
    assert not (box.drop / "10-nodus-version.conf").exists() and not (box.opt / "current").exists()


def test_auto_revert_without_confirmation(box):
    box.build("22.10.1")
    sw.switch("22.10.1", 300)
    assert sw.revert(auto=True) == "Возвращена версия legacy"
    st = sw.read_state()
    assert (
        st["state"] == "rolled_back"
        and st["auto"] is True
        and "Подтверждения не было" in st["message"]
    )
    assert sw.revert(auto=True) == "Откат не нужен"
    with pytest.raises(sw.SwitchError):
        sw.revert()


def test_failed_smoke_check_restores_previous_at_once(box):
    box.build("22.10.1", broken_module="res_odbc")
    with pytest.raises(sw.SwitchError, match="res_odbc"):
        sw.switch("22.10.1", 300)
    st = sw.read_state()
    assert st["state"] == "failed" and st["active"] == "legacy"
    assert not (box.drop / "10-nodus-version.conf").exists() and not (box.opt / "current").exists()
    assert "systemctl stop nodus-ast-rollback.timer" in box.marks()


def test_selftest_call_passes_when_agi_and_database_answer(box):
    box.build("22.10.1", selftest="ok")
    sw.switch("22.10.1", 300)
    assert sw.read_state()["state"] == "pending"


def test_selftest_call_failure_rolls_back(box, monkeypatch):
    monkeypatch.setattr(sw, "SELFTEST_WAIT", 2)
    box.build("22.10.1", selftest="silent")  # контекст есть, а результата нет: AGI не ответил
    with pytest.raises(sw.SwitchError, match="пробный вызов"):
        sw.switch("22.10.1", 300)
    assert sw.read_state()["active"] == "legacy"


def test_selftest_call_skipped_when_dialplan_has_no_selftest(box):
    box.build("22.10.1")  # старые настройки без контекста: не повод откатывать версию
    sw.switch("22.10.1", 300)
    assert sw.read_state()["state"] == "pending"


def test_switch_refusals(box, tmp_path):
    with pytest.raises(sw.SwitchError, match="не собрана"):
        sw.switch("22.10.1", 300)
    box.build("22.10.1", ok=False)
    with pytest.raises(sw.SwitchError, match="предпроверку"):
        sw.switch("22.10.1", 300)
    with pytest.raises(sw.SwitchError, match="заблокирована"):
        sw.switch("22.9.0", 300)
    with pytest.raises(sw.SwitchError, match="уже работает"):
        sw.switch("legacy", 300)
    box.build("22.10.2")
    (tmp_path / "no-ha").write_text("x")
    with pytest.raises(sw.SwitchError, match="паре узлов"):
        sw.switch("22.10.2", 300)


def test_wait_is_clamped(box):
    box.build("22.10.1")
    sw.switch("22.10.1", 5)
    assert any("--on-active=120s" in m for m in box.marks())
    assert sw.read_state()["deadline"] - sw.read_state()["at"] == 120


# ---- сторона портала ----------------------------------------------------------------------


@pytest.fixture()
def db(migrated_engine):
    with Session(migrated_engine) as s:
        yield s


def req(box):
    return json.loads((box.st.parent / "req" / "request").read_text())


def test_request_switch_blocks_on_calls_unless_forced(box, db, monkeypatch):
    box.build("22.10.1")
    monkeypatch.setattr(av, "calls_now", lambda: 3)
    with pytest.raises(av.VersionError, match="разговоров: 3"):
        av.request_switch(db, "22.10.1")
    av.request_switch(db, "22.10.1", force=True)
    assert req(box) == {"action": "ast-switch", "ver": "22.10.1", "wait": 300}


def test_request_switch_validations(box, db, monkeypatch):
    monkeypatch.setattr(av, "calls_now", lambda: 0)
    with pytest.raises(av.VersionError) as e:
        av.request_switch(db, "22.10.1")
    assert e.value.status == 404
    box.build("22.10.1", ok=False)
    with pytest.raises(av.VersionError, match="предпроверку"):
        av.request_switch(db, "22.10.1")
    (box.st / "asterisk-switch.json").write_text(
        json.dumps({"state": "pending", "deadline": int(time.time()) + 100})
    )
    with pytest.raises(av.VersionError, match="не подтверждено"):
        av.request_switch(db, "legacy")
    assert av.switch_state()["seconds_left"] > 0


def test_request_decision_and_drop_previous(box, db):
    with pytest.raises(av.VersionError):
        av.request_decision("ast-confirm")
    (box.st / "asterisk-switch.json").write_text(
        json.dumps({"state": "confirmed", "active": "22.10.1", "previous": "22.10.0"})
    )
    with pytest.raises(av.VersionError):
        av.request_decision("ast-confirm")
    av.request_decision("ast-revert")
    assert req(box) == {"action": "ast-revert"}
    (box.st.parent / "req" / "request").unlink()
    box.build("22.10.0")
    with pytest.raises(av.VersionError, match="прежняя"):
        av.request_drop("22.10.0")


def test_events_for_auto_rollback_and_failure(box, migrated_engine):
    from nodus import health_service as hs
    from tests.test_health import events

    def check():
        with Session(migrated_engine) as s:
            hs.check_helper(s)
            s.commit()

    state = box.st / "asterisk-switch.json"
    state.write_text(
        json.dumps(
            {
                "state": "rolled_back",
                "rolled_back_at": 1,
                "message": "Подтверждения не было, возвращена версия legacy",
            }
        )
    )
    check()
    check()  # повтор того же итога не плодит события
    ev = events(migrated_engine, "ast_rolled_back")
    assert len(ev) == 1 and ev[0].count == 1 and "Asterisk" in ev[0].title
    state.write_text(
        json.dumps({"state": "failed", "at": 2, "message": "модуль res_odbc не запущен"})
    )
    check()
    assert "res_odbc" in events(migrated_engine, "ast_failed")[0].title
    state.write_text(json.dumps({"state": "confirmed"}))
    check()
    assert events(migrated_engine, "ast_failed")[0].resolved_at is not None
    assert events(migrated_engine, "ast_rolled_back")[0].resolved_at is not None


@pytest.fixture()
def pair(box, tmp_path, monkeypatch):
    """Узел пары: файл ha.conf есть, роль берётся из status.json."""
    (tmp_path / "ha.conf").write_text("x")
    monkeypatch.setenv("NODUS_HA_CONF", str(tmp_path / "ha.conf"))
    monkeypatch.setenv("NODUS_HA_STATUS", str(tmp_path / "ha-status.json"))

    def role(r):
        (tmp_path / "ha-status.json").write_text(json.dumps({"local": r}))

    def stopped():  # Asterisk не запущен: is-active возвращает 3
        script(
            tmp_path / "bin" / "systemctl",
            f'echo "systemctl $@" >> {box.mark}\n[ "$1" = "is-active" ] && exit 3\nexit 0\n',
        )

    box.role, box.stopped = role, stopped
    return box


def test_prepare_writes_files_without_restart_on_standby(pair):
    pair.build("22.10.1")
    pair.role("standby")
    pair.stopped()
    assert "подготовлена" in sw.prepare("22.10.1")
    st = sw.read_state()
    assert st["state"] == "prepared" and st["active"] == "22.10.1" and st["previous"] == "legacy"
    assert (pair.opt / "current").resolve() == (pair.opt / "22.10.1").resolve()
    assert (pair.drop / "10-nodus-version.conf").exists()
    assert not any("restart" in m or "systemd-run" in m for m in pair.marks())


def test_prepare_refuses_primary_single_and_repeat(pair, tmp_path, monkeypatch):
    pair.build("22.10.1")
    pair.role("primary")
    with pytest.raises(sw.SwitchError, match="только на резервном"):
        sw.prepare("22.10.1")
    pair.role("standby")
    with pytest.raises(sw.SwitchError, match="уже выбрана"):
        sw.prepare("legacy")
    sw.prepare("22.10.1")
    with pytest.raises(sw.SwitchError, match="ещё не подтверждено"):
        sw.prepare("22.10.1")
    monkeypatch.setenv("NODUS_HA_CONF", str(tmp_path / "nope"))
    sw.write_state(state="confirmed")
    with pytest.raises(sw.SwitchError, match="не пара"):
        sw.prepare("22.10.1")


def test_confirm_prepared_needs_running_asterisk_then_confirms(pair):
    pair.build("22.10.1")
    pair.role("standby")
    pair.stopped()
    sw.prepare("22.10.1")
    with pytest.raises(sw.SwitchError, match="не запущен"):
        sw.confirm()
    script(
        Path(pair.mark).parent / "bin" / "systemctl",
        f'echo "systemctl $@" >> {pair.mark}\nexit 0\n',
    )
    sw.confirm()
    assert sw.read_state()["state"] == "confirmed"


def test_revert_prepared_on_standby_does_not_restart(pair):
    pair.build("22.10.1")
    pair.role("standby")
    pair.stopped()
    sw.prepare("22.10.1")
    pair.mark.unlink(missing_ok=True)
    assert sw.revert() == "Возвращена версия legacy"
    assert sw.read_state()["state"] == "rolled_back"
    assert not any(m == "systemctl restart asterisk.service" for m in pair.marks())


def test_not_running_module_is_a_problem(box):
    """Настоящий Asterisk пишет у незагруженного модуля «Not Running»: это не «Running»."""
    box.build("22.10.1")
    script(
        box.opt / "22.10.1" / "sbin" / "asterisk",
        """
cmd="${@: -1}"
case "$cmd" in
  "core show version") echo "Asterisk 22.10.1 built by x";;
  "module show like "*) echo "${cmd#module show like }  ODBC resource  0  Not Running  core";;
  "odbc show") echo "Connected: yes";;
esac
""",
    )
    with pytest.raises(sw.SwitchError, match="не запущен"):
        sw.switch("22.10.1", 300)


def test_fewer_endpoints_after_start_means_rollback(box):
    asterisk_stub(box.legacy, "22.5.2", endpoints=12)
    box.build("22.10.1", endpoints=3)
    with pytest.raises(sw.SwitchError, match="загружено линий 3 из 12"):
        sw.switch("22.10.1", 300)
    assert sw.read_state()["state"] == "failed"


def test_all_endpoints_loaded_passes_and_is_recorded(box):
    asterisk_stub(box.legacy, "22.5.2", endpoints=12)
    box.build("22.10.1", endpoints=12)
    sw.switch("22.10.1", 300)
    st = sw.read_state()
    assert st["state"] == "pending" and st["endpoints_before"] == 12


def test_boot_reverts_expired_pending_and_restores_timer(box):
    box.build("22.10.1")
    sw.switch("22.10.1", 300)
    assert sw.boot().startswith("Таймер отката восстановлен")
    assert sum(m.startswith("systemd-run") for m in box.marks()) == 2  # первый и после загрузки
    sw.write_state(deadline=int(time.time()) - 5)
    assert sw.boot() == "Возвращена версия legacy"
    st = sw.read_state()
    assert st["state"] == "rolled_back" and st["auto"] is True
    assert sw.boot() == "Нет неподтверждённого переключения"


def test_switch_waits_for_calls_then_starts(box, db, monkeypatch):
    box.build("22.10.1")
    calls = {"n": 2}
    monkeypatch.setattr(av, "calls_now", lambda: calls["n"])
    av.request_switch(db, "22.10.1", when_idle=True)
    assert av.wait_info(db)["target"] == "22.10.1"
    assert not (box.st.parent / "req" / "request").exists()  # пока разговоры идут — ничего
    assert av.wait_tick(db) == ""
    calls["n"] = 0
    assert av.wait_tick(db) == "started"
    assert req(box)["action"] == "ast-switch" and av.wait_info(db) is None
    assert av.wait_tick(db) == ""


def test_wait_expires_cancels_and_reports_failure(box, db, monkeypatch):
    box.build("22.10.1")
    monkeypatch.setattr(av, "calls_now", lambda: 1)
    av.request_switch(db, "22.10.1", when_idle=True)
    av.merge_json(db, "health.state", ast_wait={"target": "22.10.1", "since": 1, "until": 2})
    assert av.wait_tick(db) == "expired" and av.wait_info(db) is None
    av.request_switch(db, "22.10.1", when_idle=True)
    av.cancel_wait(db)
    assert av.wait_info(db) is None
    av.request_switch(db, "22.10.1", when_idle=True)
    monkeypatch.setattr(av, "calls_now", lambda: 0)
    monkeypatch.setattr(av, "installed", lambda: [])  # версию удалили, пока ждали
    assert av.wait_tick(db).startswith("failed:") and av.wait_info(db) is None


def test_when_idle_without_calls_starts_at_once(box, db, monkeypatch):
    box.build("22.10.1")
    monkeypatch.setattr(av, "calls_now", lambda: 0)
    av.request_switch(db, "22.10.1", when_idle=True)
    assert req(box)["action"] == "ast-switch" and av.wait_info(db) is None


def test_promoted_arms_rollback_timer_for_prepared_version(pair):
    """После переключения узлов подготовленная версия ждёт подтверждения, как при обычном включении."""
    pair.build("22.10.1")
    pair.role("standby")
    pair.stopped()
    sw.prepare("22.10.1")
    assert "работает" in sw.promoted()
    st = sw.read_state()
    assert st["state"] == "pending" and st["deadline"] > st["at"]
    assert any(
        m.startswith("systemd-run --unit=nodus-ast-rollback --on-active=300s") for m in pair.marks()
    )
    assert sw.promoted() == "Подготовленной версии нет"  # повтор ничего не делает


def test_promoted_without_prepared_version_does_nothing(pair):
    assert sw.promoted() == "Подготовленной версии нет"
    assert not any(m.startswith("systemd-run") for m in pair.marks())
