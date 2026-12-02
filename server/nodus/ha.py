"""Два узла active/standby: потоковая репликация PostgreSQL, переключение по сигналам keepalived.

Работает от root (команда nodus-ha). Решения принимает чистая функция decide(), остальное — тонкая
обёртка над pg_ctlcluster, pg_basebackup, systemctl. Все внешние вызовы идут через Shell, поэтому
логика проверяется тестами без настоящих серверов.
Защиты от «двух активных» (split-brain) аппаратной нет: узел, у которого пропала связь с соседом,
считает себя вправе взять адрес. Это сознательное решение проекта (нет STONITH), о нём в docs/HA.md.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import shutil
import subprocess  # noqa: S404
import sys
import syslog
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import psycopg

CONF_PATH = "/etc/nodus/ha.conf"
ENV_PATH = "/etc/nodus/nodus.env"
SERVICES = ("asterisk", "nodus-agi", "nodus-provision", "nodus")  # запуск — в обратном
SLOT = "nodus_standby"
STATUS_PATH = "/run/nodus-ha/status.json"
MARK_BEGIN, MARK_END = "# BEGIN nodus-ha", "# END nodus-ha"

# Что делать при получении адреса (MASTER) и при его потере (BACKUP)
PROMOTE, START, YIELD, SPLIT, FAULT, STOP = "promote", "start", "yield", "split", "fault", "stop"


class HaError(RuntimeError):
    pass


PG_ETC = "/etc/postgresql"
HANDOVER_TTL = 120  # метка «штатная остановка главного» действует столько секунд
HANDOVER_TAG = "nodus-ha-handover"
BOOT_GRACE = 180  # секунд после загрузки сервера, когда сосед ещё может подняться


def detect_pg_version(base: str = PG_ETC, cluster: str = "main") -> str:
    """Версия PostgreSQL, у которой есть кластер `main` (старшая, если их несколько); иначе 16."""
    found = []
    root = Path(base)
    if root.is_dir():
        for d in root.iterdir():
            if d.name.isdigit() and (d / cluster / "postgresql.conf").is_file():
                found.append(int(d.name))
    return str(max(found)) if found else "16"


@dataclass
class HaConfig:
    node_name: str
    self_address: str
    peer_address: str
    vip: str
    interface: str
    vip_prefix: int = 24
    vrrp_id: int = 51
    priority: int = 100
    auth_pass: str = field(default_factory=lambda: secrets.token_hex(4))
    pg_version: str = field(default_factory=detect_pg_version)
    pg_cluster: str = "main"
    pg_port: int = 5432
    db_name: str = "nodus"
    watch: str = (
        ""  # контрольные адреса через запятую (шлюз, NAS): только уведомление, не влияют на роли
    )
    promote_wait: int = 10  # секунд, которые резервный проверяет, что главный правда пропал

    @property
    def watch_list(self) -> list[str]:
        return [w.strip() for w in self.watch.split(",") if w.strip()]

    @classmethod
    def load(cls, path: str = CONF_PATH) -> HaConfig:
        data: dict[str, str] = {}
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.lstrip().startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                data[k.strip().lower()] = v.strip()
        try:
            return cls(
                node_name=data["node_name"], self_address=data["self_address"],
                peer_address=data["peer_address"], vip=data["vip"], interface=data["interface"],
                vip_prefix=int(data.get("vip_prefix", 24)), vrrp_id=int(data.get("vrrp_id", 51)),
                priority=int(data.get("priority", 100)), auth_pass=data.get("auth_pass", "nodus"),
                pg_version=data.get("pg_version") or detect_pg_version(), pg_cluster=data.get("pg_cluster", "main"),
                pg_port=int(data.get("pg_port", 5432)), db_name=data.get("db_name", "nodus"),
                watch=data.get("watch", ""),
                promote_wait=int(data.get("promote_wait", 10)),
            )  # fmt: skip
        except KeyError as e:
            raise HaError(f"в {path} нет параметра {e.args[0]}") from e

    def dump(self) -> str:
        return "".join(f"{k}={v}\n" for k, v in self.__dict__.items())

    @property
    def data_dir(self) -> str:
        return f"/var/lib/postgresql/{self.pg_version}/{self.pg_cluster}"

    @property
    def etc_dir(self) -> str:
        return f"/etc/postgresql/{self.pg_version}/{self.pg_cluster}"


def check_config(c: HaConfig) -> None:
    import ipaddress

    for name in ("self_address", "peer_address", "vip"):
        try:
            ipaddress.ip_address(getattr(c, name))
        except ValueError as e:
            raise HaError(f"{name}: не адрес «{getattr(c, name)}»") from e
    if len({c.self_address, c.peer_address, c.vip}) != 3:
        raise HaError("адреса этого узла, соседа и общий адрес должны быть разными")
    if not 1 <= c.vip_prefix <= 32 or not 1 <= c.vrrp_id <= 255 or not 1 <= c.priority <= 254:
        raise HaError("маска, номер VRRP или приоритет вне допустимых значений")
    for w in c.watch_list:
        try:
            ipaddress.ip_address(w)
        except ValueError as e:
            raise HaError(f"контрольный адрес: не адрес «{w}»") from e
    if not 0 <= c.promote_wait <= 120:
        raise HaError("promote_wait: 0–120 с")
    if not re.fullmatch(r"[A-Za-z0-9_.:-]{1,15}", c.interface):
        raise HaError("неверное имя сетевого интерфейса")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", c.node_name):
        raise HaError("имя узла: латиница, цифры, - и _")


# ---- решения ------------------------------------------------------------------------------


def decide(event: str, local: str, peer: str | None) -> str:
    """event: master | backup | fault. local/peer: primary | standby | down (peer None = нет связи).

    Возвращает действие: promote (стать главным и запустить службы), start (запустить службы),
    yield (отдать адрес: главный — сосед), split (оба главные: ничего не запускать),
    fault (нет PostgreSQL), stop (остановить службы). Шлюз, NAS и прочие адреса на решение не влияют:
    важна только работоспособность самих серверов.
    """
    if event in ("backup", "fault"):
        return STOP
    if local == "down":
        return FAULT
    if local == "standby":
        return YIELD if peer == "primary" else PROMOTE
    return SPLIT if peer == "primary" else START


# ---- обёртки над системой -------------------------------------------------------------------


class Shell(Protocol):
    def run(
        self,
        cmd: list[str],
        *,
        user: str | None = None,
        check: bool = True,
        input: str | None = None,
    ) -> str: ...


class RealShell:
    def ok(self, cmd: list[str]) -> bool:
        return _ok(cmd)

    def run(
        self,
        cmd: list[str],
        *,
        user: str | None = None,
        check: bool = True,
        input: str | None = None,
    ) -> str:
        if user:
            cmd = ["runuser", "-u", user, "--", *cmd]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, check=False, input=input)  # noqa: S603
        except FileNotFoundError as e:
            if check:
                raise HaError(f"не найдена команда {cmd[0]}") from e
            return ""
        if check and p.returncode != 0:
            raise HaError(f"{' '.join(cmd[:3])}…: {(p.stderr or p.stdout).strip()}")
        return p.stdout


def _ok(cmd: list[str]) -> bool:
    try:
        return subprocess.run(cmd, capture_output=True, check=False, timeout=10).returncode == 0  # noqa: S603
    except FileNotFoundError as e:
        raise HaError(f"не найдена команда {cmd[0]}") from e
    except subprocess.TimeoutExpired:
        return False


def read_env(path: str | None = None) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in Path(path or ENV_PATH).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def pg_state(host: str, port: int, db: str, password: str, timeout: int = 3) -> str | None:
    """primary | standby | None (не отвечает)."""
    try:
        with psycopg.connect(host=host, port=port, dbname=db, user="replicator", password=password,
                             connect_timeout=timeout) as conn:  # fmt: skip
            row = conn.execute("SELECT pg_is_in_recovery()").fetchone()
            return "standby" if row and row[0] else "primary"
    except psycopg.Error:
        return None


def lsn_to_int(text: str) -> int:
    hi, _, lo = text.strip().partition("/")
    return (int(hi, 16) << 32) + int(lo, 16)


def parse_controldata(text: str) -> dict:
    """pg_controldata (LC_ALL=C): состояние кластера, линия времени и точка REDO последней контрольной точки."""
    out: dict = {}
    for line in text.splitlines():
        key, _, val = line.partition(":")
        key, val = key.strip(), val.strip()
        if key == "Database cluster state":
            out["state"] = val
        elif key == "Latest checkpoint's TimeLineID":
            out["tli"] = int(val)
        elif key == "Latest checkpoint's REDO location":
            out["redo"] = lsn_to_int(val)
    return out


def parse_history(text: str) -> dict[int, int]:
    """Файл истории линий времени: «<линия> <LSN ответвления> <причина>» → {линия: LSN, где она закончилась}."""
    out: dict[int, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit() and "/" in parts[1]:
            out[int(parts[0])] = lsn_to_int(parts[1])
    return out


def follow_verdict(local: dict, peer_tli: int, history: dict[int, int]) -> str | None:
    """None — присоединиться к главному безопасно; иначе причина (нужна полная копия, rejoin).

    Разошедшиеся ветки с одним номером линии (оба узла повысились из одной точки) PostgreSQL сам не
    замечает: репликация «работает», а данные разные."""
    tli, redo, state = local.get("tli"), local.get("redo"), str(local.get("state", ""))
    if tli is None or redo is None:
        return "не удалось прочитать состояние базы этого узла (pg_controldata)"
    if tli > peer_tli:
        return f"линия времени этого узла ({tli}) новее, чем у главного ({peer_tli})"
    if tli == peer_tli:
        if "in recovery" in state or "in archive recovery" in state:
            return None  # этот узел уже следовал за главным на этой линии
        return f"оба узла были главными на одной линии времени {tli}: базы разошлись"
    if tli not in history:
        return f"в истории главного нет линии {tli} этого узла: базы разошлись"
    if redo > history[tli]:
        return (f"этот узел записал данные после точки ответвления главного "
                f"({redo:X} > {history[tli]:X}): базы разошлись")  # fmt: skip
    return None


def status_path() -> Path:
    return Path(os.environ.get("NODUS_HA_STATUS", STATUS_PATH))


def read_status(stale_seconds: int = 30) -> dict | None:
    """Файл состояния кластера (его обновляет проверка keepalived раз в 3 с) с полями age_seconds и
    stale. None — кластер не настроен или файла нет."""
    try:
        data = json.loads(status_path().read_text(encoding="utf-8"))
        data["age_seconds"] = max(0, int(time.time()) - int(data.get("at", 0)))
    except (OSError, ValueError, TypeError):
        return None
    data["stale"] = data["age_seconds"] > stale_seconds
    return data


class Node:
    def __init__(self, conf: HaConfig, sh: Shell | None = None, env: dict[str, str] | None = None):
        self.c, self.sh = conf, sh or RealShell()
        self.env = env if env is not None else read_env()
        self.state_path = "/run/nodus-ha/state.json"
        self.now = time.time
        self.sleep = time.sleep

    # состояние
    def local_state(self) -> str:
        return pg_state(self.c.self_address, self.c.pg_port, self.c.db_name,
                        self.env.get("NODUS_REPLICATOR_PASSWORD", "")) or "down"  # fmt: skip

    def peer_state(self) -> str | None:
        return pg_state(self.c.peer_address, self.c.pg_port, self.c.db_name,
                        self.env.get("NODUS_REPLICATOR_PASSWORD", ""))  # fmt: skip

    # службы
    def stop_services(self) -> None:
        for s in SERVICES:
            self.sh.run(["systemctl", "stop", s], check=False)

    def start_services(self) -> None:
        """Запускает все службы; ошибка одной не должна оставлять остальные незапущенными."""
        failed: list[str] = []
        for s in reversed(SERVICES):
            try:
                self.sh.run(["systemctl", "start", s])
            except HaError as e:
                failed.append(s)
                print(f"nodus-ha: не запустилась служба {s}: {e}", file=sys.stderr)
        if failed:
            raise HaError("не запустились службы: " + ", ".join(failed))

    def disable_autostart(self) -> None:
        for s in SERVICES:
            self.sh.run(["systemctl", "disable", s], check=False)

    # PostgreSQL
    def pg(self, verb: str) -> None:
        self.sh.run(["pg_ctlcluster", self.c.pg_version, self.c.pg_cluster, verb])

    def promote(self) -> None:
        self.sh.run(["pg_ctlcluster", self.c.pg_version, self.c.pg_cluster, "promote"])
        for _ in range(30):
            if self.local_state() == "primary":
                return
            time.sleep(1)
        raise HaError("PostgreSQL не стал главным за 30 секунд")

    def psql(self, sql_text: str, db: str = "postgres", **params: str) -> str:
        """Запрос от имени postgres. Значения передаются как переменные psql (:'имя'), не текстом."""
        cmd = ["psql", "-p", str(self.c.pg_port), "-d", db, "-At", "-X"]
        for k, v in params.items():
            cmd += ["-v", f"{k}={v}"]
        # переменные psql подставляются только из стандартного ввода, не из -c
        return self.sh.run([*cmd, "-f", "-"], user="postgres", input=sql_text + ";\n")

    def prepare_postgres(self) -> bool:
        """Настройки репликации и доступ соседа. True, если нужен перезапуск."""
        c = self.c
        conf = Path(c.etc_dir) / "conf.d" / "nodus-ha.conf"
        conf.parent.mkdir(parents=True, exist_ok=True)
        text = (
            f"listen_addresses = 'localhost,{c.self_address}'\n"
            "wal_level = replica\nmax_wal_senders = 10\nmax_replication_slots = 10\n"
            "wal_keep_size = 1GB\nhot_standby = on\nwal_log_hints = on\n"
        )
        changed = not conf.exists() or conf.read_text() != text
        conf.write_text(text)
        hba = Path(c.etc_dir) / "pg_hba.conf"
        block = (
            f"{MARK_BEGIN}\n"
            f"host replication replicator {c.peer_address}/32 scram-sha-256\n"
            f"host {c.db_name} replicator {c.peer_address}/32 scram-sha-256\n"
            # проверка собственного состояния идёт на свой адрес — ему тоже нужно правило
            f"host {c.db_name} replicator {c.self_address}/32 scram-sha-256\n"
            f"{MARK_END}\n"
        )
        old = hba.read_text()
        new = (
            re.sub(rf"{MARK_BEGIN}.*?{MARK_END}\n", "", old, flags=re.S).rstrip("\n") + "\n" + block
        )
        if new != old:
            hba.write_text(new)
            changed = True
        return changed

    def setup_rsync(self, env_path: str | None = None) -> str:
        """Приём записей от соседа: пароль в nodus.env, конфигурация и служба rsync-демона."""
        c = self.c
        env_file = Path(env_path or ENV_PATH)
        pw = self.env.get("NODUS_RSYNC_PASSWORD")
        if not pw:
            pw = secrets.token_urlsafe(18)
            with env_file.open("a") as f:
                f.write(f"NODUS_RSYNC_PASSWORD={pw}\n")
            self.env["NODUS_RSYNC_PASSWORD"] = pw
        rec = self.psql("SELECT value #>> '{}' FROM settings WHERE key = 'recordings.dir'",
                        c.db_name).strip() or "/var/spool/nodus/recordings"  # fmt: skip
        bdir = self.psql("SELECT value #>> '{}' FROM settings WHERE key = 'backup.dir'",
                         c.db_name).strip() or "/var/lib/nodus/backups"  # fmt: skip
        etc = env_file.parent
        (etc / "rsyncd.conf").write_text(rsyncd_conf(c, rec, bdir))
        secret = etc / "rsync.secret"
        secret.write_text(f"nodus:{pw}\n")
        secret.chmod(0o600)
        Path(RSYNCD_UNIT_PATH).write_text(RSYNCD_UNIT)
        self.sh.run(["systemctl", "daemon-reload"], check=False)
        self.sh.run(["systemctl", "enable", "nodus-rsyncd"], check=False)
        self.sh.run(["systemctl", "restart", "nodus-rsyncd"], check=False)
        if not Path(rec).exists():
            Path(rec).mkdir(parents=True)
            shutil.chown(rec, "nodus", "nodus")
            Path(rec).chmod(0o2775)
        if not Path(bdir).exists():
            Path(bdir).mkdir(parents=True)
            shutil.chown(bdir, "nodus", "nodus")
            Path(bdir).chmod(0o700)
        return rec

    def basebackup(self, keep_old: bool = False) -> None:
        """Остановить PostgreSQL, убрать данные (или сохранить рядом) и взять копию у соседа."""
        c = self.c
        pw = self.env.get("NODUS_REPLICATOR_PASSWORD", "")
        if pg_state(c.peer_address, c.pg_port, c.db_name, pw) != "primary":
            raise HaError("сосед не отвечает или не является главным: копировать не с чего")
        self.drop_peer_slot(pw)
        self.sh.run(["pg_ctlcluster", c.pg_version, c.pg_cluster, "stop"], check=False)
        data = Path(c.data_dir)
        if keep_old:  # прежняя база рядом: из неё можно достать звонки, принятые при разрыве связи
            old = data.with_name(f"{data.name}.old-{time.strftime('%Y%m%d-%H%M%S')}")
            data.rename(old)
            data.mkdir(mode=0o700)
            shutil.chown(data, "postgres", "postgres")
        for p in data.iterdir():
            shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
        passfile = Path("/var/lib/postgresql/.pgpass-nodus")
        passfile.write_text(f"{c.peer_address}:{c.pg_port}:*:replicator:{pw}\n")
        passfile.chmod(0o600)
        shutil.chown(passfile, "postgres", "postgres")
        try:
            self.sh.run(
                ["env", f"PGPASSFILE={passfile}", "pg_basebackup", "-h", c.peer_address, "-p",
                 str(c.pg_port), "-U", "replicator", "-D", c.data_dir, "-X", "stream", "-R",
                 "-C", "-S", SLOT, "-w"], user="postgres")  # fmt: skip
        finally:
            passfile.unlink(missing_ok=True)
        Path(c.data_dir).chmod(0o700)
        self.write_standby_conf(pw)
        self.pg("start")

    def drop_peer_slot(self, pw: str, create: bool = False) -> None:
        """Убрать неиспользуемый слот репликации на соседе; при create=True создать заново."""
        c = self.c
        try:
            with psycopg.connect(host=c.peer_address, port=c.pg_port, dbname=c.db_name,
                                 user="replicator", password=pw, connect_timeout=5,
                                 autocommit=True) as conn:  # fmt: skip
                conn.execute("SELECT pg_drop_replication_slot(slot_name) FROM pg_replication_slots"
                             " WHERE slot_name = %s AND NOT active", (SLOT,))  # fmt: skip
                if create:
                    conn.execute("SELECT pg_create_physical_replication_slot(%s, true) WHERE NOT "
                                 "EXISTS (SELECT 1 FROM pg_replication_slots WHERE slot_name = %s)",
                                 (SLOT, SLOT))  # fmt: skip
        except psycopg.Error as e:
            raise HaError(f"не удалось подготовить слот репликации на соседе: {e}") from e

    def write_standby_conf(self, pw: str) -> None:
        """Куда подключаться резервному узлу. Пароль пишется явно: из копии (-R) он не попадает."""
        c = self.c
        auto = Path(c.data_dir) / "postgresql.auto.conf"
        keep = [x for x in auto.read_text().splitlines()
                if not x.startswith(("primary_conninfo", "primary_slot_name"))]  # fmt: skip
        keep += [f"primary_conninfo = 'host={c.peer_address} port={c.pg_port} user=replicator "
                 f"password={pw} application_name={c.node_name}'", f"primary_slot_name = '{SLOT}'"]  # fmt: skip
        auto.write_text("\n".join(keep) + "\n")
        (Path(c.data_dir) / "standby.signal").touch()
        for f in (auto, Path(c.data_dir) / "standby.signal"):
            shutil.chown(f, "postgres", "postgres")
        auto.chmod(0o600)

    def _mark_standby(self) -> None:
        """После планового переключения: при перезагрузке этот узел не должен стартовать главным
        (иначе два главных). Резервным он становится по standby.signal; полное подключение — follow."""
        try:
            self.write_standby_conf(self.env.get("NODUS_REPLICATOR_PASSWORD", ""))
        except OSError as e:
            print(f"nodus-ha: не удалось пометить узел резервным: {e}", file=sys.stderr)

    def boot_check(self) -> str:
        """До запуска PostgreSQL при загрузке: если сосед уже главный, этот узел стартует резервным.

        Иначе перезапущенный главный поднимается главным, успевает записать журнал и после
        этого его базу приходится заменять полной копией (rejoin). Если сосед не отвечает или
        сам не главный, ничего не меняется (холодный старт пары разбирает nodus-ha при событиях
        keepalived)."""
        c = self.c
        pw = self.env.get("NODUS_REPLICATOR_PASSWORD", "")
        if (Path(c.data_dir) / "standby.signal").exists():
            return "узел уже резервный"
        peer = None
        for i in range(4):  # сеть могла только подняться
            peer = self.peer_state()
            if peer is not None:
                break
            if i < 3:
                self.sleep(2)
        if peer != "primary":
            msg = f"сосед: {peer or 'нет связи'}; запуск без изменений"
            self.log(f"загрузка: {msg}")
            return msg
        try:
            self.check_follow()
        except HaError as e:
            if "присоединиться без копии нельзя" in str(e):
                msg = f"запуск без изменений: {e}"
                self.log(f"загрузка: {msg}")
                return msg  # базы разошлись: пусть защита от двух главных решит, нужен rejoin
            self.log(f"загрузка: история линий не проверена: {e}")
        try:
            self.drop_peer_slot(pw, create=True)
        except HaError as e:
            self.log(f"загрузка: слот репликации на соседе не подготовлен: {e}")
        running = self.local_state() == "primary"
        if running:  # PostgreSQL успел стартовать главным: останавливаем до пометки
            self.log("загрузка: PostgreSQL уже запущен главным, перезапускаю резервным")
            self.pg("stop")
        self.write_standby_conf(pw)
        if running:
            self.pg("start")
        msg = "сосед уже главный: узел запускается резервным"
        self.log(f"загрузка: {msg}")
        return msg

    def local_control(self) -> dict:
        c = self.c
        out = self.sh.run(["env", "LC_ALL=C", f"/usr/lib/postgresql/{c.pg_version}/bin/pg_controldata",
                           c.data_dir], user="postgres")  # fmt: skip
        return parse_controldata(out)

    def peer_history(self) -> tuple[int, dict[int, int]]:
        """Линия времени главного и её история: по протоколу репликации (файлы соседа недоступны)."""
        c = self.c
        pw = self.env.get("NODUS_REPLICATOR_PASSWORD", "")
        try:
            with psycopg.connect(host=c.peer_address, port=c.pg_port, dbname=c.db_name,
                                 user="replicator", password=pw, connect_timeout=5,
                                 replication="true", autocommit=True) as conn:  # fmt: skip
                res = conn.pgconn.exec_(b"IDENTIFY_SYSTEM")
                tli = int(res.get_value(0, 1))
                hist: dict[int, int] = {}
                if tli > 1:
                    res = conn.pgconn.exec_(f"TIMELINE_HISTORY {tli}".encode())
                    hist = parse_history(res.get_value(0, 1).decode())
                return tli, hist
        except (psycopg.Error, ValueError, AttributeError) as e:
            raise HaError(f"не удалось получить историю линий времени главного: {e}") from e

    def check_follow(self) -> None:
        """Перед follow: убедиться, что база этого узла — продолжение базы главного."""
        tli, hist = self.peer_history()
        why = follow_verdict(self.local_control(), tli, hist)
        if why:
            raise HaError(
                f"присоединиться без копии нельзя: {why}. Нужна полная копия (rejoin --yes-wipe)"
            )
        self.log(
            f"проверка линий времени: база этого узла продолжает базу главного (линия главного {tli}), присоединение безопасно"
        )  # noqa: E501

    def follow(self) -> None:
        """Прежний главный после штатного переключения: стать резервным без полной копии."""
        c = self.c
        pw = self.env.get("NODUS_REPLICATOR_PASSWORD", "")
        if pg_state(c.peer_address, c.pg_port, c.db_name, pw) != "primary":
            raise HaError("сосед не является главным: подключаться не к кому")
        self.check_follow()
        self.drop_peer_slot(pw, create=True)
        self.sh.run(["pg_ctlcluster", c.pg_version, c.pg_cluster, "stop"], check=False)
        self.write_standby_conf(pw)
        self.sh.run(["pg_ctlcluster", c.pg_version, c.pg_cluster, "start"])

    # арбитры, состояние, самоостановка
    def watch_ok(self) -> bool | None:
        """Контрольные адреса: True — отвечает хоть один; False — ни один; None — не заданы/нет ping."""
        ws = self.c.watch_list
        if not ws:
            return None
        try:
            return any(self.sh.ok(["ping", "-c", "1", "-W", "1", w]) for w in ws)
        except HaError:
            return None

    def vip_held(self) -> bool:
        out = self.sh.run(["ip", "-o", "addr", "show", "dev", self.c.interface], check=False)
        return f"{self.c.vip}/" in out

    def _state(self) -> dict:
        try:
            return json.loads(Path(self.state_path).read_text())
        except (OSError, ValueError):
            return {}

    def _save_state(self, st: dict) -> None:
        f = Path(self.state_path)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(st))

    def fence(self, why: str, local: str, peer: str | None) -> None:
        """Проигравший при двух главных: остановить службы и keepalived (узел надо пересоздать).
        Запись о причине — до остановки keepalived: проверка работает его дочерним процессом."""
        self.log(
            f"узел остановлен защитой от двух главных: причина {why}, узел {local}, сосед {peer}"
        )
        st = self._state()
        st["fenced"] = why
        self._save_state(st)
        self.alert("check", why, local, peer)
        self.stop_services()
        if why == SPLIT:
            # вторая работающая база без служб никому не нужна и опасна (после перезагрузки старый
            # главный поднимается главным): останавливаем и её; вернуть узел в резерв — rejoin
            try:
                self.pg("stop")
            except HaError:
                pass
        self.sh.run(["systemctl", "stop", "keepalived"], check=False)

    # события keepalived
    @staticmethod
    def uptime() -> float:
        try:
            return float(Path("/proc/uptime").read_text().split()[0])
        except (OSError, ValueError, IndexError):
            return 1e9  # неизвестно: считаем, что сервер работает давно

    @staticmethod
    def log(text: str) -> None:
        """Запись в журнал системы (journalctl -t nodus-ha): по ней разбирают, почему узел решил так."""
        print(f"nodus-ha: {text}", file=sys.stderr)
        try:
            syslog.openlog("nodus-ha")
            syslog.syslog(syslog.LOG_INFO, text)
        except OSError:
            pass

    def mark_handover(self) -> bool:
        """Главный перед штатной остановкой оставляет метку в базе (комментарий к базе данных):
        она реплицируется, и резервный не ждёт `promote_wait`, а сразу берёт работу.
        Ошибки не мешают остановке."""
        if self.local_state() != "primary":
            return False
        try:
            self.psql("COMMENT ON DATABASE :\"d\" IS :'c'", self.c.db_name, d=self.c.db_name,
                      c=f"{HANDOVER_TAG} {self.c.node_name} {int(self.now())}")  # fmt: skip
        except HaError as e:
            self.log(f"метка штатной остановки не записана: {e}")
            return False
        self.log("метка штатной остановки главного записана")
        return True

    def clear_handover(self) -> None:
        try:
            self.psql('COMMENT ON DATABASE :"d" IS NULL', self.c.db_name, d=self.c.db_name)
        except HaError:
            pass

    def peer_handed_over(self) -> bool:
        """Сосед штатно останавливается: свежая метка с его именем в нашей (реплицированной) базе."""
        try:
            out = self.psql("SELECT shobj_description(oid, 'pg_database') FROM pg_database "
                            "WHERE datname = :'d'", self.c.db_name, d=self.c.db_name).strip()  # fmt: skip
        except HaError:
            return False
        parts = out.split()
        if len(parts) != 3 or parts[0] != HANDOVER_TAG or parts[1] == self.c.node_name:
            return False
        try:
            age = self.now() - int(parts[2])
        except ValueError:
            return False
        return -5 <= age <= HANDOVER_TTL

    def on_event(self, event: str) -> str:
        local = self.local_state()
        if event == "master" and local == "down" and self.uptime() < BOOT_GRACE:
            # keepalived стартует раньше базы: при одновременной загрузке пары объявлять узел
            # неисправным рано — PostgreSQL ещё ждёт nodus-ha-boot. Ждём базу в пределах окна загрузки
            self.log(f"база ещё не отвечает, узел загружен {int(self.uptime())} с назад: жду базу")
            end = self.now() + (BOOT_GRACE - self.uptime())
            while self.now() < end and local == "down":
                self.sleep(3)
                local = self.local_state()
        peer = self.peer_state()
        action = decide(event, local, peer)
        self.log(f"событие {event}: этот узел {local}, сосед {peer} → {action}")
        if action == PROMOTE and event == "master" and self.uptime() < BOOT_GRACE:
            # оба узла включили вместе: сосед просто не успел загрузиться. Ждём его, чтобы не создать
            # вторую ветку базы; если он поднимется главным — уступим, если резервным или его нет
            # всё окно — повысимся
            self.log(f"узел загружен {int(self.uptime())} с назад: жду соседа до {BOOT_GRACE} с")
            end = self.now() + (BOOT_GRACE - self.uptime())
            while self.now() < end and action == PROMOTE:
                self.sleep(3)
                peer = self.peer_state()
                local = self.local_state()
                action = decide(event, local, peer)
        waited = False
        if action == YIELD and self.c.promote_wait:
            waited = True
            # при плановом переключении сосед ещё мгновение остаётся главным: ждём, не остановится ли он
            end = self.now() + self.c.promote_wait
            while self.now() < end and action == YIELD:
                self.sleep(2)
                peer = self.peer_state()
                action = decide(event, local, peer)
        if action == PROMOTE and self.c.promote_wait and not waited:
            # главный мог моргнуть: несколько проверок подряд, что он правда пропал.
            # Штатная остановка (метка в базе) ожидания не требует
            end = self.now() + self.c.promote_wait
            while self.now() < end and action == PROMOTE:
                if self.peer_handed_over():
                    self.log("сосед штатно остановлен (метка в базе): ожидание пропущено")
                    break
                self.sleep(1)
                peer = self.peer_state()
                action = decide(event, local, peer)
        self.log(f"решение: {action}")
        if action == PROMOTE:
            self.promote()
            self.clear_handover()
            self.start_services()
            # версия Asterisk, подготовленная на резервном: теперь она работает, ждёт подтверждения
            self.sh.run([sys.executable, "-m", "nodus.ast_switch", "promoted"], check=False)
        elif action == START:
            self.start_services()
        elif action == YIELD:
            # сосед уже главный (узел просто загрузился раньше него): адрес отдаём, но keepalived
            # оставляем в резерве, иначе пара осталась бы без VRRP до ручного запуска
            self.stop_services()
            self.sh.run(["systemctl", "restart", "keepalived"], check=False)
        elif action in (SPLIT, FAULT):
            self.stop_services()
            self.sh.run(["systemctl", "stop", "keepalived"], check=False)  # адрес не удерживать
        else:
            self.stop_services()
        if action in (PROMOTE, START):
            self.record_roles()
            st = self._state()
            st.pop("fenced", None)
            self._save_state(st)
        self.alert(event, action, local, peer)
        return action

    def record_roles(self) -> None:
        c = self.c
        # заглушки «peer-<адрес>», созданные при подключении, не должны дублировать реальные узлы
        self.psql("DELETE FROM nodes WHERE address = :'a' AND name <> :'n'", c.db_name,
                  a=c.self_address, n=c.node_name)  # fmt: skip
        peer = self.psql("SELECT name FROM nodes WHERE address = :'a' "
                         "ORDER BY (name LIKE 'peer-%') ASC, id DESC LIMIT 1", c.db_name,
                         a=c.peer_address).strip()  # fmt: skip
        peer = peer or f"peer-{c.peer_address}"
        self.psql("DELETE FROM nodes WHERE address = :'a' AND name <> :'n'", c.db_name,
                  a=c.peer_address, n=peer)  # fmt: skip
        for name, addr, role in ((c.node_name, c.self_address, "active"),
                                 (peer, c.peer_address, "standby")):  # fmt: skip
            self.psql(
                "INSERT INTO nodes (name, address, role) VALUES (:'n', :'a', :'r') "
                "ON CONFLICT (name) DO UPDATE SET address = EXCLUDED.address, role = EXCLUDED.role, "
                "updated_at = now()", c.db_name, n=name, a=addr, r=role)  # fmt: skip

    ALERTS = {
        YIELD: "Сосед уже главный; общий адрес отдан, этот узел нужно вернуть резервным.",
        SPLIT: "Оба узла считают себя главными. Службы на этом узле остановлены; нужно решение администратора.",
        FAULT: "PostgreSQL не отвечает: узел не может быть главным.",
        "split_peer": "Сосед тоже считает себя главным (во время разрыва связи он принял звонки). Адрес у этого узла; сосед остановит службы сам. Его базу нужно заменить копией: nodus-ha make-standby на соседе.",
        PROMOTE: "Автопереключение: этот узел стал главным и принял звонки (сосед не отвечал или выполнено плановое переключение).",
        "watch": "Не отвечают контрольные адреса (шлюз или NAS). На работу АТС это не влияет.",
    }

    def alert(self, event: str, action: str, local: str, peer: str | None) -> None:
        if action not in self.ALERTS:
            return
        msg = self.ALERTS[action]
        code = f"ha_{action}"
        if event == "check":  # проверка идёт каждые 3 с: сообщать не чаще раза в час
            st = self._state()
            sent = st.setdefault("alerted", {})
            if self.now() - sent.get(code, -1e9) < 3600:
                return
            sent[code] = self.now()
            try:
                self._save_state(st)
            except OSError:
                pass
        try:
            if action == PROMOTE:  # прежние повышения (этого и другого узла) уже не актуальны
                self.psql("UPDATE events SET resolved_at = now() WHERE code = :'c' "
                          "AND resolved_at IS NULL", self.c.db_name, c=code)  # fmt: skip
            self.psql(
                "INSERT INTO events (at, last_at, level, source, code, title, details, node, "
                "dedupe_key, count) SELECT now(), now(), :'l', 'ha', :'c', :'m', "
                "jsonb_build_object('event', :'e', 'local', :'lo', 'peer', :'p'), :'n', :'k', 1 "
                "ON CONFLICT (code, dedupe_key) WHERE resolved_at IS NULL "
                "DO UPDATE SET count = events.count + 1, last_at = now()",
                self.c.db_name,
                c=code,
                l="warning" if action in ("watch", PROMOTE) else "error",
                m=(
                    f"{msg} (событие {event}; узел {self.c.node_name} {self.c.self_address}: {local}, "
                    f"сосед {self.c.peer_address}: {peer})"
                ),
                e=event,
                lo=str(local),
                p=str(peer),
                n=self.c.node_name,
                k=self.c.node_name
                if action == PROMOTE
                else "",  # повышение каждого узла — своё событие
            )
        except HaError:
            pass  # резервная база только для чтения: сообщение останется в журнале systemd
        print(f"nodus-ha: {code}: {msg}", file=sys.stderr)

    def check(self) -> bool:
        """Проверка для keepalived (раз в 3 с). Исправность узла, самоостановка при изоляции,
        обнаружение двух главных, обновление файла состояния для экрана."""
        local = self.local_state()
        ok = self._check(local)
        try:
            self.write_status(local)
        except (OSError, HaError):
            pass  # состояние для экрана не должно ломать проверку
        self.maybe_peer_tick()
        return ok

    def _check(self, local: str) -> bool:
        if local == "down":
            return False
        if local == "standby":
            st = self._state()
            if st.pop("fenced", None):  # узел вернули в резерв: метка «остановлен» устарела
                try:
                    self._save_state(st)
                except OSError:
                    pass
            self.maybe_sweep()
            return True
        peer = self.peer_state()
        if self.watch_ok() is False:  # только уведомление, на роли не влияет
            self.alert("check", "watch", local, peer)
        # два главных после восстановления связи: службы остаются у того, у кого общий адрес
        if peer == "primary":
            if self.vip_held():
                self.alert("check", "split_peer", local, peer)
                if not all(self._active(x) for x in SERVICES):
                    # адрес у нас, а служб нет (запуск при загрузке сорвался): поднять их
                    try:
                        self.start_services()
                    except HaError:
                        pass
                return all(self._active(x) for x in SERVICES)
            self.fence(SPLIT, local, peer)
            return False
        return all(self._active(s) for s in SERVICES)

    def maybe_peer_tick(self) -> None:
        """Раз в 10 с: канал управления соседом (ключ, ограничения, опрос) — в отдельном процессе."""
        st = self._state()
        if self.now() - st.get("peer_at", 0) < 10:
            return
        st["peer_at"] = self.now()
        try:
            self._save_state(st)
            subprocess.Popen([sys.executable, "-m", "nodus.peer_channel", "tick"],  # noqa: S603
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
        except OSError:
            pass

    def maybe_sweep(self) -> None:
        """Раз в час на резервном: убрать файлы записей, удалённые главным по сроку хранения."""
        st = self._state()
        if self.now() - st.get("sweep_at", 0) < 3600:
            return
        st["sweep_at"] = self.now()
        try:
            self._save_state(st)
            subprocess.Popen([sys.executable, "-m", "nodus.ha", "sweep"],  # noqa: S603
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # fmt: skip
        except OSError:
            pass

    def collect(self, local: str) -> dict:
        c = self.c
        out: dict = {"at": int(time.time()), "node": c.node_name, "address": c.self_address,
                     "peer_address": c.peer_address, "vip": c.vip, "local": local,
                     "peer": self.peer_state(), "vip_held": False, "replication": [], "watch": self.watch_ok(),
                     "fenced": self._state().get("fenced"),
                     "receiver": None}  # fmt: skip
        try:
            out["vip_held"] = self.vip_held()
            if local == "primary":
                # главный должен держать службы: если нет, станция не принимает звонки
                out["services"] = {x: self._active(x) for x in SERVICES}
                rows = self.psql(
                    "SELECT coalesce(json_agg(r), '[]') FROM (SELECT application_name, "
                    "client_addr::text AS client_addr, state, sync_state, "
                    "extract(epoch FROM replay_lag) AS replay_lag_s, "
                    "pg_wal_lsn_diff(sent_lsn, replay_lsn) AS lag_bytes "
                    "FROM pg_stat_replication) r")  # fmt: skip
                out["replication"] = json.loads(rows or "[]")
            elif local == "standby":
                row = self.psql("SELECT row_to_json(r) FROM (SELECT status, sender_host, "
                                "extract(epoch FROM now() - last_msg_receipt_time) AS since_msg_s "
                                "FROM pg_stat_wal_receiver) r").strip()  # fmt: skip
                out["receiver"] = json.loads(row) if row else None
        except (HaError, ValueError):
            pass
        return out

    def write_status(self, local: str, path: str | None = None) -> None:
        f = Path(path or STATUS_PATH)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.parent.chmod(0o755)  # портал работает не от root и должен дойти до status.json
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.collect(local), ensure_ascii=False))
        tmp.chmod(0o644)
        tmp.replace(f)

    def _active(self, s: str) -> bool:
        try:
            self.sh.run(["systemctl", "is-active", "--quiet", s])
            return True
        except HaError:
            return False

    def switchover(self, timeout: int = 60) -> None:
        """Плановое переключение: запускать на главном узле. Затем на этом узле: nodus-ha follow."""
        c = self.c
        if self.local_state() != "primary":
            raise HaError("плановое переключение запускают на главном узле")
        if self.peer_state() != "standby":
            raise HaError("сосед не отвечает или не резервный: переключать некуда")
        self.log("плановое переключение: начало, останавливаю службы")
        self.stop_services()
        self.psql("CHECKPOINT")
        lsn = self.psql("SELECT pg_current_wal_lsn()").strip()
        probe = "SELECT COALESCE(pg_wal_lsn_diff(:'l', replay_lsn), -1) FROM pg_stat_replication LIMIT 1"
        end = time.time() + timeout
        while time.time() < end:
            lag = self.psql(probe, l=lsn).strip()
            if lag and float(lag) <= 0:
                break
            time.sleep(1)
        else:
            self.log("плановое переключение отменено: сосед не получил все изменения")
            self.start_services()
            raise HaError("резервный узел не успел получить все изменения; службы запущены обратно")
        # сначала база, потом адрес: к моменту, когда сосед получит адрес, он уже не увидит здесь
        # главного и сам станет главным (иначе он «отдаст адрес» и не повысится)
        self.log("плановое переключение: сосед догнал, останавливаю PostgreSQL")
        self.mark_handover()
        self.pg("stop")
        self._mark_standby()
        self.sh.run(["systemctl", "stop", "keepalived"], check=False)
        self.log("плановое переключение: keepalived остановлен, адрес отдан соседу")
        print(f"Узел {c.node_name} остановлен как главный. Через несколько секунд сосед станет "
              "главным; затем на этом узле выполните: nodus-ha follow")  # fmt: skip


RSYNC_PORT = 8730
RSYNCD_UNIT_PATH = "/etc/systemd/system/nodus-rsyncd.service"
RSYNCD_UNIT = """[Unit]
Description=NodusPBX: приём записей разговоров со второго узла (rsync)
After=network.target

