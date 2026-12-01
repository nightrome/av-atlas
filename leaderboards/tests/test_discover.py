import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import discover_benchmarks as db  # noqa: E402

try:
    import read_tables as rt
except ImportError:           # beautifulsoup4 / lxml are not installed in CI
    rt = None

BOARDS = [{"id": "nuscenes-detection", "dataset": "nuScenes", "family": "nuScenes", "task": "3D object detection"},
          {"id": "kitti-odometry", "dataset": "KITTI Odometry", "family": "KITTI", "task": "Visual odometry"}]


def rec(aid, dataset, task, methods=5, introduces=None, metrics=("mAP",)):
    return {"arxiv_id": aid, "title": "t", "introduces": introduces or [],
            "tables": [{"table": "T1", "dataset": dataset, "task": task, "metrics": list(metrics), "split": "val", "methods": methods}]}


class NameTests(unittest.TestCase):
    def test_spellings_of_a_dataset_meet(self):
        self.assertEqual(db.dataset_key("nuScenes dataset"), db.dataset_key("NuScenes"))
        self.assertEqual(db.dataset_key("The Waymo Open Dataset"), db.dataset_key("Waymo Open"))
        self.assertNotEqual(db.dataset_key("KITTI 2012"), db.dataset_key("KITTI 2015"))
        self.assertEqual(db.dataset_key(""), "")

    def test_tasks_with_the_same_content_words_are_the_same_task(self):
        self.assertTrue(db.same_task("3D object detection", "3d object detection"))
        self.assertTrue(db.same_task("LiDAR semantic segmentation", "semantic segmentation of LiDAR"))
        self.assertFalse(db.same_task("3D object detection", "trajectory prediction"))
        self.assertFalse(db.same_task("", "3D object detection"))


class CandidateTests(unittest.TestCase):
    def test_a_benchmark_in_enough_papers_without_a_board_is_a_candidate(self):
        records = [rec("2501.00001", "Foo-Drive", "motion planning"), rec("2501.00002", "FooDrive dataset", "Motion planning"),
                   rec("2501.00003", "Foo-Drive", "motion planning")]
        c = db.aggregate(records, BOARDS, min_papers=3)
        self.assertEqual(len(c), 1)
        self.assertEqual(len(c[0]["papers"]), 3)
        self.assertEqual(c[0]["covered_by"], [])

    def test_a_benchmark_an_existing_board_covers_is_marked(self):
        records = [rec("2501.0000%d" % i, "nuScenes", "3D object detection") for i in range(1, 4)]
        self.assertEqual(db.aggregate(records, BOARDS)[0]["covered_by"], ["nuscenes-detection"])

    def test_the_same_dataset_with_another_task_is_not_covered(self):
        records = [rec("2501.0000%d" % i, "nuScenes", "trajectory prediction") for i in range(1, 4)]
        self.assertEqual(db.aggregate(records, BOARDS)[0]["covered_by"], [])

    def test_too_few_papers_or_methods_are_no_candidate(self):
        self.assertEqual(db.aggregate([rec("2501.00001", "Foo", "x y"), rec("2501.00002", "Foo", "x y")], BOARDS), [])
        few = [rec("2501.0000%d" % i, "Foo", "x y", methods=2) for i in range(1, 5)]
        self.assertEqual(db.aggregate(few, BOARDS), [])

    def test_a_paper_that_introduces_the_dataset_is_named(self):
        records = [rec("2501.00001", "Foo-Drive", "planning", introduces=["Foo-Drive"]), rec("2501.00002", "Foo-Drive", "planning"),
                   rec("2501.00003", "Foo-Drive", "planning")]
        self.assertEqual(db.aggregate(records, BOARDS)[0]["introduced_by"], ["2501.00001"])

    def test_the_most_common_metrics_are_counted(self):
        records = [rec("2501.0000%d" % i, "Foo", "plan", metrics=("L2", "Col")) for i in range(1, 4)]
        self.assertEqual(db.aggregate(records, BOARDS)[0]["metrics"], {"L2": 3, "Col": 3})

    def test_the_report_lists_only_candidates_without_a_board(self):
        records = [rec("2501.0000%d" % i, "nuScenes", "3D object detection") for i in range(1, 4)] + \
                  [rec("2502.0000%d" % i, "Foo-Drive", "planning") for i in range(1, 4)]
        cands = db.aggregate(records, BOARDS)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.md"
            db.write_report(cands, path)
            text = path.read_text(encoding="utf-8")
        self.assertIn("Foo-Drive", text)
        self.assertNotIn("nuScenes", text)


HTML = """<html><head><title>FooNet: A Planner</title></head><body>
<div class="ltx_abstract"><p class="ltx_p">We plan.</p></div>
<figure class="ltx_table" id="S4.T1"><figcaption class="ltx_caption"><span class="ltx_tag ltx_tag_table">Table 1: </span>Results on Foo-Drive.</figcaption>
<table class="ltx_tabular">
<tr class="ltx_tr"><td>Method</td><td>L2</td><td>Col</td></tr>
<tr class="ltx_tr"><td>A</td><td>1.2</td><td>0.5</td></tr><tr class="ltx_tr"><td>B</td><td>1.1</td><td>0.4</td></tr>
<tr class="ltx_tr"><td>FooNet</td><td>0.9</td><td>0.3</td></tr></table></figure></body></html>"""


@unittest.skipIf(rt is None, "beautifulsoup4 is not installed")
class PaperTests(unittest.TestCase):
    def run_with(self, answer, tmp):
        (Path(tmp) / "2501.00001.html").write_text(HTML, encoding="utf-8")
        old_out, old_call = db.OUT, rt.model_call
        db.OUT = Path(tmp) / "out"
        rt.model_call = lambda prompt, model, tag: (answer, {}, False)
        try:
            return db.analyse_paper("2501.00001", ["planning"], ["nuScenes"], html_dir=tmp)
        finally:
            db.OUT, rt.model_call = old_out, old_call

    def test_the_answer_is_checked_and_cached(self):
        answer = {"tables": [{"table": "S4.T1", "dataset": "Foo-Drive", "task": "planning", "metrics": ["L2", "Col"], "split": "test", "methods": "3"},
                             {"table": "S9.T9", "dataset": "Nope", "task": "x", "metrics": [], "split": "val", "methods": 4}],
                  "introduces": ["Foo-Drive"]}
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_with(answer, tmp)
            self.assertEqual([t["table"] for t in r["tables"]], ["S4.T1"])           # a table id that does not exist is dropped
            self.assertEqual(r["tables"][0]["methods"], 3)
            self.assertEqual(r["introduces"], ["Foo-Drive"])
            self.assertTrue((Path(tmp) / "out" / "papers" / "2501.00001.json").exists())

    def test_an_unusable_answer_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = self.run_with(None, tmp)
            self.assertTrue(r.get("failed"))
            self.assertFalse((Path(tmp) / "out" / "papers" / "2501.00001.json").exists())

    def test_a_paper_without_html_is_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(db.analyse_paper("2501.99999", [], [], html_dir=tmp))


if __name__ == "__main__":
    unittest.main()
