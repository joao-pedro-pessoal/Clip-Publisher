import base64
import hashlib
import json
import secrets
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

from publisher.dashboard import dashboard
from publisher.queue import Queue
from publisher.zernio import synthetic_mp4


class DashboardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mp4 = synthetic_mp4()
        cls.sha = hashlib.sha256(cls.mp4).hexdigest()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        inbox = root / "inbox"
        inbox.mkdir()
        self.queue = Queue(root / "queue.sqlite3", inbox)
        self.video = inbox / "review.mp4"
        self.video.write_bytes(self.mp4)
        self.meta = inbox / "review.json"
        self.meta.write_text(json.dumps({"dot": {"title": "Cores", "caption": "Sintético"}}))
        password = secrets.token_urlsafe(24)
        self.auth = "Basic " + base64.b64encode(f"review:{password}".encode()).decode()
        self.server = dashboard(self.queue, password, port=0)
        self.origin = "http://127.0.0.1:" + str(self.server.server_port)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02},
                         daemon=True).start()

    def request(self, path, status, data=None, **headers):
        conn = HTTPConnection(*self.server.server_address, timeout=5)
        defaults = {"Authorization": self.auth, "Origin": self.origin,
                    "Content-Type": "application/json"}
        try:
            conn.request("GET" if data is None else "POST", path,
                         None if data is None else json.dumps(data), defaults | headers)
            response = conn.getresponse()
            self.assertEqual(response.status, status)
            self.assertIn("no-store", response.headers["Cache-Control"])
            return response.read()
        finally:
            conn.close()

    def test_dashboard_and_video_require_auth(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        for path in ["/", "/api/queue", "/video/" + self.sha, "/app.js"]:
            self.request(path, 401, Authorization="")
        self.request("/api/review", 401, {}, Authorization="wrong")
        self.request("/api/review", 403, {}, Origin="https://other.example.test")
        self.request("/api/queue", 403, Host="other.example.test")
        self.assertIn(b"Clip Publisher", self.request("/", 200))
        self.request("/../.publisher/queue.sqlite3", 404)
        self.request("/video/../review.mp4", 404)
        self.request("/api/review", 400, {"action": "approve"})

    def test_video_ranges_and_replacement(self):
        self.request("/api/queue", 200)
        url = "/video/" + self.sha
        self.assertEqual(self.request(url, 200), self.mp4)
        self.assertEqual(self.request(url, 206, Range="bytes=2-10"), self.mp4[2:11])
        self.assertEqual(self.request(url, 206, Range="bytes=-16"), self.mp4[-16:])
        self.assertEqual(self.request(url, 206, Range="bytes=32-"), self.mp4[32:])
        self.request(url, 416, Range="bytes=100000000-")
        self.request(url, 416, Range="bytes=4-1")
        self.video.write_bytes(b"changed")
        self.request(url, 409)
        self.video.unlink()
        self.video.symlink_to(self.meta)
        self.request(url, 404)

    def test_no_direct_schedule_publish_or_stale_approval(self):
        clip, = json.loads(self.request("/api/queue", 200))
        data = {"sha256": self.sha, "revision": clip["deliveries"][0]["revision"],
                "platform": "tiktok", "action": "review"}
        for action in ("publish", "approve", "schedule"):
            self.request("/api/review", 409, dict(data, action=action))
        reviewed, = json.loads(self.request("/api/review", 200, data))
        self.assertEqual(reviewed["deliveries"][0]["state"], "em_revisao")
        data.update(revision=reviewed["deliveries"][0]["revision"], action="approve")
        self.meta.write_text(json.dumps({"dot": {"title": "Alterado", "caption": "Sintético"}}))
        self.request("/api/review", 409, data)
        self.assertEqual(self.queue.items()[0]["deliveries"][0]["state"], "pendente")
