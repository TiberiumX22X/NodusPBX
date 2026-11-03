# ruff: noqa: S603, S607
import hashlib
import io
import json
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from nodus import asterisk_versions as av
from tests.helpers import login_admin, make_user

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "deploy" / "ast-build.sh"


@pytest.fixture()
def dirs(tmp_path, monkeypatch):
    opt, st, req = tmp_path / "opt", tmp_path / "state", tmp_path / "req"
    for d in (opt, st, req / "files"):
        d.mkdir(parents=True)
    monkeypatch.setenv("NODUS_AST_OPT", str(opt))
    monkeypatch.setenv("NODUS_APPLY_DIR", str(req))
    monkeypatch.setenv("NODUS_APPLY_STATE", str(st / "status.json"))
    return opt, st, req


def fake_version(opt, ver, current=False):
    exe = opt / ver / "sbin" / "asterisk"
    exe.parent.mkdir(parents=True)
    exe.write_text("#!/bin/sh\n")
    if current:
        (opt / "current").symlink_to(opt / ver)


def test_check_version_rules():
    assert av.check_version("22.10.1") == "22.10.1"
    for bad in ("", "21.1.1", "22.10", "22.10.1; rm", "22.10.1\n", "../22.1.1"):
        with pytest.raises(av.VersionError) as e:
            av.check_version(bad)
        assert e.value.status == 422
    with pytest.raises(av.VersionError) as e:
        av.check_version("22.9.0")
    assert e.value.status == 409 and "заблокирована" in e.value.message


def test_catalog_shipped_with_blocklist():
    cat = av.catalog()
    assert "22.9.0" in cat["blocked"] and "22.10.1" in cat["known"]


def test_installed_listing_current_and_report(dirs):
    opt, st, _ = dirs
    fake_version(opt, "22.5.2", current=True)
    fake_version(opt, "22.10.1")
    (opt / "junk").mkdir()
    (st / "asterisk-22.10.1.json").write_text(
        json.dumps(
            {
                "built_at": "2026-10-12T10:00:00+0500",
                "ok": True,
                "checks": [{"name": "Запуск", "ok": True, "detail": ""}],
            }
        )
    )
    items = {i["version"]: i for i in av.installed()}
    assert set(items) == {"22.5.2", "22.10.1"}
    assert items["22.5.2"]["current"] and not items["22.10.1"]["current"]
    assert items["22.10.1"]["ok"] is True and items["22.10.1"]["checks"][0]["name"] == "Запуск"


def test_drop_refuses_current_and_unknown(dirs):
    opt, _, _ = dirs
    fake_version(opt, "22.5.2", current=True)
    fake_version(opt, "22.10.1")
    for v, code in (("22.5.2", 409), ("22.1.1", 404), ("x", 422)):
        with pytest.raises(av.VersionError) as e:
            av.request_drop(v)
        assert e.value.status == code
    av.request_drop("22.10.1")
    assert json.loads((dirs[2] / "request").read_text()) == {"action": "ast-drop", "ver": "22.10.1"}


@pytest.fixture()
def admin(client, fake_clock):
    _, secret = make_user(client.engine, "boss", role="administrator", totp=True)
    login_admin(client, fake_clock, "boss", secret)
    return client


def test_api_build_download_and_busy(admin, dirs):
    r = admin.post("/api/maintenance/asterisk/versions/build", json={"version": "22.9.0"})
    assert r.status_code == 409
    r = admin.post("/api/maintenance/asterisk/versions/build", json={"version": "22.10.1"})
    assert r.status_code == 202
    body = r.json()  # ответ описывает этот запрос, а не итог прошлого задания
    assert body["action"] == "ast-build" and "22.9.0" not in str(body["message"])
    assert json.loads((dirs[2] / "request").read_text()) == {
        "action": "ast-build",
        "ver": "22.10.1",
        "src": "download",
    }
    (dirs[2] / "request").unlink()
    (dirs[1] / "asterisk.json").write_text(json.dumps({"state": "running", "version": "22.10.1"}))
    r = admin.post("/api/maintenance/asterisk/versions/build", json={"version": "22.10.2"})
    assert r.status_code == 409 and "уже идёт" in r.json()["detail"]
    ov = admin.get("/api/maintenance/asterisk/versions").json()
    assert ov["job"]["state"] == "running" and ov["helper"] is True and ov["known"]


