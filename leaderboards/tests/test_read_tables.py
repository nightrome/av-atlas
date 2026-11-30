import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import evaluate_gold as eg  # noqa: E402

try:
    import decide as dc
    import html_tables as ht
    import read_tables as rt
except ImportError:           # beautifulsoup4 / lxml are not installed in CI
    ht = rt = dc = None

HTML = """
<html><head><title>Demo: A Detector</title></head><body>
<div class="ltx_abstract"><p class="ltx_p">We study detection.</p></div>
<p class="ltx_p">We evaluate on the nuScenes validation set.</p>
<figure class="ltx_table" id="S4.T1"><figcaption class="ltx_caption"><span class="ltx_tag ltx_tag_table">Table 1: </span>Results on the nuScenes test set.</figcaption>
<table class="ltx_tabular">
<tr class="ltx_tr"><td>Method</td><td>NDS <math><semantics><mo>↑</mo><annotation encoding="application/x-tex">\\uparrow</annotation></semantics></math></td><td>mAP</td></tr>
<tr class="ltx_tr"><td>Base [ 3 ]</td><td>0.600</td><td>0.500</td></tr>
<tr class="ltx_tr"><td><span class="ltx_font_bold">Demo (Ours)</span></td><td><span class="ltx_font_bold">0.650</span></td><td>0.550 ± 0.01</td></tr>
</table></figure></body></html>
"""

BENCH = {"id": "nuscenes-detection", "dataset": "nuScenes", "task": "3D object detection",
         "metrics": [{"id": "nds", "label": "NDS"}, {"id": "map", "label": "mAP"}, {"id": "mate", "label": "mATE"}]}


@unittest.skipIf(ht is None, "beautifulsoup4 is not installed")
class TableReaderTests(unittest.TestCase):
    def setUp(self):
        self.paper = ht.parse_paper(HTML)
        self.table = self.paper["tables"][0]

    def test_parse(self):
        self.assertEqual(self.paper["title"], "Demo: A Detector")
        self.assertEqual(self.table["label"], "Table 1")
        self.assertIn("test set", self.table["caption"])
        self.assertEqual([c["t"] for c in self.table["grid"][0]], ["Method", "NDS ↑", "mAP"])
        self.assertTrue(self.table["grid"][2][1]["b"])
        self.assertIn("validation set", self.paper["body"])

    def test_numbers(self):
        self.assertEqual(rt.cell_number("0.55 ± 0.01"), 0.55)
        self.assertEqual(rt.cell_number("98.3%"), 98.3)
        self.assertEqual(rt.cell_number("72.27/71.69"), None)
        self.assertEqual(rt.cell_number("-"), None)
        self.assertEqual(rt.cell_number("47.3†"), 47.3)

    def test_rules(self):
        rec = rt.analyse_table(self.table, BENCH, self.paper["title"], [], call=False)
        self.assertEqual(rec["hrows"], [0])
        self.assertEqual(rec["rule_columns"], {1: "nds", 2: "map"})
        self.assertEqual(rec["rule_col_split"], {1: "test", 2: "test"})
        self.assertEqual(dc.rule_rows_strong(rec), {2})
        self.assertEqual(dc.dataset_signal(self.table, BENCH), "yes")

    def test_decide_needs_agreement(self):
        rec = rt.analyse_table(self.table, BENCH, self.paper["title"], [], call=False)
        agree = {"role": "main_results", "columns": {1: "nds", 2: "map"}, "col_split": {1: "test", 2: "test"},
                 "own_rows": {2: {"tta": None}}, "why": ""}
        rec["models"] = {"haiku": {"answer": agree}}
        pol = {"role": ["haiku"], "cols": ["rules", "haiku"], "rows": ["rules", "haiku"], "split": ["rules", "haiku"]}
        res, _ = dc.decide_table(rec, self.table, BENCH, pol)
        self.assertEqual(len(res), 1)
        self.assertEqual((res[0]["split"], res[0]["values"]), ("test", {"nds": 0.65, "map": 0.55}))
        # the model picks a different row than the rules: nothing is accepted
        rec["models"]["haiku"]["answer"] = dict(agree, own_rows={1: {}})
        self.assertEqual(dc.decide_table(rec, self.table, BENCH, pol)[0], [])
        # a model that calls it another benchmark: nothing is accepted
        rec["models"]["haiku"]["answer"] = dict(agree, role="other_benchmark")
        self.assertEqual(dc.decide_table(rec, self.table, BENCH, pol)[0], [])


class MergeVariantTests(unittest.TestCase):
    def test_variants_of_one_paper_match_one_to_one(self):
        import build as bl
        bench = {"primary_metric": "nds", "metrics": [{"id": "nds", "label": "NDS", "direction": "higher", "unit": "fraction", "decimals": 3}]}
        defs = {"official": {"kind": "official"}, "paper": {"kind": "extracted"}}

        def e(src, name, v):
            return {"source": src, "name": name, "arxiv_id": "2401.00001", "split": "test", "values": {"nds": v}, "notes": set()}
        per = {"official": [e("official", "Demo-e", 0.788)], "paper": [e("paper", "Demo", 0.767), e("paper", "Demo-E", 0.788)]}
        merged = bl.merge_sources(bench, per, defs)
        pairs = sorted((sorted(m["by_source"]), m["base"]["name"]) for m in merged)
        self.assertEqual(pairs, [(["official", "paper"], "Demo-e"), (["paper"], "Demo")])


class EvaluateTests(unittest.TestCase):
    def test_scoring(self):
        gold = {("1", "b"): {"results": [{"table": "T1", "row": 2, "method": "Demo", "split": "test", "values": {"nds": 0.65, "map": 0.55}}]}}
        good = {("1", "b"): {"results": [{"table": "T1", "row": 2, "method": "Demo", "split": "test", "values": {"nds": 0.65}}]}}
        r = eg.evaluate(good, gold)
        self.assertEqual((r["tp"], r["fp"], r["fn"]), (1, 0, 1))
        wrong_split = {("1", "b"): {"results": [{"table": "T1", "row": 2, "method": "Demo", "split": "val", "values": {"nds": 0.65}}]}}
        r = eg.evaluate(wrong_split, gold)
        self.assertEqual((r["tp"], r["fp"]), (0, 1))
        self.assertEqual(r["errors"][0]["kind"], "wrong_split_or_row")
        wrong_row = {("1", "b"): {"results": [{"table": "T1", "row": 1, "method": "Other", "split": "test", "values": {"nds": 0.65}}]}}
        self.assertEqual(eg.evaluate(wrong_row, gold)["fp"], 1)


if __name__ == "__main__":
    unittest.main()
