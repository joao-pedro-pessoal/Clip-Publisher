"""Testes rápidos sem modelos nem Podcli (FFmpeg opcional).

python3 -m unittest discover -s generator/tests
"""
import argparse
import importlib
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
cdk = importlib.import_module("cdk_clips")
quality = importlib.import_module("quality")
render = importlib.import_module("render")
sm = importlib.import_module("select_moments")
tr = importlib.import_module("transcribe")
CFG = json.loads((cdk.HERE / "config.json").read_text(encoding="utf-8"))


def words(text, start=0.0, step=0.4):
    return [{"word": w, "start": start + i * step, "end": start + i * step + 0.3} for i, w in enumerate(text.split())]


class Transcription(unittest.TestCase):
    def test_blocks_cut_only_in_pauses(self):
        speech = [(i * 5.0, i * 5.0 + 4) for i in range(12)]
        blocks = tr.group_blocks(speech)
        self.assertTrue(all(b - a <= tr.MAX_BLOCK for a, b in blocks))
        self.assertEqual((blocks[0][0], blocks[-1][1]), (0.0, 59.0))

    def test_tokens_become_words(self):
        got = tr.tokens_to_words([" Ol", "á", ",", " João"], [0.0, 0.1, 0.2, 0.5], [], 10, 99)
        self.assertEqual([w["word"] for w in got], ["Olá,", "João"])
        self.assertAlmostEqual(got[1]["start"], 10.5)

    def test_alignment_keeps_text_and_borrows_times(self):
        clock = words("eu paguei trezentos euros ontem", 5)
        got, agreement = tr.align("Eu paguei 300 euros ontem.", clock, 5, 8)
        self.assertEqual([w["word"] for w in got], "Eu paguei 300 euros ontem.".split())
        self.assertAlmostEqual(got[3]["start"], clock[3]["start"], places=2)
        self.assertLessEqual(clock[1]["end"], got[2]["start"] + 0.01)
        self.assertAlmostEqual(agreement, 0.8)
        self.assertEqual(tr.align("", clock, 5, 8), ([], 0.0))
        self.assertEqual([w["word"] for w in tr.align("Eu paguei... trezentos", clock, 5, 8)[0]], ["Eu", "paguei", "trezentos"])

    def test_word_in_silence_moves_to_speech_onset(self):
        early = [{"word": "Olá", "start": 1.8, "end": 2.3}, {"word": "bem", "start": 2.4, "end": 2.6}]
        got = tr.snap_to_speech(early, [(0, 1), (2.0, 3)])
        self.assertEqual([(w["start"], w["end"]) for w in got], [(2.0, 2.3), (2.4, 2.6)])

    def test_sentences(self):
        got = tr.sentences(words("Uma frase. Outra sem fim") + words("Depois da pausa.", 10))
        self.assertEqual([s["text"] for s in got], ["Uma frase.", "Outra sem fim", "Depois da pausa."])
        self.assertEqual([s["complete"] for s in got], [True, False, True])


