import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("scanner", Path(__file__).resolve().parents[1] / "scripts" / "scan_clips.py")
scanner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scanner)

class ScannerTest(unittest.TestCase):
    def test_empty(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(scanner.inventory(d), [])
    def test_duplicate_and_invalid(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / "a.mp4").write_bytes(b"not media")
            (p / "b.MP4").write_bytes(b"not media")
            (p / "readme.md").write_text("ignored")
            results = scanner.inventory(p)
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0]["sha256"], results[1]["sha256"])
            self.assertIn("duplicate_content", results[1]["warnings"])
            self.assertTrue(all(r["review_required"] for r in results))
            self.assertTrue(all(r["media"] is None for r in results))
    def test_missing(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):
                scanner.inventory(Path(d) / "missing")

if __name__ == "__main__":
    unittest.main()
