"""Contract tests with a local TLS server. No external domains are contacted."""
import hashlib
import json
import secrets
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import HTTPSHandler, ProxyHandler, build_opener

from publisher import zernio


class Storage(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def capture(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.calls.append((self.command, self.path, self.headers, body))

    def do_POST(self):
        self.capture()
        self.send_response(self.server.post_status)
        self.send_header("Location", "https://storage.example.test/unexpected")
        self.end_headers()
        self.wfile.write(json.dumps(self.server.payload).encode())

    def do_PUT(self):
        self.capture()
        self.send_response(self.server.put_status)
        self.send_header("Location", "https://storage.example.test/unexpected")
        self.end_headers()


class ZernioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as directory:
            cert, key = Path(directory) / "cert.pem", Path(directory) / "key.pem"
            subprocess.run([
                "openssl", "req", "-x509", "-nodes", "-newkey", "rsa:2048", "-days", "1",
                "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                "-keyout", str(key), "-out", str(cert),
            ], check=True, capture_output=True)
            server_ssl = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            server_ssl.load_cert_chain(cert, key)
            client_ssl = ssl.create_default_context(cafile=str(cert))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Storage)
        cls.server.socket = server_ssl.wrap_socket(cls.server.socket, server_side=True)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.addClassCleanup(cls.server.server_close)
        cls.addClassCleanup(cls.server.shutdown)

        class LoopbackOnly(HTTPSHandler):
            def https_open(self, req):
                req.host = f"127.0.0.1:{cls.server.server_port}"
                return super().https_open(req)

        def local_opener(*handlers):
            return build_opener(ProxyHandler({}), LoopbackOnly(context=client_ssl), *handlers)

        cls.enterClassContext(patch.object(zernio, "build_opener", local_opener))
        cls.media = zernio.synthetic_mp4()
        cls.enterClassContext(patch.object(zernio, "synthetic_mp4", return_value=cls.media))

    def setUp(self):
        self.api_key = secrets.token_urlsafe(32)
        self.server.calls = []
        self.server.post_status = 200
        self.server.put_status = 204
        self.host = "storage.example.test"
        self.server.payload = {"uploadUrl": f"https://{self.host}/object?sig=temporary",
                               "publicUrl": "https://cdn.example.test/object", "expiresIn": 3600}

    def test_https_upload_exact_bytes_and_no_key_forwarded(self):
        result = zernio.probe(self.api_key, self.host)
        post, put = self.server.calls
        self.assertEqual(post[:2], ("POST", "/api/v1/media/presign"))
        self.assertEqual(post[2]["Host"], "zernio.com")
        self.assertEqual(post[2]["Authorization"], "Bearer " + self.api_key)
        self.assertEqual(json.loads(post[3]), {"filename": zernio.FILENAME,
                                              "contentType": "video/mp4", "size": len(self.media)})
        self.assertEqual(put[:2], ("PUT", "/object?sig=temporary"))
        self.assertEqual(put[2]["Host"], self.host)
        self.assertNotIn("Authorization", put[2])
        self.assertEqual(put[2]["Content-Type"], "video/mp4")
        self.assertEqual(put[3], self.media)
        self.assertEqual(result, {"sha256": hashlib.sha256(put[3]).hexdigest(), "size": len(put[3])})

    def test_invalid_destinations_never_receive_media(self):
        for url in ["http://storage.example.test/a?s=x", "https://storage.example.test.evil/a?s=x",
                    "https://x@storage.example.test/a?s=x", "https://127.0.0.1/a?s=x",
                    "https://storage.example.test/a", None]:
            with self.subTest(url=url):
                self.server.payload["uploadUrl"] = url
                with self.assertRaises(zernio.ProbeError):
                    zernio.probe(self.api_key, self.host)
        self.assertTrue(all(call[0] == "POST" for call in self.server.calls))

    def test_refusals_do_not_redirect_retry_or_leak(self):
        for post, put in [(302, 200), (402, 200), (429, 200), (200, 307), (200, 500)]:
            with self.subTest(post=post, put=put):
                self.server.calls.clear()
                self.server.post_status, self.server.put_status = post, put
                with self.assertRaises(zernio.ProbeError) as raised:
                    zernio.probe(self.api_key, self.host)
                self.assertEqual(len(self.server.calls), 1 if post != 200 else 2)
                self.assertNotIn(self.api_key, str(raised.exception))
                self.assertNotIn("temporary", str(raised.exception))

    def test_missing_key_and_expiry(self):
        with self.assertRaises(zernio.ProbeError):
            zernio.probe("", self.host)
        self.assertFalse(self.server.calls)
        self.server.payload["expiresIn"] = 0
        with self.assertRaises(zernio.ProbeError):
            zernio.probe(self.api_key, self.host)
        self.assertEqual(len(self.server.calls), 1)