class Selection(unittest.TestCase):
    def setUp(self):
        lines = [f"Frase número {i} com assunto próprio {i * 7} e palavra{i}." for i in range(30)]
        self.sents = [{"id": i, "start": i * 5.0, "end": i * 5.0 + 4.5, "text": t, "complete": True} for i, t in enumerate(lines)]

    def item(self, first, last, **extra):
        return {"first_sentence": first, "last_sentence": last, "score": 80, "summary": "s", "reason": "r",
                "needs_extra_context": False} | extra

    def test_claude_answers_are_validated(self):
        raw = [self.item(0, 6), self.item(0, 1), self.item(5, 99), self.item(9, 3), self.item(0, 14), self.item(0, 14, needs_extra_context=True)]
        got = sm.from_claude(self.sents, raw, CFG["clips"], lambda *_: None)
        self.assertEqual([(c["first"], c["last"]) for c in got], [(0, 6), (0, 14)])
        self.assertEqual(got[0]["transcript"], " ".join(s["text"] for s in self.sents[:7]))

    def test_heuristic_respects_duration_and_prefers_strong_opening(self):
        self.sents[10]["text"] = "O maior erro da minha vida custou 300 euros."
        got = sm.heuristic(self.sents, CFG["clips"])
        self.assertEqual(got[0]["first"], 10)
        self.assertTrue(all(25 <= c["end"] - c["start"] <= 60 for c in got))

    def test_no_overlap_nor_repeated_story(self):
        a = sm.build(self.sents, 0, 6, score=90)
        overlapping = sm.build(self.sents, 3, 9, score=80)
        repeated = dict(sm.build(self.sents, 20, 26, score=70), transcript=a["transcript"])
        fresh = sm.build(self.sents, 12, 18, score=60)
        self.assertEqual(sm.distinct([a, overlapping, repeated, fresh], [], CFG["clips"], 5), [a, fresh])
        self.assertEqual(sm.distinct([a], [dict(a, same_source=True)], CFG["clips"], 5), [])

    def test_paid_keys_never_reach_claude(self):
        seen = {}

        def fake(cmd, **kw):
            seen.update(kw["env"])
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"structured_output": {"clips": []}}), "")
        original, sm.subprocess.run = sm.subprocess.run, fake
        sm.os.environ["ANTHROPIC_API_KEY"] = "x"
        try:
            sm.ask_claude(self.sents, CFG["clips"], CFG["selection"])
        finally:
            sm.subprocess.run = original
            del sm.os.environ["ANTHROPIC_API_KEY"]
        self.assertIn("PATH", seen)
        self.assertNotIn("ANTHROPIC_API_KEY", seen)


    def test_other_file_of_same_episode_counts_as_taken(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ("EP001A", "EP002", "EP0010"):
                folder = Path(d) / name
                folder.mkdir()
                (folder / "manifest.json").write_text(json.dumps({"clips": [{"metadata": "c.json", "start_seconds": 1, "end_seconds": 30}], "runs": {}}))
                (folder / "c.json").write_text(json.dumps({"transcript": name}))
            got = cdk.sibling_clips(Path(d) / "EP001", "EP001")
        self.assertEqual([(g["transcript"], g["same_source"]) for g in got], [("EP001A", False)])

    def test_corrections_keep_time_and_meaning(self):
        got, applied = sm.apply_corrections(words("Tu perdes dinheiro em um estado, compras uma casa."), [
            {"from": "perdes", "to": "pedes"}, {"from": "em um estado", "to": "emprestado"},
            {"from": "compras uma casa", "to": "vendes tudo já"}, {"from": "não existe", "to": "não insiste"}])
        self.assertEqual(" ".join(w["word"] for w in got), "Tu pedes dinheiro emprestado, compras uma casa.")
        self.assertEqual(len(applied), 2)
        self.assertAlmostEqual(got[3]["start"], 1.2)
        self.assertAlmostEqual(got[3]["end"], 2.3)

    def test_opener_is_skipped(self):
        text = "Portanto, agora, as pessoas compram casas para depois arrendar a outros."
        self.assertEqual(sm.skip_opener(words(text))[0]["word"], "as")
        self.assertEqual(sm.skip_opener(words("Mas as pessoas compram casas para depois arrendar."))[0]["word"], "Mas")


class ClipCount(unittest.TestCase):
    def sentences(self, minutes):
        return [{"id": i, "start": i * 10.0, "end": i * 10.0 + 9, "text": f"Frase {i}.", "complete": True} for i in range(minutes * 6)]

    def test_target_grows_with_duration(self):
        self.assertEqual([sm.target(m * 60, CFG["clips"]) for m in (5, 30, 60, 120, 161, 600)], [3, 4, 8, 15, 20, 30])

    def test_windows_keep_every_sentence_once(self):
        sents = self.sentences(161)
        parts = sm.windows(sents)
        self.assertEqual(len(parts), 5)
        self.assertEqual([s for p in parts for s in p], sents)
        self.assertEqual(len(sm.windows(self.sentences(12))), 1)

    def test_every_part_is_asked_and_one_failure_is_tolerated(self):
        sents, asked, notes = self.sentences(120), [], []

        def reply(part, cfg, options, taken, count):
            asked.append((part[0]["id"], count))
            if part[0]["id"] == 0:
                raise RuntimeError("falhou")
            return [part[0]["id"]]
        with mock.patch.object(sm, "ask_claude", side_effect=reply):
            found = sm.ask_by_parts(sents, CFG["clips"], CFG["selection"], [], 15, notes.append)
        self.assertEqual(sorted(asked), [(0, 6), (240, 6), (480, 6)])
        self.assertEqual(found, [240, 480])
        self.assertEqual(len(notes), 1)
        with mock.patch.object(sm, "ask_claude", side_effect=RuntimeError("x")), self.assertRaises(RuntimeError):
            sm.ask_by_parts(sents, CFG["clips"], CFG["selection"], [], 15, notes.append)


class Rendering(unittest.TestCase):
    def test_people_ignores_small_faces(self):
        self.assertEqual(render.count_people([(0, 0, 300), (0, 0, 250), (0, 0, 40)]), 2)
        self.assertEqual(render.count_people(None), 0)

    def test_seats_ignore_statues(self):
        left, right, statue = (0.06, 0.3, 0.33, 0.1), (0.058, 0.73, 0.33, 0.1), (0.03, 0.42, 0.08, 0.05)
        seats = render.find_seats([sorted([statue, right, left], reverse=True)] * 5)
        self.assertEqual([s[0] for s in seats], [0.3, 0.73])
        self.assertIsNone(render.find_seats([[left, statue]] * 5 + [[]]))

    def test_short_shots_are_absorbed(self):
        shots = [{"start": 0, "end": 5, "people": 2}, {"start": 5, "end": 5.2, "people": 1}, {"start": 5.2, "end": 9, "people": 2},
                 {"start": 9, "end": 15, "people": 1}]
        self.assertEqual([(p["start"], p["end"], p["people"]) for p in render.merge_shots(shots)], [(0, 9, 2), (9, 15, 1)])

    def test_brief_two_shot_is_not_absorbed(self):
        shots = [{"start": 0, "end": 25.2, "people": 1}, {"start": 25.2, "end": 26.1, "people": 2}]
        self.assertEqual(render.merge_shots(shots), shots)

    def test_shot_changes_found_without_scene_detection(self):
        samples = [(i * 0.4, n, 0.5) for i, n in enumerate([1, 1, 0, 1, 1, 2, 2, 2, 2])]  # o 0 é falha do detetor
        changes = [(i * 0.04, 3.0 if i == 45 else 0.5) for i in range(90)]
        shots = render.shots_from_samples(samples, changes, 0.0, 3.6, 0.02)
        self.assertEqual([s["people"] for s in shots], [1, 2])
        self.assertAlmostEqual(shots[0]["end"], 1.78)
        self.assertEqual(shots[1]["start"], shots[0]["end"])

    def test_cut_between_two_closeups(self):
        samples = [(i * 0.4, 1, 0.45 if i < 5 else 0.55) for i in range(9)]
        cut = [(i * 0.04, 9.0 if i == 45 else 0.5) for i in range(90)]
        moving = [(i * 0.04, 0.5) for i in range(90)]
        parts = render.merge_shots(render.shots_from_samples(samples, cut, 0.0, 3.6, 0.02))
        self.assertEqual([round(p["start"], 2) for p in parts], [0.0, 1.78])
        # A pessoa mexeu-se, mas não houve corte: continua a ser um plano.
        self.assertEqual(len(render.shots_from_samples(samples, moving, 0.0, 3.6, 0.02)), 1)

    def test_captions_fit_never_overlap_and_break_at_cuts(self):
        measure = lambda t: len(t) * 40
        events = render.caption_events(words("Isto é uma frase bastante comprida para caber. E esta vem logo a seguir"), [2.05], measure, 780)
        for e in events:
            self.assertLessEqual(len(e["lines"]), 2)
            self.assertTrue(all(measure(line) <= 780 for line in e["lines"]))
            self.assertFalse(e["start"] < 2.05 < e["end"])
        for a, b in zip(events, events[1:]):
            self.assertLessEqual(a["end"], b["start"])
        self.assertEqual(" ".join(l for e in events for l in e["lines"]), "Isto é uma frase bastante comprida para caber. E esta vem logo a seguir")

    def test_ass_escapes_and_positions(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.ass"
            render.write_ass(path, [{"start": 1, "end": 2, "lines": ["a{b}\\c"]}, {"start": 6, "end": 7, "lines": ["ção"]}],
                             [{"from": 0, "to": 5, "layout": "split"}, {"from": 5, "to": 9, "layout": "speaker"}], CFG["captions"])
            text = path.read_text(encoding="utf-8")
        self.assertIn("0:00:01.00,0:00:02.00,Costura,,0,0,0,,a(b)c", text)
        self.assertIn("Baixo,,0,0,0,,ção", text)


    def test_spoken_word_is_highlighted(self):
        measure = lambda t: len(t) * 40
        events = render.caption_events(words("Eu não ficava admirado se houvesse, uma queda"), [], measure, 780, 2, 4)
        self.assertTrue(all(sum(len(l) for l in e["words"]) <= 4 for e in events))
        frames = [f for e in events for f in render.spoken_frames(e, CFG["captions"])]
        self.assertEqual(len(frames), 8)
        self.assertTrue(all(f[2].count(r"{\r}") == 1 for f in frames))
        self.assertIn(r"HOUVESSE{\r}", frames[5][2])
        for a, b in zip(frames, frames[1:]):
            self.assertLessEqual(a[1], b[0] + 1e-9)

    def test_title_is_balanced_and_hidden_in_split(self):
        self.assertEqual(render.title_lines("Em Tóquio ganha-se menos do que em Lisboa?", len, 40), ["Em Tóquio ganha-se", "menos do que em Lisboa?"])
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "c.ass"
            render.write_ass(path, [], [{"from": 0, "to": 5, "layout": "speaker"}, {"from": 5, "to": 9, "layout": "split"}],
                             CFG["captions"], "Olá {mundo}", CFG["title"])
            rows = [l for l in path.read_text(encoding="utf-8").splitlines() if ",Titulo,," in l]
        self.assertEqual(len(rows), 1)
        self.assertIn("0:00:00.00,0:00:05.00,Titulo,,0,0,0,,Olá (mundo)", rows[0])


@unittest.skipUnless(shutil.which("ffmpeg"), "sem ffmpeg")
class Media(unittest.TestCase):
    """Entrega e qualidade com MP4 sintéticos de 26 s."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.good, cls.silent = cls.root / "good.mp4", cls.root / "silent.mp4"
        for path, audio in ((cls.good, "sine=f=220:r=48000,volume=8dB"), (cls.silent, "anullsrc=r=48000")):
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1080x1920:r=10", "-f", "lavfi", "-i", audio, "-t", "26",
                            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.box = Path(tempfile.mkdtemp(dir=self.root))
        self.folder, self.inbox = self.box / "out", self.box / "inbox"
        self.folder.mkdir()
        self.inbox.mkdir()

    def stage(self, test_media=False, **extra):
        name = cdk.clip_name("EP001", 1, test_media)
        shutil.copy(self.good, self.folder / f"{name}.mp4")
        entry = {"id": name, "number": 1, "episode_id": "EP001", "source_sha256": "a" * 64, "run": "r", "test_media": test_media,
                 "status": "ready", "file": f"{name}.mp4", "metadata": f"{name}.json", "start_seconds": 1, "end_seconds": 27,
                 "sha256": quality.scan_clips.digest(self.good)} | extra
        cdk.write_json(self.folder / f"{name}.json", {"id": name})
        cdk.write_json(self.folder / "manifest.json", {"schema_version": 1, "runs": {"r": {"last_run": {}}}, "clips": [entry]})
        return entry

    def deliver(self, confirm=True):
        args = argparse.Namespace(folder=self.folder, clips=None, confirm_third_party_access=confirm)
        cdk.cmd_deliver(args, self.inbox, self.box / "delivered.json")

    def test_quality(self):
        framing = {"parts": [{"from": 0, "to": 26, "people": 2, "layout": "split"}]}
        good = quality.check(self.good, {}, framing, CFG)
        self.assertEqual([e for e in good["errors"] if "LUFS" not in e and "dBTP" not in e], [])
        off = quality.check(self.good, {}, framing | {"framed_share": 0.3}, CFG)["errors"]
        self.assertTrue(any("enquadramento" in e for e in off))
        bad = quality.check(self.silent, {"transcript_agreement": 0.3}, framing, CFG)["errors"]
        self.assertTrue(any("silêncio" in e for e in bad) and any("transcrição" in e for e in bad))

    @unittest.skipUnless(importlib.util.find_spec("cv2"), "sem OpenCV")
    def test_neighbour_shot_is_trimmed(self):
        video = self.box / "cut.mp4"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=gray:s=320x180:r=25:d=2", "-f", "lavfi", "-i",
                        "color=white:s=320x180:r=25:d=2", "-filter_complex", "concat=n=2", str(video)], check=True)
        begin, finish = render.trim_edges(video, 1.8, 3.5, 2.05, 3.3, 25)
        self.assertAlmostEqual(begin, 1.98, places=2)
        self.assertEqual(finish, 3.5)

    def test_deliver_requires_confirmation(self):
        self.stage()
        with self.assertRaises(SystemExit):
            self.deliver(confirm=False)
        self.assertEqual(list(self.inbox.iterdir()), [])

    def test_test_media_is_never_delivered(self):
        self.stage(test_media=True)
        with self.assertRaises(SystemExit):
            self.deliver()
        self.assertEqual(list(self.inbox.iterdir()), [])

    def test_changed_file_is_refused(self):
        self.stage(sha256="0" * 64)
        with self.assertRaises(SystemExit):
            self.deliver()

    def test_deliver_is_idempotent(self):
        entry = self.stage()
        self.deliver()
        self.assertEqual(sorted(p.name for p in self.inbox.iterdir()), [entry["metadata"], entry["file"]])
        self.stage()  # como se a pasta fosse gerada de novo noutra sessão
        self.deliver()
        self.assertEqual(len(cdk.read_json(self.box / "delivered.json")["clips"]), 1)
        self.assertEqual(len(list(self.inbox.glob("*.mp4"))), 1)

    def test_queue_accepts_delivery(self):
        sys.path.insert(0, str(cdk.REPO))
        from publisher.queue import Queue
        entry = self.stage()
        meta = {"sha256": entry["sha256"], "transcript": "Olá.", "required_hashtag": "#cdkclips"}
        cdk.write_json(self.folder / entry["metadata"], meta)
        self.deliver()
        queue = Queue(self.box / "queue.sqlite3", self.inbox)
        queue.scan()
        [item] = queue.items()
        self.assertEqual((item["name"], item["sha256"], item["issue"]), (entry["file"], entry["sha256"], None))
        self.assertEqual(item["metadata"]["transcript"], "Olá.")
        self.assertFalse(list(self.inbox.glob("*.part")))

    def test_needs_render(self):
        entry = self.stage()
        self.assertFalse(cdk.needs_render(entry, self.folder))
        (self.folder / entry["file"]).unlink()
        self.assertTrue(cdk.needs_render(entry, self.folder))
        self.assertFalse(cdk.needs_render(entry | {"status": "delivered"}, self.folder))


if __name__ == "__main__":
    unittest.main()
