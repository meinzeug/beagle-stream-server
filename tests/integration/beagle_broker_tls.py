"""Exercise the native broker transport against a loopback-only TLS manager."""

import base64
import hashlib
import http.server
import json
import os
from pathlib import Path
import secrets
import ssl
import subprocess
import tempfile
import threading
import unittest


ROOT = Path(__file__).resolve().parents[2]
CLIENT = r"""
#include "beagle/BeagleBrokerClient.h"
#include <boost/log/common.hpp>

boost::log::sources::severity_logger<int> info, warning;

int main() {
  beagle::BeagleBrokerClient client(beagle::load_config());
  const bool registered = client.register_with_control_plane("test-guest", 47989);
  bool configured = false;
  client.fetch_config([&](int fps, auto...) { configured = fps == 47; });
  return (registered ? 0 : 1) | (configured ? 0 : 2);
}
"""


class Manager(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self.server.requests.append((self.command, self.path, self.headers.get("X-Beagle-Token")))
        body = json.dumps({"config": {"policy": {"max_fps": 47}}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.do_GET()


class BrokerTransportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        root = Path(work.name)
        cls.binary = root / "broker-probe"
        (root / "probe.cpp").write_text(CLIENT)
        subprocess.run(
            ["g++", "-std=c++20", "-DBOOST_LOG_DYN_LINK", '-DPROJECT_VERSION="test"', "-Isrc",
             root / "probe.cpp", "src/beagle/BeagleBrokerClient.cpp", "src/beagle/beagle_config.cpp",
             "-o", cls.binary, "-lcurl", "-lboost_log", "-lpthread"],
            check=True, cwd=ROOT,
        )
        key, cert = root / "key.pem", root / "cert.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=private-manager", "-addext", "subjectAltName=DNS:private-manager",
             "-keyout", key, "-out", cert],
            check=True, stderr=subprocess.DEVNULL,
        )
        pub = subprocess.check_output(["openssl", "pkey", "-in", key, "-pubout", "-outform", "DER"])
        cls.pin = "sha256//" + base64.b64encode(hashlib.sha256(pub).digest()).decode()
        cls.token = secrets.token_hex(18)
        cls.tls = cls.start_manager()
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        cls.tls.socket = context.wrap_socket(cls.tls.socket, server_side=True)
        cls.plain = cls.start_manager()
        for manager in (cls.tls, cls.plain):
            threading.Thread(target=manager.serve_forever, daemon=True).start()
            cls.addClassCleanup(manager.shutdown)

    @classmethod
    def start_manager(cls):
        handler = http.server.HTTPServer(("127.0.0.1", 0), Manager)
        cls.addClassCleanup(handler.server_close)
        return handler

    def probe(self, pin, *, plain=False, insecure=False):
        manager = self.plain if plain else self.tls
        scheme = "http" if plain else "https"
        manager.requests = []
        result = subprocess.run(
            [self.binary], timeout=10, capture_output=True,
            env={
                "BEAGLE_CONTROL_PLANE": f"{scheme}://127.0.0.1:{manager.server_port}/beagle-api/",
                "BEAGLE_STREAM_TOKEN": self.token,
                "BEAGLE_VM_ID": "297",
                "BEAGLE_MANAGER_PINNED_PUBKEY": pin,
                "BEAGLE_TLS_INSECURE": "1" if insecure else "0",
            },
        )
        self.assertNotIn(self.token.encode(), result.stdout + result.stderr)
        return result.returncode, manager.requests

    def test_self_signed_manager_with_configured_key(self):
        code, requests = self.probe(self.pin)
        self.assertEqual(code, 0)
        self.assertEqual(requests, [
            ("POST", "/beagle-api/api/v1/streams/register", self.token),
            ("GET", "/beagle-api/api/v1/streams/297/config", self.token),
        ])

    def test_untrusted_or_unusable_pin_never_sends_credentials(self):
        for pin, plain, insecure in [
            ("", False, False),
            ("sha256//" + "A" * 43 + "=", False, True),
            ("malformed", False, True),
            (self.pin + ";" + self.pin, False, True),
            (self.pin, True, False),
        ]:
            with self.subTest(plain=plain, insecure=insecure):
                code, requests = self.probe(pin, plain=plain, insecure=insecure)
                self.assertEqual(code, 3)
                self.assertEqual(requests, [])


if __name__ == "__main__":
    unittest.main()