def test_api_upload_checks_sha(admin, dirs):
    body = b"fake-archive"
    good = hashlib.sha256(body).hexdigest()
    url = "/api/maintenance/asterisk/versions/archive"
    r = admin.put(f"{url}?version=22.10.1&sha256={'0' * 64}", content=body)
    assert r.status_code == 422 and "не совпала" in r.json()["detail"]
    assert not (dirs[2] / "files" / "asterisk.tar.gz").exists()
    r = admin.put(f"{url}?version=22.9.0&sha256={good}", content=body)
    assert r.status_code == 409
    r = admin.put(f"{url}?version=22.10.1&sha256={good.upper()}", content=body)
    assert r.status_code == 202
    assert json.loads((dirs[2] / "request").read_text()) == {
        "action": "ast-build",
        "ver": "22.10.1",
        "src": "upload",
        "sha": good,
    }
    assert (dirs[2] / "files" / "asterisk.tar.gz").read_bytes() == body


def test_api_requires_permission(client):
    assert client.get("/api/maintenance/asterisk/versions").status_code == 401


# ---- ast-build.sh на заглушках: вся цепочка без настоящей сборки --------------------------


def put(path: Path, body: str, mode=0o755):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(mode)


def source_tar(ver, files=None, top=None):
    top = top or f"asterisk-{ver}"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:

        def add(name, text, mode=0o755):
            data = text.encode()
            info = tarfile.TarInfo(f"{top}/{name}")
            info.size, info.mode = len(data), mode
            t.addfile(info, io.BytesIO(data))

        add("configure", '#!/bin/sh\necho "$@" > conf.args\ncp Makefile.in Makefile\n')
        add(
            "Makefile.in",
            (
                "all:\n\ttrue\nmenuselect.makeopts:\n\ttrue\n"
                "install:\n"
                "\tmkdir -p $(DESTDIR)/opt/asterisk/VER/sbin $(DESTDIR)/opt/asterisk/VER/lib/asterisk/modules\n"
                "\tcp fake-asterisk.sh $(DESTDIR)/opt/asterisk/VER/sbin/asterisk\n"
                "\tchmod 755 $(DESTDIR)/opt/asterisk/VER/sbin/asterisk\n"
                "\tfor m in res_pjsip res_odbc res_config_odbc res_agi res_ari app_queue app_confbridge res_srtp; do"
                " : > $(DESTDIR)/opt/asterisk/VER/lib/asterisk/modules/$$m.so; done\n"
            )
            .replace("VER", ver)
            .replace("/opt/asterisk", "$(OPTDIR)"),
        )
        # заглушка Asterisk: версия, «полная загрузка» и остановка для пробного запуска предпроверки
        add(
            "fake-asterisk.sh",
            (
                "#!/bin/sh\nconf=; cmd=; fg=\n"
                'while [ $# -gt 0 ]; do case "$1" in\n'
                "  -V) echo Asterisk VER; exit 0;; -C) conf=$2; shift;; -rx) cmd=$2; shift;; -f) fg=1;;\n"
                'esac; shift; done\nd=$(dirname "$conf")\n'
                'case "$cmd" in *waitfullybooted*) echo Asterisk has fully booted.; exit 0;;\n'
                "  *'core stop'*) : > \"$d/stop\"; exit 0;; esac\n"
                '[ -n "$fg" ] && while [ ! -e "$d/stop" ]; do sleep 0.2; done\nexit 0\n'
            ).replace("VER", ver),
        )
        for n, t_ in (files or {}).items():
            add(n, t_)
    return buf.getvalue()


