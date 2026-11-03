"""Папка программы: у установленной станции пакет лежит в venv, файлы — в /opt/nodus/app."""

from nodus import asterisk_versions, paths, peer_channel


def test_app_root_env_and_cwd(tmp_path, monkeypatch):
    (tmp_path / "deploy").mkdir()
    monkeypatch.delenv("NODUS_APP_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    assert paths.app_root() == tmp_path  # рабочая папка службы
    other = tmp_path / "x"
    other.mkdir()
    monkeypatch.setenv("NODUS_APP_DIR", str(other))
    assert paths.app_root() == other


def test_files_found_from_installed_layout(tmp_path, monkeypatch):
    deploy = tmp_path / "deploy"
    deploy.mkdir()
    (deploy / "asterisk-versions.json").write_text("{}")
    (deploy / "peer-gate.sh").write_text("#!/bin/sh\n")
    monkeypatch.delenv("NODUS_AST_VERSIONS", raising=False)
    monkeypatch.delenv("NODUS_PEER_GATE", raising=False)
    monkeypatch.setenv("NODUS_APP_DIR", str(tmp_path))
    assert asterisk_versions.catalog_path() == deploy / "asterisk-versions.json"
    assert peer_channel.gate_path() == str(deploy / "peer-gate.sh")


def test_app_root_from_server_dir_and_venv(tmp_path, monkeypatch):
    """Служба из app/server находит app; из чужой папки — app рядом с venv (/opt/nodus/venv → app)."""
    app = tmp_path / "opt" / "app"
    (app / "deploy").mkdir(parents=True)
    (app / "server").mkdir()
    monkeypatch.delenv("NODUS_APP_DIR", raising=False)
    monkeypatch.chdir(app / "server")
    assert paths.app_root() == app
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(paths.sys, "prefix", str(tmp_path / "opt" / "venv"))
    monkeypatch.setattr(
        paths, "__file__", str(tmp_path / "lib" / "py" / "site" / "nodus" / "paths.py")
    )
    assert paths.app_root() == app
