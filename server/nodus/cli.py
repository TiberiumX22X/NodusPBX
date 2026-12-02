"""Служебные команды: первый администратор, разблокировка, сброс второго фактора.

Запуск: python -m nodus.cli <команда>. Пароль читается из переменной NODUS_NEW_PASSWORD
или запрашивается без вывода на экран.
"""

import argparse
import getpass
import os
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session as DbSession

from nodus import auth_service as svc
from nodus.audit import write_audit
from nodus.db import make_engine
from nodus.models import Role, User, UserTotp
from nodus.security import hash_password


def _password() -> str:
    pw = os.environ.get("NODUS_NEW_PASSWORD") or getpass.getpass("Пароль: ")
    if not pw:
        sys.exit("Пустой пароль")
    return pw


def create_admin(db: DbSession, login: str, password: str) -> User:
    svc.check_password_policy(db, password, login)
    role_id = db.scalar(select(Role.id).where(Role.name == "administrator"))
    user = User(login=login, role_id=role_id, password_hash=hash_password(password),
                must_change_password=True)  # fmt: skip
    db.add(user)
    db.flush()
    write_audit(db, "admin_created_cli", object_type="user", object_id=user.id,
                details={"login": login})  # fmt: skip
    db.commit()
    return user


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="nodus.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("create-admin").add_argument("login")
    sub.add_parser("unlock").add_argument("login")
    sub.add_parser("reset-totp").add_argument("login")
    sub.add_parser("password-recovery", help="одноразовый код восстановления на 15 минут").add_argument("login")
    agi = sub.add_parser("agi-server", help="служба AGI для Asterisk (слушает 127.0.0.1)")
    agi.add_argument("--port", type=int, default=None)
    bk = sub.add_parser("backup", help="сделать резервную копию сейчас; печатает путь к архиву")
    bk.add_argument("--kind", choices=["manual", "auto"], default="manual")
    vf = sub.add_parser("backup-verify", help="проверить архив резервной копии")
    vf.add_argument("path")
    for nm, hp in (
        ("station-save", "запомнить узлы, сеть и ID станции (перед восстановлением)"),
        ("station-load", "вернуть узлы, сеть и ID станции (после восстановления)"),
    ):
        sub.add_parser(nm, help=hp).add_argument("path")
    sub.add_parser(
        "tls-sync",
        help="записать сертификат из базы в /etc/nodus/tls (от root; при запуске службы)",
    )
    te = sub.add_parser(
        "tls-enable", help="включить или выключить HTTPS портала (служебная, из помощника)"
    )
    te.add_argument("state", choices=["on", "off"])
    sub.add_parser("provision-sync", help="записать порт HTTP-автонастройки из базы")
    sub.add_parser("web-fw-migrate", help="перенести подтверждённые правила портов").add_argument("backup")
    sub.add_parser("setup-code", help="ключ установки для мастера первоначальной настройки")
    sub.add_parser("allow-http", help="вход по http (cookie без Secure), только для стенда")
    args = p.parse_args(argv)
    if args.cmd == "agi-server":
        from nodus.agi_server import run

        run(args.port)
        return 0
    with DbSession(make_engine()) as db:
        if args.cmd == "password-recovery":
            from nodus import password_recovery as recovery

            user = svc.find_user(db, args.login)
            if user is None:
                sys.exit("Нет такой учётной записи")
            try:
                result = recovery.issue(db, user.id)
            except recovery.RecoveryError as e:
                sys.exit(str(e))
            db.commit()
            print(f"Логин: {result['login']}\nКод: {result['code']}\nДействует до: {result['expires_at']}")
            return 0
        if args.cmd == "create-admin":
            try:
                u = create_admin(db, args.login, _password())
            except svc.PolicyError as e:
                sys.exit(str(e))
            print(f"Администратор {u.login} создан; пароль придётся сменить при входе")
            return 0
        if args.cmd == "backup":
            from nodus import backup_service as bs

            try:
                print(bs.create(db, args.kind))
            except bs.BackupError as e:
                sys.exit(f"Копия не сделана: {e}")
            return 0
        if args.cmd == "backup-verify":
            from pathlib import Path

            from nodus import backup_service as bs

            try:
                m = bs.verify(Path(args.path))
            except bs.BackupError as e:
                sys.exit(f"Копия не годится: {e}")
            print(
                f"Копия в порядке: версия {m['version']}, миграция {m['migration']}, {m['created_at']}"
            )
            return 0
        if args.cmd == "web-fw-migrate":
            from pathlib import Path

            from nodus import web_ports

            web_ports.migrate_firewall(db, Path(args.backup))
            env_dir = Path(os.environ.get("NODUS_ENV_FILE", "/etc/nodus/nodus.env")).parent
            (env_dir / "web-ports.ready").touch(mode=0o600)
            return 0
        if args.cmd == "provision-sync":
            from pathlib import Path

            from nodus import web_ports

            env_file = Path(os.environ.get("NODUS_ENV_FILE", "/etc/nodus/nodus.env"))
            ready = env_file.parent / "web-ports.ready"
            if not ready.exists():
                web_ports.migrate_firewall(db, env_file.parent / "web-ports-backup")
                ready.touch(mode=0o600)
            web_ports.materialize_provisioning(db, env_file.parent / "provision.env")
            return 0
        if args.cmd in ("tls-sync", "tls-enable"):
            from nodus import tls_service

            if args.cmd == "tls-enable":
                try:
                    old = tls_service.set_enabled(db, args.state == "on")
                except tls_service.TlsError as e:
                    sys.exit(str(e))
                db.commit()
                print("on" if old else "off")
            tls_service.materialize(db)
            return 0
        if args.cmd in ("station-save", "station-load"):
            from pathlib import Path

            from nodus import station

            (station.save if args.cmd == "station-save" else station.load)(db, Path(args.path))
            return 0
        if args.cmd == "setup-code":
            from nodus import wizard_service

            code = wizard_service.new_code(db)
            if code is None:
                sys.exit("Мастер уже пройден или администратор создан")
            print(code)
            return 0
        if args.cmd == "allow-http":
            from nodus.models import Setting

            row = db.scalar(select(Setting).where(Setting.key == "auth.cookie_secure"))
            row.value = False
            write_audit(db, "cli_allow_http", object_type="setting", object_id=row.key)
            db.commit()
            print("Вход по http разрешён. На рабочей станции включите https и верните настройку.")
            return 0
        user = svc.find_user(db, args.login)
        if user is None:
            sys.exit("Нет такого пользователя")
        if args.cmd == "unlock":
            svc.register_success(user)
        else:
            db.query(UserTotp).filter(UserTotp.user_id == user.id).delete()
            svc.revoke_sessions(db, user.id)
        write_audit(db, f"cli_{args.cmd.replace('-', '_')}", object_type="user", object_id=user.id)
        db.commit()
        print("Готово")
    return 0


if __name__ == "__main__":
    sys.exit(main())