[Service]
ExecStart=/usr/bin/rsync --daemon --no-detach --config=/etc/nodus/rsyncd.conf
Restart=on-failure

[Install]
WantedBy=multi-user.target
"""


def rsyncd_conf(c: HaConfig, rec_dir: str, backup_dir: str = "/var/lib/nodus/backups") -> str:
    """Конфигурация rsync-демона: один модуль, доступ только соседу и только по паролю."""
    return (
        f"port = {RSYNC_PORT}\nuse chroot = no\nmax connections = 4\n"
        f"address = {c.self_address}\n\n"
        f"[recordings]\npath = {rec_dir}\nuid = nodus\ngid = nodus\nread only = no\n"
        f"hosts allow = {c.peer_address}\nhosts deny = *\nauth users = nodus\n"
        "secrets file = /etc/nodus/rsync.secret\n\n"
        f"[backups]\npath = {backup_dir}\nuid = nodus\ngid = nodus\nread only = no\n"
        f"hosts allow = {c.peer_address}\nhosts deny = *\nauth users = nodus\n"
        "secrets file = /etc/nodus/rsync.secret\n"
    )


def keepalived_conf(c: HaConfig, tpl: str) -> str:
    out = tpl
    for k, v in {"STATE": "BACKUP", "IFACE": c.interface, "VRID": c.vrrp_id, "PRIO": c.priority,
                 "PASS": c.auth_pass, "VIP": c.vip, "PREFIX": c.vip_prefix, "SELF": c.self_address,
                 "PEER": c.peer_address}.items():  # fmt: skip
        out = out.replace(f"@{k}@", str(v))
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="nodus-ha")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in (
        "notify",
        "check",
        "status",
        "switchover",
        "follow",
        "prepare",
        "keepalived-conf",
        "sweep",
        "boot-check",
        "handover",
    ):
        sp = sub.add_parser(name)
        if name == "notify":
            sp.add_argument("event", choices=["master", "backup", "fault"])
        if name == "handover":
            sp.add_argument("--if-shutting-down", action="store_true",
                            help="только при выключении или перезагрузке сервера")  # fmt: skip
    for name in ("rejoin", "make-standby"):
        sp = sub.add_parser(name)
        sp.add_argument(
            "--yes-wipe", action="store_true", help="подтверждение: данные узла будут стёрты"
        )
    sp = sub.add_parser("init")
    for a in ("node-name", "self-address", "peer-address", "vip", "interface"):
        sp.add_argument(f"--{a}", required=True)
    sp.add_argument("--vip-prefix", type=int, default=24)
    sp.add_argument("--priority", type=int, default=100)
    sp.add_argument("--vrrp-id", type=int, default=51)
    sp.add_argument("--auth-pass")
    sp.add_argument(
        "--watch",
        default="",
        help="контрольные адреса через запятую (шлюз, NAS): только уведомление",
    )
    sp.add_argument("--promote-wait", type=int, default=10)
    a = p.parse_args(argv)
    try:
        if a.cmd == "init":
            from nodus import vip_apply

            vip_state = vip_apply.read_state()
            if (vip_state.get("active")
                    or (vip_state.get("change") or {}).get("state") == "pending"):
                raise HaError("Сначала выключите одиночный общий IP и подтвердите изменение")
            c = HaConfig(a.node_name, a.self_address, a.peer_address, a.vip, a.interface,
                         a.vip_prefix, a.vrrp_id, a.priority,
                         a.auth_pass or secrets.token_hex(4), watch=a.watch,
                         promote_wait=a.promote_wait)  # fmt: skip
            check_config(c)
            Path(CONF_PATH).write_text(c.dump())
            Path(CONF_PATH).chmod(0o640)
            shutil.chown(CONF_PATH, "root", "nodus")
            print(f"Записано {CONF_PATH}. Тот же общий адрес и номер VRRP нужны на втором узле;"
                  f" пароль VRRP (auth_pass): {c.auth_pass}")  # fmt: skip
            return 0
        if not Path(CONF_PATH).exists():
            if a.cmd == "status":
                print(f"Пара узлов не настроена (нет {CONF_PATH}): станция работает одна.")
                return 0
            raise HaError(f"пара узлов не настроена (нет {CONF_PATH}); настройка — в портале, "
                          "«Узлы»")  # fmt: skip
        n = Node(HaConfig.load())
        if a.cmd == "notify":
            print(n.on_event(a.event))
        elif a.cmd == "check":
            return 0 if n.check() else 1
        elif a.cmd == "handover":
            # вызывается при выключении сервера; остановку не задерживает
            if not a.if_shutting_down or n.sh.run(["systemctl", "is-system-running"],
                                                   check=False).strip() == "stopping":  # fmt: skip
                n.mark_handover()
        elif a.cmd == "boot-check":
            try:
                print(n.boot_check())
            except OSError as e:
                print(f"nodus-ha: boot-check: {e}", file=sys.stderr)  # загрузку не задерживаем
        elif a.cmd == "sweep":
            from sqlalchemy.orm import Session

            from nodus import recsync
            from nodus.db import make_engine

            os.environ.update({k: v for k, v in n.env.items() if k.startswith("NODUS_")})
            with Session(make_engine()) as db:
                from nodus import backup_service as bs

                print(f"удалено файлов: {recsync.sweep(db)}, старых копий: {bs.prune(db)}")
        elif a.cmd == "prepare":
            restart = n.prepare_postgres()
            if restart:
                n.pg("restart")
            n.disable_autostart()
            try:
                print(f"Приём записей от соседа: {n.setup_rsync()}")
            except HaError as e:
                print(f"ВНИМАНИЕ: приём записей не настроен: {e}")
            print("PostgreSQL настроен для репликации" + (", перезапущен" if restart else ""))
        elif a.cmd == "make-standby" or a.cmd == "rejoin":
            if not a.yes_wipe:
                raise HaError(
                    "данные этого узла будут стёрты и заменены копией с соседа; добавьте --yes-wipe"
                )
            n.stop_services()
            n.sh.run(["systemctl", "stop", "keepalived"], check=False)
            n.prepare_postgres()
            n.basebackup(keep_old=True)  # прежняя база остаётся рядом (main.old-<время>)
            print(
                "Копия получена, узел резервный. Запустите keepalived: systemctl start keepalived"
            )
        elif a.cmd == "follow":
            n.prepare_postgres()
            n.follow()
            print("Узел следует за новым главным. Запустите keepalived: systemctl start keepalived")
        elif a.cmd == "switchover":
            n.switchover()
        elif a.cmd == "keepalived-conf":
            tpl = Path(
                os.environ.get("NODUS_HA_TPL", "/opt/nodus/app/deploy/ha/keepalived.conf.tpl")
            )
            print(keepalived_conf(n.c, tpl.read_text()), end="")
        elif a.cmd == "status":
            print(f"узел {n.c.node_name}: PostgreSQL {n.local_state()}; сосед {n.c.peer_address}: "
                  f"{n.peer_state() or 'нет связи'}")  # fmt: skip
    except HaError as e:
        print(f"ОШИБКА: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
