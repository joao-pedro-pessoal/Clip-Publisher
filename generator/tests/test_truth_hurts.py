"""Perfil Truth Hurts: regras do briefing e isolamento do CdK."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cdk_clips as cdk  # noqa: E402
import select_moments as sm  # noqa: E402
import truth_hurts as th  # noqa: E402

CFG = json.loads(th.PROFILE.read_text(encoding="utf-8"))
GOOD = {"title": "Is the mid-range dead?", "caption": "The crew debates it. @truth_hurts_show", "hashtags": ["#ad", "#NBA"]}


class TruthHurts(unittest.TestCase):
    def test_briefing_rules(self):
        self.assertEqual(th.problems(GOOD, CFG), [])
        for change in ({"caption": "No mention"}, {"hashtags": ["#NBA"]}, {"hashtags": ["#ad", "#cdkclips"]}, {"title": ""},
                       {"title": "Best bets tonight"}, {"hashtags": ["#ad", "NBA"]}):
            self.assertTrue(th.problems(GOOD | change, CFG), change)
        self.assertIsNone(th.UNSAFE.search("he assisted on better passes in class"))

    def test_cdk_defaults_untouched(self):
        self.assertEqual(cdk.clip_name("EP001", 1, False), "cdk-EP001-clip01")
        self.assertIn("CdK", sm.PROMPT)
        config = json.loads((cdk.HERE / "config.json").read_text(encoding="utf-8"))
        self.assertNotIn("logo", config)
        self.assertEqual((config["language"], config["required_hashtag"]), ("pt", "#cdkclips"))
        self.assertNotIn(cdk.INBOX, [th.OUTPUT, *th.OUTPUT.parents])

    def test_prompts_accept_the_same_fields(self):
        th.PROMPT.format(count=1, min=20, max=45, hard=60, taken="", lines="x")
        th.REVIEW.format(text="a", second="b")


if __name__ == "__main__":
    unittest.main()