@pytest.fixture()
def bench(tmp_path):
    class B:
        pass

    b = B()
    b.opt, b.work, b.st = tmp_path / "opt", tmp_path / "work", tmp_path / "state"
    b.req = tmp_path / "req"
    bin_ = tmp_path / "bin"
    for d in (b.st, b.req / "files", b.opt):
        d.mkdir(parents=True)
    put(bin_ / "runuser", '#!/bin/sh\nshift 3\nexec "$@"\n')  # runuser -u user -- cmd
    put(bin_ / "useradd", "#!/bin/sh\nexit 0\n")
    put(bin_ / "ionice", '#!/bin/sh\nshift 2\nexec "$@"\n')
    b.downloads = tmp_path / "dl"
    b.downloads.mkdir()
    put(
        bin_ / "curl",
        '#!/bin/sh\nwhile [ $# -gt 0 ]; do case "$1" in -o) out=$2; shift 2;;'
        " -*) shift;; *) url=$1; shift;; esac; done\n"
        f'cp "{b.downloads}/$(basename "$url")" "$out"\n',
    )
    b.env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "NODUS_AST_NO_APT": "1",
             "NODUS_AST_WORK": str(b.work), "NODUS_AST_OPT": str(b.opt),
             "NODUS_HELPER_STATE": str(b.st), "NODUS_HELPER_REQ_DIR": str(b.req),
             "NODUS_AST_USER": "root", "NODUS_AST_MINFREE_MB": "1",
             "NODUS_AST_EXTERNALS": str(tmp_path / "none")}  # fmt: skip

    def run(ver, src, sha="-"):
        r = subprocess.run(
            ["bash", str(BUILD), ver, src, sha],
            env=b.env,
            capture_output=True,
            text=True,
            check=False,
        )
        job = json.loads((b.st / "asterisk.json").read_text())
        return r.returncode, job

    b.run = run
    return b


def stage_upload(b, data):
    (b.req / "files" / "asterisk.tar.gz").write_bytes(data)
    return hashlib.sha256(data).hexdigest()


@pytest.mark.skipif(os.geteuid() != 0, reason="сборочный скрипт требует root")
def test_build_upload_success_end_to_end(bench):
    data = source_tar("22.10.1")
    sha = stage_upload(bench, data)
    bench.env["MAKEFLAGS"] = f"OPTDIR={bench.opt}"
    rc, job = bench.run("22.10.1", "upload", sha)
    log = (bench.st / "asterisk.log").read_text()
    assert rc == 0 and job["state"] == "ok", log
    assert (bench.opt / "22.10.1" / "sbin" / "asterisk").is_file()
    rep = json.loads((bench.st / "asterisk-22.10.1.json").read_text())
    assert rep["ok"] is True and {c["name"] for c in rep["checks"]} >= {"Запуск и версия"}
    assert not (bench.req / "files" / "asterisk.tar.gz").exists()  # загруженный архив убран
    assert not (bench.work / "build" / "asterisk-22.10.1").exists()  # дерево сборки убрано


@pytest.mark.skipif(os.geteuid() != 0, reason="сборочный скрипт требует root")
def test_build_rejects_wrong_sha_blocked_and_bad_archive(bench):
    stage_upload(bench, source_tar("22.10.1"))
    rc, job = bench.run("22.10.1", "upload", "0" * 64)
    assert rc != 0 and job["state"] == "failed" and "sha256" in job["stage"]
    assert not (bench.opt / "22.10.1").exists()
    rc, job = bench.run("22.9.0", "upload", "0" * 64)
    assert rc != 0 and "заблокированных" in job["stage"]
    rc, job = bench.run("22.10.1; id", "upload", "0" * 64)
    assert rc != 0 and "Недопустимый" in job["stage"]
    evil = source_tar("22.10.1", top="evil")
    sha = stage_upload(bench, evil)
    rc, job = bench.run("22.10.1", "upload", sha)
    assert rc != 0 and "не только папка" in job["stage"]
    (bench.req / "files" / "asterisk.tar.gz").write_bytes(b"not a tar")
    rc, job = bench.run("22.10.1", "upload", hashlib.sha256(b"not a tar").hexdigest())
    assert rc != 0 and "не читается" in job["stage"]


@pytest.mark.skipif(os.geteuid() != 0, reason="сборочный скрипт требует root")
def test_build_download_uses_release_sha_file(bench):
    data = source_tar("22.10.1")
    (bench.downloads / "asterisk-22.10.1.tar.gz").write_bytes(data)
    sha = hashlib.sha256(data).hexdigest()
    (bench.downloads / "asterisk-22.10.1.sha256").write_text(f"{sha}  asterisk-22.10.1.tar.gz\n")
    bench.env["MAKEFLAGS"] = f"OPTDIR={bench.opt}"
    rc, job = bench.run("22.10.1", "download")
    assert rc == 0 and job["state"] == "ok", (bench.st / "asterisk.log").read_text()
    # подмена архива при честной сумме в релизе не проходит
    shutil.rmtree(bench.opt / "22.10.1")
    (bench.downloads / "asterisk-22.10.1.tar.gz").write_bytes(data + b"x")
    rc, job = bench.run("22.10.1", "download")
    assert rc != 0 and "sha256" in job["stage"]


