import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import define_boards as dfb  # noqa: E402

BOARDS = [{"id": "nuscenes-tracking", "dataset": "nuScenes", "task": "3D multi-object tracking (test)"},
          {"id": "navsim-v2", "dataset": "NAVSIM v2", "task": "End-to-end planning", "union_of": []}]
AREAS = ["Detection and tracking", "Planning and driving"]
DRAFT = {"id": "waymo-mot", "dataset": "Waymo Open Dataset", "family": "Waymo", "task": "3D multi-object tracking", "area": "Detection and tracking",
         "description": "Track objects over time in Waymo scenes.", "split": "val", "primary_metric": "mota", "dataset_match": ["waymo"],
         "not_this": "Waymo detection.",
         "metrics": [{"id": "mota", "label": "MOTA", "name": "multi-object tracking accuracy", "direction": "higher", "unit": "fraction", "decimals": 3},
                     {"id": "idsw", "label": "IDSW", "name": "identity switches", "direction": "lower", "unit": "count", "decimals": 0}]}
CAND = {"dataset": "Waymo Open Dataset", "task": "3D multi-object tracking", "papers": ["2501.00001", "2501.00002"]}


class ValidateTests(unittest.TestCase):
    def check(self, **changes):
        d = copy.deepcopy(DRAFT)
        d.update(changes)
        return dfb.validate(d, BOARDS, AREAS)

    def test_a_good_draft_has_no_problems(self):
        self.assertEqual(self.check(), [])

    def test_an_id_must_be_a_new_slug(self):
        self.assertIn("bad id", self.check(id="Waymo MOT"))
        self.assertIn("id exists", self.check(id="nuscenes-tracking"))

    def test_the_area_the_split_and_the_primary_metric_are_checked(self):
        self.assertIn("unknown area", self.check(area="Weather"))
        self.assertIn("bad split", self.check(split="train"))
        self.assertIn("primary metric is not a metric", self.check(primary_metric="amota"))

    def test_metrics_need_a_direction_a_unit_and_decimals(self):
        bad = copy.deepcopy(DRAFT["metrics"])
        bad[0]["direction"] = "up"
        bad[1]["unit"] = "points"
        bad[1]["decimals"] = 9
        problems = self.check(metrics=bad)
        self.assertIn("direction of mota", problems)
        self.assertIn("unit of idsw", problems)
        self.assertIn("decimals of idsw", problems)

    def test_metric_ids_must_be_unique_snake_case(self):
        dup = copy.deepcopy(DRAFT["metrics"])
        dup[1]["id"] = "mota"
        self.assertIn("bad metric ids", self.check(metrics=dup))
        odd = copy.deepcopy(DRAFT["metrics"])
        odd[0]["id"] = "MOTA %"
        self.assertIn("bad metric ids", self.check(metrics=odd, primary_metric="idsw"))

    def test_not_an_object_is_a_problem(self):
        self.assertEqual(dfb.validate(None, BOARDS, AREAS), ["not an object"])
        self.assertIn("metrics count", self.check(metrics=[]))


class BoardEntryTests(unittest.TestCase):
    def test_the_entry_is_informal_and_carries_its_papers(self):
        b = dfb.to_board(DRAFT, CAND, {"2501.00001": "Paper A"})
        self.assertTrue(b["informal"])
        self.assertEqual(b["sources"], {})
        self.assertEqual(b["extra_papers"], [{"arxiv_id": "2501.00001", "title": "Paper A"}, {"arxiv_id": "2501.00002", "title": ""}])
        self.assertEqual(b["primary_metric"], "mota")
        self.assertEqual(b["default_sort"], "mota")
        self.assertEqual(b["dataset_match"], "waymo")
        self.assertEqual(b["metrics"][0]["pwc"], [])
        self.assertEqual(b["not_this"], "Waymo detection.")

    def test_a_share_is_shown_with_at_most_three_decimals(self):
        d = copy.deepcopy(DRAFT)
        d["metrics"][0]["decimals"] = 4
        b = dfb.to_board(d, CAND, {})
        self.assertEqual(b["metrics"][0]["decimals"], 3)
        self.assertEqual(b["metrics"][1]["decimals"], 0)         # a count keeps its own

    def test_the_judge_sees_one_line_per_real_board(self):
        text = dfb.board_lines(BOARDS)
        self.assertIn("nuscenes-tracking: nuScenes, 3D multi-object tracking", text)
        self.assertNotIn("(test)", text)
        self.assertNotIn("navsim-v2", text)                  # a board made of other boards is not listed twice


if __name__ == "__main__":
    unittest.main()
