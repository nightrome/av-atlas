import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LB / "scripts"))
import paper_results as pr  # noqa: E402

BOARD = {"id": "toy", "dataset": "Toy", "task": "tracking", "informal": False, "primary_metric": "amota",
         "metrics": [{"id": "amota", "label": "AMOTA", "direction": "higher", "decimals": 3}],
         "sources": {"nuscenes_org": {"kind": "official"}, "paper": {"kind": "extracted"}},
         "coverage": {"by_split": {"test": 40, "val": 12}}, "entries": []}


def row(title, method, split, v, rank, src=("paper",), setup=None, arxiv="2401.00001"):
    return {"t": title, "a": arxiv, "m": method, "s": setup, "sp": split, "v": v, "r": rank, "src": list(src)}


def normalise(metric, v):
    return v / 100 if v > 1.5 else v


class ShardTests(unittest.TestCase):
    def test_the_shard_is_the_one_the_page_computes_from_the_title(self):
        titles = ["PointPillars: Fast Encoders for Object Detection From Point Clouds", "A", "", "Café – \U0001f697 Paper"]
        filters_js = (LB.parent / "site" / "filters.js").read_text(encoding="utf-8")
        start = filters_js.index("const SHARD_COUNT")
        end = filters_js.index("};", filters_js.index("window.shardIndex")) + 2
        script = "const window = {};\n" + filters_js[start:end] + "\nconsole.log(JSON.stringify(%s.map(t => window.shardIndex(t))));" % json.dumps(titles)
        try:
            r = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=60)
        except (FileNotFoundError, OSError):
            self.skipTest("node is not installed")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout), [pr.shard_index(t) for t in titles])


class RecordTests(unittest.TestCase):
    T = "Demo-Track: Fast Tracking"

    def records(self, rows, compared=None):
        return pr.board_records(BOARD, rows, compared or {}, normalise, lambda n: n.lower() in ("ours", "baseline"), lambda n: n.strip())

    def test_the_best_row_per_split_with_its_rank_and_whether_it_is_on_the_official_list(self):
        rows = [row(self.T, "Demo-Track", "test", 0.70, 5, src=("nuscenes_org", "paper")), row(self.T, "Demo-Track-small", "test", 0.60, 20),
                row(self.T, "Demo-Track", "val", 0.65, 3)]
        rec = self.records(rows)[self.T]
        self.assertEqual((rec["id"], rec["official"], rec["informal"]), ("toy", True, False))
        test, val = rec["own"]
        self.assertEqual((test["split"], test["v"], test["rank"], test["of"], test["listed"], test["variants"]), ("test", 0.70, 5, 40, True, 2))
        self.assertEqual((val["split"], val["listed"], val["of"]), ("val", False, 12))

    def test_a_paper_result_that_is_not_on_the_official_list_says_so(self):
        rec = self.records([row(self.T, "Demo-Track", "test", 0.70, 5)])[self.T]
        self.assertFalse(rec["own"][0]["listed"])

    def test_the_methods_it_compares_with_come_best_first_without_itself_or_placeholders(self):
        compared = {"2401.00001": [
            {"split": "test", "method": "Other-A", "values": {"amota": 66.0}},
            {"split": "test", "method": "Other-B", "values": {"amota": 0.71}},
            {"split": "test", "method": "Demo-Track", "values": {"amota": 0.70}},          # the paper's own row
            {"split": "test", "method": "Ours", "values": {"amota": 0.9}},
            {"split": "test", "method": "No-Value", "values": {"hota": 0.5}},
            {"split": "test", "method": "Other-A", "values": {"amota": 66.0}}]}                # the same row twice
        cmp = self.records([row(self.T, "Demo-Track", "test", 0.70, 5)], compared)[self.T]["compared"]
        self.assertEqual([(c["method"], c["v"]) for c in cmp["test"]], [("Other-B", 0.71), ("Other-A", 0.66)])

    def test_a_lower_is_better_metric_lists_the_smallest_first(self):
        board = dict(BOARD, primary_metric="ade", metrics=[{"id": "ade", "label": "ADE", "direction": "lower", "decimals": 2}])
        compared = {"2401.00001": [{"split": "val", "method": "X", "values": {"ade": 1.5}}, {"split": "val", "method": "Y", "values": {"ade": 1.1}}]}
        rec = pr.board_records(board, [row(self.T, "Demo", "val", 1.0, 1)], compared, lambda m, v: v, lambda n: False, lambda n: n)[self.T]
        self.assertEqual([c["method"] for c in rec["compared"]["val"]], ["Y", "X"])


class WriteTests(unittest.TestCase):
    def test_papers_are_written_to_their_shards_and_boards_with_variants_are_skipped(self):
        title = "Demo-Track: Fast Tracking"
        with tempfile.TemporaryDirectory() as d:
            out, rows_dir = Path(d) / "built", Path(d) / "paper_rows"
            out.mkdir()
            rows_dir.mkdir()
            (out / "toy.json").write_text(json.dumps(BOARD), encoding="utf-8")
            (out / "union.json").write_text(json.dumps(dict(BOARD, id="union", variants=[{"id": "a"}])), encoding="utf-8")
            (out / "index.json").write_text("{}", encoding="utf-8")
            for bid in ("toy", "union"):
                (rows_dir / f"{bid}.json").write_text(json.dumps([row(title, "Demo-Track", "test", 0.7, 1)]), encoding="utf-8")
            old = pr.PAPER_ROWS
            pr.PAPER_ROWS = rows_dir
            try:
                n = pr.build_paper_results(out, normalise, lambda name: False, lambda name: name)
            finally:
                pr.PAPER_ROWS = old
            shard = json.loads((out / "papers" / ("shard-%02d.json" % pr.shard_index(title))).read_text(encoding="utf-8"))
            self.assertEqual(n, 1)
            self.assertEqual([b["id"] for b in shard[title]["boards"]], ["toy"])
            self.assertEqual(len(list((out / "papers").glob("shard-*.json"))), pr.SHARDS)


class PageTests(unittest.TestCase):
    def test_the_paper_page_has_a_benchmarks_panel_that_stays_hidden_without_results(self):
        html = (LB.parent / "site" / "paper.html").read_text(encoding="utf-8")
        self.assertIn('id="benchmarks-panel" style="display:none;"', html)
        self.assertIn("fetchShardEntry('leaderboards/data/papers', paperTitle)", html)
        self.assertIn("loadBenchmarks(paper.title)", html)
        for text in ("On the official leaderboard", "Not on the official leaderboard", "Compared with "):
            self.assertIn(text, html)

    def test_the_public_build_publishes_the_shards(self):
        build = (LB.parent / "scripts" / "build_public_site.py").read_text(encoding="utf-8")
        self.assertIn('"built" / "papers"', build)


if __name__ == "__main__":
    unittest.main()