# ---- подпись GPG и проверка настроек станции ------------------------------------------------
VERIFY = ROOT / "deploy" / "ast-verify-sig.sh"


@pytest.fixture(scope="module")
def signer(tmp_path_factory):
    """Настоящий ключ GPG во временной папке: подпись архива и отпечаток."""
    if not shutil.which("gpg"):
        pytest.skip("нет gpg")
    home = tmp_path_factory.mktemp("gnupg")
    home.chmod(0o700)

    def gpg(*args, home=home):
        return subprocess.run(["gpg", "--homedir", str(home), "--batch", "--yes", *args],
                              capture_output=True, text=True, check=True)  # fmt: skip

    class S:
        pass

    def make(name):
        h = home / name
        h.mkdir(mode=0o700)
        gpg(
            "--passphrase",
            "",
            "--pinentry-mode",
            "loopback",
            "--quick-gen-key",
            f"{name} <{name}@example.org>",
            "default",
            "default",
            "never",
            home=h,
        )
        out = gpg("--with-colons", "--list-keys", home=h).stdout
        fpr = next(ln.split(":")[9] for ln in out.splitlines() if ln.startswith("fpr"))
        pub = gpg("--armor", "--export", fpr, home=h).stdout
        return h, fpr, pub

    s = S()
    s.make, s.gpg = make, gpg
    s.home = home
    return s


def sign(signer, h, data_path: Path) -> Path:
    sig = data_path.with_suffix(data_path.suffix + ".asc")
    sig.unlink(missing_ok=True)
    signer.gpg("--armor", "--detach-sign", "--output", str(sig), str(data_path), home=h)
    return sig


def verify(tmp_path, pub, fpr, tar, sig):
    key = tmp_path / "key.asc"
    key.write_text(pub)
    return subprocess.run(["bash", str(VERIFY), str(key), fpr, str(tar), str(sig)],
                          capture_output=True, text=True, check=False)  # fmt: skip


def test_gpg_verify_accepts_only_right_key_and_unchanged_archive(signer, tmp_path):
    h, fpr, pub = signer.make("asterisk-dev")
    other_h, other_fpr, _ = signer.make("intruder")
    tar = tmp_path / "a.tar.gz"
    tar.write_bytes(b"archive body")
    sig = sign(signer, h, tar)
    ok = verify(tmp_path, pub, fpr, tar, sig)
    assert ok.returncode == 0 and "верна" in ok.stdout
    spaced = " ".join(fpr[i : i + 4] for i in range(0, 40, 4)).lower()
    assert verify(tmp_path, pub, spaced, tar, sig).returncode == 0  # пробелы и регистр не мешают
    assert verify(tmp_path, pub, other_fpr, tar, sig).returncode == 3  # ключ не тот, что указан
    tar.write_bytes(b"archive body, changed")
    bad = verify(tmp_path, pub, fpr, tar, sig)
    assert bad.returncode == 4 and "неверна" in bad.stdout
    tar.write_bytes(b"archive body")
    forged = sign(signer, other_h, tar)  # подпись чужим ключом под нашим отпечатком не проходит
    assert verify(tmp_path, pub, fpr, tar, forged).returncode == 4
    assert verify(tmp_path, pub, "12345", tar, sig).returncode == 2


def test_api_gpg_key_roundtrip_and_validation(admin, dirs, signer):
    h, fpr, pub = signer.make("api-key")
    url = "/api/maintenance/asterisk/gpg"
    assert admin.put(url, json={"key": "не ключ", "fingerprint": fpr}).status_code == 422
    assert admin.put(url, json={"key": pub, "fingerprint": "abc"}).status_code == 422
    r = admin.put(url, json={"key": pub, "fingerprint": fpr.lower()})
    assert r.status_code == 200 and r.json() == {"configured": True, "fingerprint": fpr}
    assert admin.get("/api/maintenance/asterisk/versions").json()["gpg"]["configured"] is True
    # общий раздел настроек этот ключ не принимает
    assert admin.put("/api/settings/asterisk.gpg_fingerprint", json={"value": "x"}).status_code in (
        404,
        422,
    )
    # загрузка архива без подписи отклонена, с подписью — запрос на сборку и файлы ключа рядом
    body = b"fake-archive"
    sha = hashlib.sha256(body).hexdigest()
    up = f"/api/maintenance/asterisk/versions/archive?version=22.10.1&sha256={sha}"
    r = admin.put(up, content=body)
    assert r.status_code == 409 and ".asc" in r.json()["detail"]
    assert (
        admin.put("/api/maintenance/asterisk/versions/signature", content=b"sig").status_code == 200
    )
    assert admin.put(up, content=body).status_code == 202
    files = dirs[2] / "files"
    assert (files / "asterisk.gpgkey").read_text().startswith("-----BEGIN PGP PUBLIC KEY BLOCK")
    assert (files / "asterisk.gpgfpr").read_text() == fpr
    (dirs[2] / "request").unlink()
    assert admin.delete(url).json()["configured"] is False
    assert (
        admin.post(
            "/api/maintenance/asterisk/versions/build", json={"version": "22.10.1"}
        ).status_code
        == 202
    )
    assert not (files / "asterisk.gpgkey").exists()  # без ключа файлы ключа не лежат


