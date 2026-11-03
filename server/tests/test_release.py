import io
import tarfile

import pytest

from nodus import release as rl


def make_archive(path, files=None, top="NodusPBX", extra=None):
    files = files or {
        "deploy/update.sh": "#!/bin/bash\n",
        "alembic.ini": "[alembic]\n",
        "server/nodus/__init__.py": '"""x"""\n__version__ = "1.2.3"\n',
        "migrations/versions/0030_wizard.py": "x",
        "migrations/versions/0031_next.py": "x",
        "BUILD": "2026-10-05T20:00:00Z\n",
    }
    with tarfile.open(path, "w:gz") as t:
        for n, body in files.items():
            data = body.encode()
            ti = tarfile.TarInfo(f"{top}/{n}")
            ti.size = len(data)
            t.addfile(ti, io.BytesIO(data))
        for ti, data in extra or []:
            t.addfile(ti, io.BytesIO(data) if data is not None else None)
    return path


def test_inspect_reads_version_build_and_head(tmp_path):
    a = make_archive(tmp_path / "a.tar.gz")
    info = rl.inspect(a)
    assert info["version"] == "1.2.3" and info["build"].startswith("2026-10-05")
    assert info["migration"] == "0031" and info["top"] == "NodusPBX"
    assert info["signed_key"] is False


def test_inspect_rejects_foreign_archive(tmp_path):
    a = make_archive(tmp_path / "a.tar.gz", {"readme.txt": "hi"})
    with pytest.raises(rl.ReleaseError, match="не архив NodusPBX"):
        rl.inspect(a)


def test_inspect_rejects_garbage(tmp_path):
    f = tmp_path / "x.tar.gz"
    f.write_bytes(b"not an archive")
    with pytest.raises(rl.ReleaseError):
        rl.inspect(f)


def test_path_traversal_rejected(tmp_path):
    ti = tarfile.TarInfo("NodusPBX/../../evil")
    ti.size = 1
    a = make_archive(tmp_path / "a.tar.gz", extra=[(ti, b"x")])
    with pytest.raises(rl.ReleaseError, match="Недопустимый путь"):
        rl.inspect(a)
    with pytest.raises(rl.ReleaseError):
        rl.safe_extract(a, tmp_path / "out")
    assert not (tmp_path / "evil").exists()


def test_symlink_rejected(tmp_path):
    ti = tarfile.TarInfo("NodusPBX/link")
    ti.type = tarfile.SYMTYPE
    ti.linkname = "/etc/passwd"
    a = make_archive(tmp_path / "a.tar.gz", extra=[(ti, None)])
    with pytest.raises(rl.ReleaseError, match="ссылка"):
        rl.inspect(a)


def test_two_top_folders_rejected(tmp_path):
    ti = tarfile.TarInfo("Other/x")
    ti.size = 1
    a = make_archive(tmp_path / "a.tar.gz", extra=[(ti, b"x")])
    with pytest.raises(rl.ReleaseError, match="одна верхняя"):
        rl.inspect(a)


def test_extract_ok(tmp_path):
    a = make_archive(tmp_path / "a.tar.gz")
    root = rl.safe_extract(a, tmp_path / "out")
    assert (root / "deploy" / "update.sh").is_file()


def test_sign_and_verify(tmp_path):
    a = make_archive(tmp_path / "a.tar.gz")
    rl.keygen(tmp_path / "k", tmp_path / "k.pub")
    rl.sign(tmp_path / "k", a, tmp_path / "a.sig")
    rl.verify(tmp_path / "k.pub", a, tmp_path / "a.sig")
    assert rl.key_configured(tmp_path / "k.pub")
    assert not rl.key_configured(tmp_path / "нет")


def test_tampered_archive_fails(tmp_path):
    a = make_archive(tmp_path / "a.tar.gz")
    rl.keygen(tmp_path / "k", tmp_path / "k.pub")
    rl.sign(tmp_path / "k", a, tmp_path / "a.sig")
    b = make_archive(tmp_path / "b.tar.gz", {"alembic.ini": "x", "deploy/update.sh": "evil"})
    with pytest.raises(rl.ReleaseError, match="Подпись не совпала"):
        rl.verify(tmp_path / "k.pub", b, tmp_path / "a.sig")


def test_wrong_key_fails(tmp_path):
    a = make_archive(tmp_path / "a.tar.gz")
    rl.keygen(tmp_path / "k", tmp_path / "k.pub")
    rl.keygen(tmp_path / "k2", tmp_path / "k2.pub")
    rl.sign(tmp_path / "k", a, tmp_path / "a.sig")
    with pytest.raises(rl.ReleaseError):
        rl.verify(tmp_path / "k2.pub", a, tmp_path / "a.sig")


def test_cli_roundtrip(tmp_path, capsys):
    a = make_archive(tmp_path / "a.tar.gz")
    assert rl.main(["keygen", str(tmp_path / "k"), str(tmp_path / "k.pub")]) == 0
    assert rl.main(["sign", str(tmp_path / "k"), str(a), str(tmp_path / "s")]) == 0
    assert rl.main(["verify", str(tmp_path / "k.pub"), str(a), str(tmp_path / "s")]) == 0
    (tmp_path / "s").write_text("AAAA")
    assert rl.main(["verify", str(tmp_path / "k.pub"), str(a), str(tmp_path / "s")]) == 1
