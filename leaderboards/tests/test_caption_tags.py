"""A board can define a facet whose values are read from the table's own caption (OpenLane-V2: subset_A or subset_B). No model is called."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

try:
    import read_papers as rpap
except ImportError:           # beautifulsoup4 / lxml are not installed in CI
    rpap = None

BENCH = {"id": "b", "facets": [{"id": "subset", "values": {"subset_a": "subset_A", "subset_b": "subset_B"},
                                "caption_words": {"subset_a": ["subset_A", "SubsetA", "subset A"], "subset_b": ["subset_B", "SubsetB", "subset B"]}}]}


@unittest.skipIf(rpap is None, "beautifulsoup4 is not installed")
class CaptionTagTests(unittest.TestCase):
    def test_a_caption_that_names_one_subset_gives_its_value(self):
        self.assertEqual(rpap.caption_tags(BENCH, {"caption": "Comparison on OpenLane-V2 subset_A."}), {"subset": "subset_a"})
        self.assertEqual(rpap.caption_tags(BENCH, {"caption": "Results on SubsetB under V2.1.0.", "notes": ""}), {"subset": "subset_b"})
        self.assertEqual(rpap.caption_tags(BENCH, {"caption": "Results.", "notes": "Evaluated on subset B."}), {"subset": "subset_b"})

    def test_a_caption_that_names_both_or_neither_gives_no_tag(self):
        self.assertEqual(rpap.caption_tags(BENCH, {"caption": "Comparisons on subset_A and subset_B."}), {})
        self.assertEqual(rpap.caption_tags(BENCH, {"caption": "Comparison with state of the art."}), {})

    def test_a_longer_word_is_not_a_subset_name(self):
        self.assertEqual(rpap.caption_tags(BENCH, {"caption": "On subset_Ablation runs."}), {})

    def test_a_board_without_such_a_facet_gets_nothing_and_loads_no_table(self):
        self.assertEqual(rpap.tags_by_table({"id": "b", "facets": ["supervision"]}, "2501.00001"), {})
        self.assertEqual(rpap.tags_by_table({"id": "b"}, "2501.00001"), {})

    def test_the_tag_reaches_the_entries_of_that_table_only(self):
        results = [{"table": "S4.T1", "row": 1, "method": "A", "split": "val", "values": {"x": 1.0}, "tags": {}},
                   {"table": "S4.T2", "row": 1, "method": "B", "split": "val", "values": {"x": 2.0}, "tags": {}}]
        out = rpap.to_entries("Title", "2501.00001", results, table_tags={"S4.T1": {"subset": "subset_a"}})
        self.assertEqual([e["tags"] for e in out], [{"subset": "subset_a"}, {}])


if __name__ == "__main__":
    unittest.main()