@pytest.mark.skipif(os.geteuid() != 0, reason="сборочный скрипт требует root")
def test_build_requires_valid_signature_when_key_is_set(bench, signer, tmp_path):
    h, fpr, pub = signer.make("build-key")
    data = source_tar("22.10.1")
    sha = stage_upload(bench, data)
    files = bench.req / "files"

    def stage_key(sig_path):
        (files / "asterisk.gpgkey").write_text(pub)
        (files / "asterisk.gpgfpr").write_text(fpr)
        if sig_path is not None:
            shutil.copy(sig_path, files / "asterisk.tar.gz.asc")

    plain = tmp_path / "src.tar.gz"
    plain.write_bytes(data)
    good_sig = tmp_path / "good.asc"
    shutil.copy(sign(signer, h, plain), good_sig)
    bench.env["MAKEFLAGS"] = f"OPTDIR={bench.opt}"
    stage_key(None)  # ключ есть, подписи нет
    rc, job = bench.run("22.10.1", "upload", sha)
    assert rc != 0 and "подпись" in job["stage"].lower() and not (bench.opt / "22.10.1").exists()
    stage_upload(bench, data)
    plain.write_bytes(data + b"x")  # подпись от другого содержимого
    bad_sig = sign(signer, h, plain)
    stage_key(bad_sig)
    rc, job = bench.run("22.10.1", "upload", sha)
    assert rc != 0 and "неверна" in job["stage"] and not (bench.opt / "22.10.1").exists()
    stage_upload(bench, data)
    stage_key(good_sig)
    rc, job = bench.run("22.10.1", "upload", sha)
    assert rc == 0 and job["state"] == "ok", (bench.st / "asterisk.log").read_text()
    assert not (files / "asterisk.gpgkey").exists()  # ключ за собой убирается


def test_conftrial_helpers():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "ast_conftrial", ROOT / "deploy" / "ast_conftrial.py"
    )
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    pj = "[t1]\ntype=transport\nbind=0.0.0.0:5060\n[t2]\nbind = 10.1.1.1:5061\n[ws]\nbind=127.0.0.1\n"
    out = m.rewrite_pjsip(pj, 41000)
    assert "bind=127.0.0.1:41000" in out and "bind = 127.0.0.1:41001" in out
    assert "5060" not in out and "5061" not in out and "[ws]\nbind=127.0.0.1\n" in out
    ini = "[nodus]\nServername = localhost\nDatabase = nodus\nUsername = asterisk_rt\n"
    assert m.database_of(ini) == "nodus"
    assert "Database = ast_trial_7" in m.rewrite_odbc_ini(ini, "ast_trial_7")
    log = (
        "[Oct 21] WARNING[1]: res_config_ldap.c: Unable to load ldap.conf\n"
        '[Oct 21] ERROR[2]: res_odbc.c: SQL Execute error: column "x" does not exist\n'
        "[Oct 21] NOTICE[3]: loader.c: 300 modules loaded\n"
        "[Oct 21] WARNING[4]: res_pjsip.c: Error parsing pjsip.conf line 3\n"
    )
    found = m.find_problems(log)
    assert len(found) == 2 and "SQL Execute" in found[0] and "pjsip.conf" in found[1]
    assert (
        m.run("/nonexistent", "root", etc="/nonexistent")["ok"] is True
    )  # нечем проверять: пропуск
    assert "пропущено" in m.run("/nonexistent", "root", etc="/nonexistent")["detail"]
