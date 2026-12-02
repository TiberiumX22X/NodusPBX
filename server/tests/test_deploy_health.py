"""Exercise deployment readiness checks against real isolated HTTP/TLS servers.

Also runnable with python3 test_deploy_health.py /path/to/deploy/lib.sh.
No application DB, configuration, or service is modified.
"""

import contextlib
import http.server
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

LIB = Path(__file__).resolve().parents[2] / "deploy/lib.sh"


class HealthHandler(http.server.BaseHTTPRequestHandler):
    status = 200

    def do_GET(self):  # noqa: N802
        self.send_response(self.status if self.path in ("/api/health", "/health") else 404)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *args):
        pass


@unittest.skipUnless(shutil.which("bash") and shutil.which("curl") and shutil.which("openssl"),
                     "Bash, curl and openssl required")
class DeploymentHealthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="nodus-health-test-")
        self.addCleanup(self.tmp.cleanup)
        self.etc = Path(self.tmp.name)
        (self.etc / "tls").mkdir()

    @contextlib.contextmanager
    def server(self, tls=False, status=200):
        handler = type("Handler", (HealthHandler,), {"status": status})
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        if tls:
            cert, key = self.etc / "test.pem", self.etc / "test.key"
            subprocess.run([shutil.which("openssl"), "req", "-x509", "-newkey", "rsa:2048", "-nodes",  # noqa: S603
                            "-keyout", str(key), "-out", str(cert), "-days", "1",
                            "-subj", "/CN=untrusted-local-test"], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(cert, key)
            srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        thread = threading.Thread(target=srv.serve_forever, daemon=True)
        thread.start()
        try:
            yield srv.server_port
        finally:
            srv.shutdown()
            srv.server_close()
            thread.join()

    def run_probe(self, port, script='portal_healthy "$ETC"', host="0.0.0.0"):  # noqa: S104
        env = {**os.environ, "ETC": str(self.etc), "NODUS_HOST": host,
               "NODUS_PORT": str(port), "LIB": str(LIB),
               "http_proxy": "http://127.0.0.1:1", "https_proxy": "http://127.0.0.1:1",
               "ALL_PROXY": "http://127.0.0.1:1", "no_proxy": ""}
        return subprocess.run([shutil.which("bash"), "-euc", '. "$LIB"; ' + script], env=env,  # noqa: S603
                              capture_output=True, text=True, timeout=15)

    def test_http_with_wildcard_bind_and_bad_proxy(self):
        with self.server() as port:
            result = self.run_probe(port)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_https_accepts_selfsigned_station_certificate(self):
        (self.etc / "tls/uvicorn.env").write_text(
            'NODUS_SSL_ARGS="--ssl-keyfile /test.key --ssl-certfile /test.pem"\n')
        with self.server(tls=True) as port:
            result = self.run_probe(port)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_recovery_reloads_tls_mode_in_same_shell(self):
        with self.server() as http_port, self.server(tls=True) as tls_port:
            script = f'''portal_healthy "$ETC"
printf '%s\n' 'NODUS_SSL_ARGS=--ssl-certfile /test.pem' > "$ETC/tls/uvicorn.env"
NODUS_PORT={tls_port}; portal_healthy "$ETC"
printf '%s\n' 'NODUS_SSL_ARGS=' > "$ETC/tls/uvicorn.env"
NODUS_PORT={http_port}; portal_healthy "$ETC"'''
            result = self.run_probe(http_port, script)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_unhealthy_portal_is_not_accepted(self):
        with self.server(status=503) as port:
            self.assertNotEqual(self.run_probe(port).returncode, 0)

    def test_explicit_ipv6_bind_is_bracketed(self):
        result = self.run_probe(8000, 'portal_health_url "$ETC"', host="::1")
        self.assertEqual(result.stdout, "http://[::1]:8000/api/health")

    def test_materialized_port_overrides_legacy_port(self):
        with self.server() as port:
            (self.etc / "tls/uvicorn.env").write_text(f"NODUS_PORT={port}\nNODUS_SSL_ARGS=\n")
            self.assertEqual(self.run_probe(1).returncode, 0)

    def test_portal_tls_and_phone_http_checked_independently(self):
        prefix = self.etc / "prefix"
        (prefix / "app/deploy").mkdir(parents=True)
        (prefix / "app/deploy/nodus-provision.service").touch()
        script = f'web_services_healthy "$ETC" "{prefix}"'
        with self.server(tls=True) as portal, self.server() as phone:
            (self.etc / "tls/uvicorn.env").write_text(
                f"NODUS_PORT={portal}\nNODUS_SSL_ARGS=--ssl-certfile /test.pem\n")
            (self.etc / "provision.env").write_text(f"NODUS_PROVISION_PORT={phone}\n")
            self.assertEqual(self.run_probe(1, script).returncode, 0)
            (self.etc / "provision.env").write_text("NODUS_PROVISION_PORT=1\n")
            self.assertNotEqual(self.run_probe(1, script).returncode, 0)
            (self.etc / "provision.env").unlink()
            self.assertNotEqual(self.run_probe(1, script).returncode, 0)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        LIB = Path(sys.argv.pop(1))
    unittest.main()
