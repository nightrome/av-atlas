import sys
import unittest
from pathlib import Path

LB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LB / "scripts"))
import check_robots as cr  # noqa: E402

ROBOTS = """User-agent: *
Disallow: /private/
Disallow: /datasets/kitti/eval_*_detail.php
Allow: /private/public/

User-agent: av-atlas-leaderboards
Disallow: /only-for-us/
"""


class RobotsTests(unittest.TestCase):
    def check(self, url, status=200, text=ROBOTS):
        return cr.verdict(url, fetch=lambda host: (status, text))

    def test_a_page_under_a_disallowed_path_is_disallowed_and_the_rule_is_named(self):
        r = self.check("https://example.org/only-for-us/board")
        self.assertEqual((r["result"], r["rule"]), ("disallowed", "Disallow: /only-for-us/"))      # the group that names us wins over *

    def test_the_star_group_applies_when_no_group_names_us(self):
        text = ROBOTS.split("User-agent: av-atlas-leaderboards")[0]
        r = self.check("https://example.org/private/x", text=text)
        self.assertEqual((r["result"], r["rule"]), ("disallowed", "Disallow: /private/"))
        self.assertEqual(self.check("https://example.org/private/public/x", text=text)["result"], "allowed")   # the longer Allow wins
        self.assertEqual(self.check("https://example.org/datasets/kitti/eval_object_detail.php?x=1", text=text)["result"], "disallowed")

    def test_other_pages_are_allowed(self):
        self.assertEqual(self.check("https://example.org/leaderboard")["result"], "allowed")

    def test_a_web_page_answered_in_place_of_the_file_is_no_robots_txt(self):
        r = self.check("https://example.org/x", text="<!doctype html><html><head><title>App</title></head></html>")
        self.assertEqual(r["result"], "no_robots_txt")

    def test_a_missing_file_forbids_nothing_and_a_refusal_counts_as_unreadable(self):
        self.assertEqual(self.check("https://example.org/x", status=404, text="")["result"], "no_robots_txt")
        for status in (0, 401, 403, 500):
            self.assertEqual(self.check("https://example.org/x", status=status, text="")["result"], "unreadable")


if __name__ == "__main__":
    unittest.main()
