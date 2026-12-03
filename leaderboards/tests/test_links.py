import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build as bl  # noqa: E402

LB = Path(__file__).resolve().parent.parent
CONFIG = json.loads((LB / "benchmarks.json").read_text(encoding="utf-8"))["benchmarks"]
LINKS = json.loads((LB / "links.json").read_text(encoding="utf-8"))


class LinksTests(unittest.TestCase):
    def test_every_board_points_to_an_official_homepage_and_or_paper(self):
        missing = [b["id"] for b in CONFIG if not (LINKS.get(b["id"]) or {}).get("homepage") and not (LINKS.get(b["id"]) or {}).get("paper")]
        self.assertEqual(missing, [])

    def test_links_belong_to_boards_of_the_config_and_are_secure_web_addresses(self):
        ids = {b["id"] for b in CONFIG}
        self.assertEqual([k for k in LINKS if k not in ids], [])
        for board, entry in LINKS.items():
            for field in ("homepage", "paper"):
                if entry.get(field):
                    self.assertRegex(entry[field], r"^https://[^\s]+$", board)
            self.assertLessEqual(set(entry), {"homepage", "paper", "paper_title"}, board)

    def test_the_board_gets_its_links_in_the_order_homepage_then_paper(self):
        links = bl.board_links("nuscenes-detection")
        self.assertEqual([l["label"] for l in links], ["Homepage", "Paper"])
        self.assertTrue(all(l["url"].startswith("https://") for l in links))
        self.assertEqual(bl.board_links("no-such-board"), [])


if __name__ == "__main__":
    unittest.main()
