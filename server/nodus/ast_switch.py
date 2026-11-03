"""Переключение версии Asterisk от root: включить собранную рядом версию, подтвердить, откатить.

Запускает помощник (deploy/root-helper.sh):
python -m nodus.ast_switch switch <версия|legacy> <сек> | prepare <версия> | confirm |
revert [--auto].
Порядок как при смене сети: запись прежнего состояния -> таймер отката -> переключение -> проверки
после запуска. Не прошли проверки или подтверждения нет за отведённое время — возвращается прежняя
версия. «legacy» — установка из первой сборки (/usr/sbin/asterisk).

Что меняется: для версии создаются конфиг /etc/asterisk/versions/<версия>.conf (копия asterisk.conf
с путями этой версии), каталог данных /opt/asterisk/<версия>/data (ссылки на общие файлы Asterisk и
свои описания команд), дополнение к службе systemd (ExecStart) и ссылка /opt/asterisk/current.
Общие /etc/asterisk, база, записи и звуки не копируются и не меняются.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from nodus import asterisk_versions as av
from nodus.paths import app_root

LEGACY = "legacy"
TIMER_UNIT = "nodus-ast-rollback"
MIN_WAIT, MAX_WAIT = 120, 1800
OWN_DATA = ("documentation", "rest-api", "static-http")
START_WAIT = 90  # секунд ждать ответа Asterisk после запуска
SELFTEST_WAIT = 20  # секунд ждать результат пробного вызова


class SwitchError(Exception):
    pass


def _env(name: str, default: str) -> Path:
    return Path(os.environ.get(name, default))


def opt() -> Path:
    return av.opt_dir()


def etc() -> Path:
    return _env("NODUS_AST_ETC", "/etc/asterisk")


def dropin_file() -> Path:
    d = _env("NODUS_AST_DROPIN", "/etc/systemd/system/asterisk.service.d")
    return d / "10-nodus-version.conf"


def varlib() -> Path:
    return _env("NODUS_AST_VARLIB", "/var/lib/asterisk")


def legacy_bin() -> Path:
    return _env("NODUS_AST_LEGACY_BIN", "/usr/sbin/asterisk")


def state_file() -> Path:
    return _env("NODUS_OS_STATE", "/var/lib/nodus-apply-state") / "asterisk-switch.json"


def read_state() -> dict[str, Any]:
    try:
        d = json.loads(state_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(**fields: Any) -> dict[str, Any]:
    st = {**read_state(), **fields}
    tmp = state_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False))
    tmp.chmod(0o644)
    tmp.replace(state_file())
    return st


def run(args: list[str], check: bool = True, timeout: int = 90) -> subprocess.CompletedProcess[str]:
    r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)  # noqa: S603
    if check and r.returncode != 0:
        raise SwitchError(f"{' '.join(args[:2])}: {(r.stderr or r.stdout).strip()[:300]}")
    return r


def required_modules() -> list[str]:
    """Нужные модули — из общего списка сборки (deploy/asterisk-common.sh)."""
    text = (app_root() / "deploy" / "asterisk-common.sh").read_text()
    m = re.search(r"AST_REQUIRED_MODULES=\(([^)]*)\)", text)
    return m.group(1).split() if m else []


def binary_and_conf(label: str) -> tuple[Path, Path]:
    if label == LEGACY:
        return legacy_bin(), etc() / "asterisk.conf"
    return opt() / label / "sbin" / "asterisk", etc() / "versions" / f"{label}.conf"


def active_label() -> str:
    return str(read_state().get("active") or LEGACY)


# ---- файлы версии ----------------------------------------------------------------------------


def write_version_conf(ver: str) -> None:
    base = (etc() / "asterisk.conf").read_text()
    values = {
        "astmoddir": f"{opt() / ver}/lib/asterisk/modules",
        "astsbindir": f"{opt() / ver}/sbin",
        "astdatadir": f"{opt() / ver}/data",
    }
    present = {m.group(1) for ln in base.splitlines() if (m := re.match(r"\s*(\w+)\s*=>", ln))}
    missing = [k for k in values if k not in present]
    out = []
    seen = False
    for line in base.splitlines():
        m = re.match(r"\s*(\w+)\s*=>", line)
        head = line.strip()
        if head == "[directories]" and seen:
            continue  # пустой повтор раздела: у версии он один
        if head.startswith("[directories]"):
            # Без (!): это шаблон, и Asterisk игнорирует его каталоги — новая версия брала бы
            # модули и описания версии, которая работает сейчас.
            seen = True
            out.append("[directories]")
            out.extend(f"{k} => {values[k]}" for k in missing)
            missing = []
            continue
        out.append(f"{m.group(1)} => {values[m.group(1)]}" if m and m.group(1) in values else line)
    if missing:
        raise SwitchError("В asterisk.conf нет раздела [directories]")
    d = etc() / "versions"
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / f"{ver}.conf.tmp"
    tmp.write_text("\n".join(out) + "\n")
    tmp.chmod(0o644)
    tmp.replace(d / f"{ver}.conf")


def build_datadir(ver: str) -> None:
    """Каталог данных версии: ссылки на общие файлы, а описания команд и статика — свои."""
    root = opt() / ver / "data"
    shutil.rmtree(root, ignore_errors=True)
    root.mkdir(parents=True)
    own = opt() / ver / "datadir-own"
    names = {p.name for p in varlib().iterdir()} if varlib().is_dir() else set()
    names |= {n for n in OWN_DATA if (own / n).exists()}
    for name in sorted(names):
        mine = own / name
        target = mine if name in OWN_DATA and mine.exists() else varlib() / name
        (root / name).symlink_to(target)
    try:
        shutil.chown(root, user="asterisk", group="asterisk")
    except (LookupError, PermissionError):
        pass


def write_dropin(label: str) -> None:
    f = dropin_file()
    if label == LEGACY:
        f.unlink(missing_ok=True)
        return
    exe, conf = binary_and_conf(label)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(
        "[Service]\nExecStart=\n"
        f"ExecStart={exe} -f -C {conf}\nExecReload=\n"
        f"ExecReload={exe} -C {conf} -rx 'core reload'\n"
    )


def arm_timer(seconds: int, what: str) -> None:
    """Таймер автоотката: одноразовая служба systemd, запускающая `revert --auto`.

    Прошлая сработавшая (или упавшая) служба остаётся загруженной и мешает создать новую с тем же
    именем — сначала убираем её. Окружение передаём явно: служба стартует из «/» без PYTHONPATH,
    а пакет в venv может быть старой копии без файлов программы.
    """
    for unit in (f"{TIMER_UNIT}.timer", f"{TIMER_UNIT}.service"):
        run(["systemctl", "stop", unit], check=False)
    run(["systemctl", "reset-failed", f"{TIMER_UNIT}.timer", f"{TIMER_UNIT}.service"], check=False)
    root = app_root()
    env = {k: v for k, v in os.environ.items() if k.startswith("NODUS_")}
    env["NODUS_APP_DIR"] = str(root)
    env["PYTHONPATH"] = str(root / "server") if (root / "server" / "nodus").is_dir() else ""
    setenv = [f"--setenv={k}={v}" for k, v in sorted(env.items()) if v]
    run(["systemd-run", f"--unit={TIMER_UNIT}", f"--on-active={seconds}s",
         f"--description=NodusPBX: {what}", *setenv,
         sys.executable, "-m", "nodus.ast_switch", "revert", "--auto"])  # fmt: skip


def set_current(label: str) -> None:
    link = opt() / "current"
    link.unlink(missing_ok=True)
    if label != LEGACY:
        link.symlink_to(opt() / label)


def endpoints_loaded(label: str) -> int | None:
    """Сколько линий (endpoint) загружено в работающий Asterisk этой версии; None — не ответил."""
    exe, conf = binary_and_conf(label)
    r = run([str(exe), "-C", str(conf), "-rx", "pjsip list endpoints"], check=False, timeout=30)
    out = r.stdout + r.stderr
    if r.returncode != 0 or "Unable to connect" in out:
        return None
    m = re.search(r"Objects found:\s*(\d+)", out)
    return int(m.group(1)) if m else 0


def selftest_call(ask: Callable[[str], str]) -> str | None:
    """Пробный вызов: канал проходит диалплан, служба NodusPBX (AGI) отвечает, база читается.
    Никому не звонит. None — всё хорошо или проверки в диалплане ещё нет (старые настройки)."""
    if "nodus-selftest" not in ask("dialplan show s@nodus-selftest"):
        return None
    ask("database del nodus selftest")
    started = time.time()
    ask("channel originate Local/s@nodus-selftest application Wait 1")
    deadline = started + SELFTEST_WAIT
    while time.time() < deadline:
        m = re.search(r"Value:\s*(\d+):ok", ask("database get nodus selftest"))
        if m and int(m.group(1)) >= int(started) - 2:
            return None
        time.sleep(1)
    return "пробный вызов не прошёл: служба NodusPBX (AGI) или база не ответили на вызов"


def smoke(label: str, endpoints_before: int | None = None) -> list[str]:
    """Проверки после запуска; возвращает список найденных проблем (пусто — всё хорошо)."""
    exe, conf = binary_and_conf(label)

    def ask(cmd: str) -> str:
        r = run([str(exe), "-C", str(conf), "-rx", cmd], check=False, timeout=30)
        return r.stdout + r.stderr

    deadline = time.time() + START_WAIT
    out = ""
    while time.time() < deadline:
        out = ask("core show version")
        if re.search(r"Asterisk\s+\d", out) and (label == LEGACY or label in out):
            break
        time.sleep(2)
    else:
        return [f"Asterisk не ответил как версия {label} за {START_WAIT} с"]
    problems = []
    if run(["systemctl", "is-active", "--quiet", "asterisk.service"], check=False).returncode != 0:
        problems.append("служба asterisk не работает")
    for mod in required_modules():
        # у незагруженного модуля Asterisk пишет «Not Running»: это не «Running»
        if not re.search(r"(?<!Not )Running", ask(f"module show like {mod}.so")):
            problems.append(f"модуль {mod} не запущен")
    if re.search(r"Connected:\s*no", ask("odbc show"), re.I):
        problems.append("нет связи с базой (ODBC)")
    problem = selftest_call(ask)
    if problem:
        problems.append(problem)
    if endpoints_before:  # линии из базы должны загрузиться все, а не часть
        have = endpoints_loaded(label)
        deadline = time.time() + 20  # линии из базы подтягиваются не мгновенно
        while have is not None and have < endpoints_before and time.time() < deadline:
            time.sleep(2)
            have = endpoints_loaded(label)
        if have is None or have < endpoints_before:
            problems.append(f"загружено линий {have or 0} из {endpoints_before}")
    return problems


def apply_label(label: str, restart: bool = True, endpoints_before: int | None = None) -> list[str]:
    """Записать файлы версии; restart=False — только подготовить (резервный узел пары)."""
    if label != LEGACY:
        write_version_conf(label)
        build_datadir(label)
    write_dropin(label)
    set_current(label)
    run(["systemctl", "daemon-reload"])
    if not restart:
        return []
    run(["systemctl", "restart", "asterisk.service"])
    return smoke(label, endpoints_before)


def asterisk_running() -> bool:
    return (
        run(["systemctl", "is-active", "--quiet", "asterisk.service"], check=False).returncode == 0
    )


def should_restart() -> bool:
    """Перезапускать Asterisk при откате или подтверждении: он работает или узел — главный.
    На резервном узле пары Asterisk остановлен намеренно, его запустит только переключение."""
    if asterisk_running():
        return True
    try:
        st = json.loads(_env("NODUS_HA_STATUS", "/run/nodus-ha/status.json").read_text())
    except (OSError, ValueError):
        return not os.path.exists(os.environ.get("NODUS_HA_CONF", "/etc/nodus/ha.conf"))
    return st.get("local") == "primary"


# ---- команды ---------------------------------------------------------------------------------


def _validate(target: str) -> None:
    if target == LEGACY:
        if not legacy_bin().exists():
            raise SwitchError("Прежней установки Asterisk нет")
        return
    try:
        av.check_version_raw(target)
    except ValueError as e:
        raise SwitchError(str(e)) from e
    if not (opt() / target / "sbin" / "asterisk").is_file():
        raise SwitchError(f"Версия {target} не собрана")
    rep = av.last_report(target)
    if rep.get("ok") is not True:
        raise SwitchError(f"Версия {target} не прошла предпроверку сборки")


def switch(target: str, wait: int) -> str:
    st = read_state()
    if st.get("state") == "pending":
        raise SwitchError("Предыдущее переключение ещё не подтверждено")
    if os.path.exists(os.environ.get("NODUS_HA_CONF", "/etc/nodus/ha.conf")):
        raise SwitchError("Станция в паре узлов: версию меняют по порядку для пары (раздел «Пара»)")
    old = active_label()
    if target == old:
        raise SwitchError(f"Версия {target} уже работает")
    _validate(target)
    wait = max(MIN_WAIT, min(MAX_WAIT, int(wait)))
    now = int(time.time())
    before = endpoints_loaded(old)  # пока работает прежняя версия: сколько линий она держит
    write_state(state="pending", active=target, previous=old, target=target, at=now,
                deadline=now + wait, message="", auto=False, endpoints_before=before)  # fmt: skip
    try:
        arm_timer(wait, "откат версии Asterisk без подтверждения")
        problems = apply_label(target, endpoints_before=before)
    except Exception as e:
        problems = [str(e)]
    if problems:
        run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
        back = _restore(old)
        write_state(state="failed", active=old, previous="", message="; ".join(problems)[:300])
        raise SwitchError(f"Версия {target} не включилась ({'; '.join(problems)[:200]}). {back}")
    return (
        f"Версия {target} включена. Проверьте звонки и подтвердите в течение "
        f"{wait // 60} мин., иначе вернётся {old}"
    )


def _restore(label: str, restart: bool = True) -> str:
    try:
        probs = apply_label(label, restart)
    except Exception as e:  # noqa: BLE001
        return f"Прежнюю версию вернуть не удалось: {e}"
    done = "Прежняя версия возвращена"
    return done if not probs else done + ", но: " + "; ".join(probs)


def prepare(target: str) -> str:
    """Резервный узел пары: записать файлы версии без запуска Asterisk. Версия вступит в силу
    при переключении узлов; проверить и подтвердить её нужно на новом главном."""
    st = read_state()
    if st.get("state") in ("pending", "prepared"):
        raise SwitchError("Предыдущее переключение ещё не подтверждено")
    if not os.path.exists(os.environ.get("NODUS_HA_CONF", "/etc/nodus/ha.conf")):
        raise SwitchError("Это не пара узлов: используйте обычное включение версии")
    old = active_label()
    if target == old:
        raise SwitchError(f"Версия {target} уже выбрана")
    _validate(target)
    if not _is_standby():
        raise SwitchError("Подготовка без перезапуска — только на резервном узле пары")
    apply_label(target, restart=False)
    write_state(state="prepared", active=target, previous=old, target=target,
                at=int(time.time()), message="", auto=False)  # fmt: skip
    return f"Версия {target} подготовлена: вступит в силу при переключении узлов"


def promoted(wait: int = 300) -> str:
    """Узел стал главным. Версия, подготовленная на нём как на резервном, теперь работает без
    подтверждения: взвести таймер отката, как при обычном включении."""
    st = read_state()
    if st.get("state") != "prepared":
        return "Подготовленной версии нет"
    wait = max(MIN_WAIT, min(MAX_WAIT, int(wait)))
    now = int(time.time())
    write_state(state="pending", at=now, deadline=now + wait, message="", auto=False)
    arm_timer(wait, "откат версии Asterisk без подтверждения (после переключения узлов)")
    return (
        f"Версия {st.get('active')} работает: подтвердите в течение {wait // 60} мин., "
        f"иначе вернётся {st.get('previous')}"
    )


def _is_standby() -> bool:
    try:
        st = json.loads(_env("NODUS_HA_STATUS", "/run/nodus-ha/status.json").read_text())
    except (OSError, ValueError):
        return False
    return st.get("local") == "standby"


def confirm() -> str:
    st = read_state()
    if st.get("state") == "prepared":
        if not asterisk_running():
            raise SwitchError(
                "Asterisk на этом узле не запущен: подтверждать нужно на новом "
                "главном после переключения узлов"
            )
        problems = smoke(str(st.get("active")))
        if problems:
            raise SwitchError("Проверки не пройдены: " + "; ".join(problems))
    elif st.get("state") != "pending":
        raise SwitchError("Нет переключения, ожидающего подтверждения")
    run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
    write_state(state="confirmed", message="Подтверждено", confirmed_at=int(time.time()))
    return (
        f"Версия {st.get('active')} подтверждена. "
        f"Прежняя ({st.get('previous')}) сохранена для отката"
    )


def revert(auto: bool = False) -> str:
    st = read_state()
    prev = str(st.get("previous") or "")
    if st.get("state") in ("pending", "confirmed", "prepared") and prev:
        pass  # подтверждённое переключение тоже можно откатить кнопкой
    else:
        if auto:
            return "Откат не нужен"
        raise SwitchError("Нет версии, к которой можно вернуться")
    run(["systemctl", "stop", f"{TIMER_UNIT}.timer"], check=False)
    msg = _restore(prev, restart=st.get("state") != "prepared" or should_restart())
    ok = msg == "Прежняя версия возвращена"
    why = "Подтверждения не было, возвращена версия " if auto else "Возвращена версия "
    write_state(
        state="rolled_back" if ok else "failed",
        active=prev,
        previous="",
        auto=auto,
        message=why + prev if ok else msg,
        rolled_back_at=int(time.time()),
    )
    if not ok:
        raise SwitchError(msg)
    return f"Возвращена версия {prev}"


def boot() -> str:
    """При запуске сервера: неподтверждённое переключение не должно висеть бесконечно. Таймер
    systemd пропал при перезагрузке: срок вышел — вернуть прежнюю версию, иначе поставить таймер
    на оставшееся время."""
    st = read_state()
    if st.get("state") != "pending":
        return "Нет неподтверждённого переключения"
    left = int(st.get("deadline") or 0) - int(time.time())
    if left <= 0:
        return revert(auto=True)
    arm_timer(max(left, 5), "откат версии Asterisk без подтверждения (после перезагрузки)")
    return f"Таймер отката восстановлен: осталось {left} с"


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    try:
        if cmd == "switch":
            msg = switch(argv[1], int(argv[2]))
        elif cmd == "prepare":
            msg = prepare(argv[1])
        elif cmd == "confirm":
            msg = confirm()
        elif cmd == "revert":
            msg = revert(auto="--auto" in argv)
        elif cmd == "boot":
            msg = boot()
        elif cmd == "promoted":
            msg = promoted()
        else:
            raise SwitchError("Неизвестная команда")
    except (SwitchError, OSError, ValueError, IndexError, subprocess.SubprocessError) as e:
        print(str(e), file=sys.stderr)
        return 1
    print(msg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
