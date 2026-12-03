import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build as bl  # noqa: E402
import sceneflow_av2 as sf  # noqa: E402

PAGE = """
<table class="leaderboard-table"><thead><tr><th class="rank">#</th><th class="team-name">Method</th><th>Team</th>
<th>mean Dynamic</th><th>AV2 [0-35] Dyn</th><th>Date</th><th></th></tr></thead><tbody>
<tr><td class="rank">1</td><td class="team-name"> Demo-Flow unsupervised <a href="https://arxiv.org/abs/2401.16122">[link]</a></td>
<td>Example Lab</td><td class="metric-value">0.2000</td><td class="metric-value">0.1000</td><td class="evaluated-at">2026-04-16</td>
<td><button>+ details</button></td></tr>
<tr class="details-row"><td colspan="7"><div><strong>Notes:</strong><p>NOTE: only 0-35m scores are valid</p>
<h4 class="distance-header">Distance range: 0-35 m</h4>
<table class="details-table"><thead><tr><th>Metric</th><th>av2</th><th>Overall</th></tr></thead>
<tbody><tr><td>mean Dynamic</td><td>0.1000</td><td>0.1500</td></tr></tbody></table>
<h4 class="distance-header">Distance range: 35-70 m</h4>
<table class="details-table"><thead><tr><th>Metric</th><th>av2</th><th>Overall</th></tr></thead>
<tbody><tr><td>mean Dynamic</td><td>0.9000</td><td>0.9500</td></tr></tbody></table>
</div></td></tr>
</tbody></table>
"""

BENCH = {"metrics": [{"id": "dyn"}, {"id": "dyn_far"}, {"id": "mean"}]}
SPEC = {"page": "https://example.org/", "dataset": "av2",
        "metrics": {"dyn": ["0-35 m", "mean Dynamic"], "dyn_far": ["35-70 m", "mean Dynamic"], "mean": ["summary", "mean Dynamic"]}}


class SceneFlowTests(unittest.TestCase):
    def test_parse(self):
        rows = sf.parse(PAGE)
        self.assertEqual(len(rows), 1)
        r = rows[0]
        self.assertEqual((r["rank"], r["name"], r["team"], r["date"]), (1, "Demo-Flow unsupervised", "Example Lab", "2026-04-16"))
        self.assertEqual(r["summary"]["mean Dynamic"], 0.2)
        self.assertEqual(r["details"]["35-70 m"]["mean Dynamic"]["Overall"], 0.95)

    def test_reader_drops_far_range_when_note_says_so(self):
        out = bl.entries_sceneflow_av2(BENCH, SPEC, sf.parse(PAGE))
        self.assertEqual(len(out), 1)
        e = out[0]
        self.assertEqual(e["values"], {"dyn": 0.1, "mean": 0.2})
        self.assertEqual(e["arxiv_id"], "2401.16122")
        self.assertIn("Unsupervised track", e["methodology"])
        self.assertEqual(e["modality"], ["lidar"])


PAGE_FAR = PAGE.replace("NOTE: only 0-35m scores are valid", "trained on everything")


class MetricCoverageTests(unittest.TestCase):
    def test_a_metric_can_name_another_datasets_column(self):
        bench = {"metrics": [{"id": "av2_far"}, {"id": "all_far"}]}
        spec = {"page": "https://example.org/", "dataset": "Overall",
                "metrics": {"av2_far": ["35-70 m", "mean Dynamic", "av2"], "all_far": ["35-70 m", "mean Dynamic"]}}
        e = bl.entries_sceneflow_av2(bench, spec, sf.parse(PAGE_FAR))[0]
        self.assertEqual(e["values"], {"av2_far": 0.9, "all_far": 0.95})

    def test_every_scene_flow_board_lists_all_metrics_of_the_challenge_page(self):
        import json
        cfg = {b["id"]: b for b in json.loads((Path(__file__).resolve().parent.parent / "benchmarks.json").read_text(encoding="utf-8"))["benchmarks"]}
        for bid, b in cfg.items():
            if not bid.startswith("sceneflow-"):
                continue
            ids = [m["id"] for m in b["metrics"]]
            self.assertEqual(len(ids), len(set(ids)), bid)
            spec = b["sources"]["sceneflow_av2"]["metrics"]
            self.assertEqual(set(spec), set(ids), bid)
            self.assertTrue(all(m.get("group") for m in b["metrics"]), bid)
            self.assertTrue(set(b.get("default_metrics", [])) <= set(ids), bid)
            self.assertIn(b["primary_metric"], ids)
            far = [m for m in ids if m.endswith("_far")]
            if bid == "sceneflow-challenge":
                self.assertEqual(len(ids), 41)
                self.assertEqual(len(far), 20)           # five datasets plus fifteen mean-over-datasets metrics
            else:
                self.assertEqual(len(ids), 30)           # fifteen metrics in two distance ranges
                self.assertEqual(len(far), 15)


class PaperFlagTests(unittest.TestCase):
    def test_metric_in_other_unit_is_not_read_from_papers(self):
        try:
            import extract_paper_results as ex
        except ImportError:
            self.skipTest("PyMuPDF is not installed")
        bench = {"primary_metric": "dyn", "metrics": [
            {"id": "dyn", "label": "Dyn", "direction": "lower"},
            {"id": "epe3", "label": "3-way EPE", "direction": "lower", "paper": False}]}
        result = {"table_text": "Demo 0.12 3.4", "tables": [{"kind": "comparison", "split": "val", "table_id": "Table 1",
                  "rows": [{"method": "Demo", "is_ours": True, "values": {"dyn": 0.12, "epe3": 3.4}}]}]}
        rows = ex.to_entries(bench, {"title": "Demo", "arxiv_url": "https://arxiv.org/abs/2401.16122"}, result)
        self.assertEqual(rows[0]["values"], {"dyn": 0.12})
        self.assertNotIn("epe3", ex.metric_names(bench))


if __name__ == "__main__":
    unittest.main()
