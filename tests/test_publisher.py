import concurrent.futures
import hashlib
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from publisher.queue import Conflict, LISBON, Queue
from publisher.zernio import synthetic_mp4


def lisbon(iso):
    return datetime.fromisoformat(iso).replace(tzinfo=LISBON)


MORNING = lisbon("2026-03-28T09:00")
COPY = {"title": "Cores", "caption": "Um teste", "hashtags": ["Teste", "#teste", "#CDKCLIPS"]}


class QueueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mp4 = synthetic_mp4()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.inbox = self.root / "inbox"
        self.inbox.mkdir()
        self.queue = Queue(self.root / "queue.sqlite3", self.inbox)
        self.video = self.inbox / "a.MP4"
        self.video.write_bytes(self.mp4)
        self.sha = hashlib.sha256(self.mp4).hexdigest()
        self.sidecar = self.inbox / "a.json"

    def prepare(self):
        self.sidecar.write_text(json.dumps({"dot": COPY, "source": "synthetic"}))
        self.queue.scan()

    def delivery(self, platform="tiktok", sha=None):
        return next(d for c in self.queue.items() if c["sha256"] == (sha or self.sha)
                    for d in c["deliveries"] if d["platform"] == platform)

    def act(self, action, platform="tiktok", sha=None, now=MORNING):
        d = self.delivery(platform, sha)
        self.queue.change(sha or self.sha, platform, d["revision"], action, now=now)
        return self.delivery(platform, sha)

    def test_hash_metadata_and_persistence(self):
        (self.inbox / "copy.mp4").write_bytes(self.mp4)
        (self.inbox / "ignored.mp4").symlink_to(self.video)
        self.prepare()
        self.act("review")
        self.queue = Queue(self.queue.database, self.inbox)
        self.queue.scan()
        clip, = self.queue.items()
        self.assertEqual(clip["sha256"], self.sha)
        self.assertEqual(clip["name"], "a.MP4")
        self.assertEqual(clip["metadata"]["source"], "synthetic")
        self.assertEqual(clip["media"]["video_codec"], "h264")
        self.assertEqual(clip["dot"]["hashtags"], ["#Teste", "#cdkclips"])
        self.assertEqual(self.delivery()["state"], "em_revisao")
        self.assertEqual(self.delivery()["account"], "@clipes.cdk")
        self.assertEqual(self.delivery("instagram")["account"], "@clipes_cdk")

    def test_poll_detects_arrival_and_replacement_without_rehashing_on_idle(self):
        self.video.unlink()
        self.queue.scan()
        self.video.write_bytes(self.mp4)
        self.queue.scan(if_changed=True)
        with patch("publisher.inbox.digest", side_effect=AssertionError):
            self.queue.scan(if_changed=True)
        self.assertEqual(self.delivery()["state"], "pendente")
        self.prepare()
        self.act("review")
        self.act("approve")
        self.video.write_bytes(self.mp4 + b"\0\0\0\x08free")
        self.queue.scan(if_changed=True)
        self.assertEqual(self.delivery()["state"], "erro")
        self.assertEqual(self.queue.items()[1]["deliveries"][0]["state"], "pendente")

    def test_dot_handoff_and_untrusted_state(self):
        self.video.with_suffix(".MP4.json").write_text(json.dumps({
            "state": "publicado", "approved": True, "account": "other", "title": "context"
        }))
        self.queue.scan()
        self.assertEqual(self.delivery()["state"], "pendente")
        with self.assertRaises(Conflict):
            self.act("review")
        reply = self.video.with_suffix(".dot.json")
        reply.write_text(json.dumps(dict(COPY, sha256="wrong")))
        self.queue.scan()
        self.assertEqual(self.delivery()["state"], "erro")
        reply.write_text(json.dumps(dict(COPY, sha256=self.sha, hashtags=[])))
        self.queue.scan()
        self.assertEqual(self.queue.items()[0]["dot"]["hashtags"], ["#cdkclips"])
        self.assertEqual(self.act("review")["state"], "em_revisao")

    def test_invalid_inputs_and_recovery(self):
        for value in ("{", "[]", '{"dot":{"title":"empty"}}', '{"a":NaN}'):
            self.sidecar.write_text(value)
            self.queue.scan()
            self.assertEqual(self.delivery()["state"], "erro")
        self.sidecar.unlink()
        self.sidecar.symlink_to(self.video)
        self.queue.scan()
        self.assertEqual(self.delivery()["state"], "erro")
        self.sidecar.unlink()
        self.prepare()
        self.assertEqual(self.delivery()["state"], "pendente")
        self.video.write_bytes(b"not video")
        self.queue.scan()
        self.assertEqual(len(self.queue.items()), 2)
        self.assertTrue(all(c["issue"] for c in self.queue.items()))

    def test_approval_is_explicit_scoped_and_invalidated_by_changes(self):
        self.prepare()
        for action in ("approve", "schedule", "publish"):
            with self.assertRaises(Conflict):
                self.act(action)
        self.act("review")
        with self.assertRaises(Conflict):
            self.act("schedule")
        approval = self.act("approve")
        self.assertEqual(approval["state"], "aprovado")
        self.assertIsNotNone(approval["approved_at"])
        self.assertEqual(self.act("schedule")["state"], "agendado")
        self.assertEqual(self.delivery("instagram")["state"], "pendente")
        self.sidecar.write_text(json.dumps({"dot": dict(COPY, caption="Nova legenda")}))
        self.queue.scan()
        self.assertEqual(self.delivery()["state"], "pendente")
        self.assertIsNone(self.delivery()["slot"])
        self.assertIsNone(self.delivery()["approved_at"])
        self.act("review")
        with self.assertRaises(Conflict):
            self.queue.change(self.sha, "tiktok", approval["revision"], "schedule", now=MORNING)
        self.video.unlink()
        self.queue.scan()
        self.assertEqual(self.delivery()["state"], "erro")

    def test_four_shared_slots_then_next_local_day_across_dst(self):
        # Distinct, valid MP4s using different ISO BMFF free-space boxes.
        for n in range(4):
            (self.inbox / f"{n}.mp4").write_bytes(self.mp4 + b"\0\0\0\x09free" + bytes([n]))
            (self.inbox / f"{n}.json").write_text(json.dumps({"dot": COPY}))
        self.prepare()
        slots = []
        for clip in self.queue.items():
            sha = clip["sha256"]
            for platform in ("tiktok", "instagram"):
                self.act("review", platform, sha)
                self.act("approve", platform, sha)
                slot = self.act("schedule", platform, sha)["slot"]
                if platform == "tiktok":
                    slots.append(slot)
                else:
                    self.assertEqual(slot, slots[-1])
        self.assertEqual(slots, [f"2026-03-28T{hour}:00:00+00:00" for hour in (10, 13, 17, 21)]
                         + ["2026-03-29T10:00:00+01:00"])

    def test_expired_review_and_autumn_dst(self):
        self.prepare()
        review = self.act("review", now=lisbon("2026-10-24T20:59"))
        self.assertEqual(review["slot"], "2026-10-24T21:00:00+01:00")
        late = lisbon("2026-10-24T21:00")
        with self.assertRaises(Conflict):
            self.act("approve", now=late)
        self.act("reset", now=late)
        self.assertEqual(self.act("review", now=late)["slot"], "2026-10-25T10:00:00+00:00")

    def test_concurrent_reviewers_cannot_double_book(self):
        self.prepare()
        revision = self.delivery()["revision"]

        def review():
            try:
                self.queue.change(self.sha, "tiktok", revision, "review", now=MORNING)
                return True
            except Conflict:
                return False

        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = [pool.submit(review) for _ in range(2)]
        self.assertEqual(sum(f.result() for f in results), 1)

    def test_publication_requires_a_receipt_and_uncertain_uploads_stay_blocked(self):
        self.prepare()
        receipt = "https://www.tiktok.com/@clipes.cdk/video/123"
        with self.assertRaises(Conflict):
            self.queue.record_result(self.sha, "tiktok", self.delivery()["revision"], public_url=receipt)
        self.act("review")
        self.act("approve")
        scheduled = self.act("schedule")
        with self.assertRaises(Conflict):
            self.queue.record_result(self.sha, "tiktok", scheduled["revision"],
                                     public_url="https://example.test/receipt")
        self.queue.record_result(self.sha, "tiktok", scheduled["revision"], uncertain=True)
        for action in ("review", "reset", "schedule"):
            with self.assertRaises(Conflict):
                self.act(action)
        self.sidecar.write_text(json.dumps({"dot": dict(COPY, title="Novo")}))
        self.queue.scan()
        error = self.delivery()
        self.assertEqual(error["state"], "erro")
        self.assertEqual(error["approved_copy"]["title"], COPY["title"])
        self.queue.record_result(self.sha, "tiktok", error["revision"], public_url=receipt)
        self.video.unlink()
        self.queue.scan()
        self.assertEqual(self.delivery()["state"], "publicado")
        self.assertEqual(self.delivery("instagram")["state"], "erro")
