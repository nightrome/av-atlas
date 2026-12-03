import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
try:
    import decide as dc
    import find_splits as fs
    import html_tables as ht
    import read_tables as rt
except ImportError:           # beautifulsoup4 / lxml are not installed in CI
    dc = fs = ht = rt = None

HTML = """
<html><head><title>Demo: A Detector</title></head><body>
<p class="ltx_p">The dataset contains 700 training scenes and 150 validation scenes.</p>
<p class="ltx_p">Following common practice, all results in this paper are reported on the nuScenes validation set.</p>
<p class="ltx_p">We train with AdamW and a cosine schedule for 24 epochs.</p>
<figure class="ltx_table" id="S4.T1"><figcaption class="ltx_caption"><span class="ltx_tag ltx_tag_table">Table 1: </span>Comparison on nuScenes.</figcaption>
<table class="ltx_tabular">
<tr class="ltx_tr"><td>Method</td><td>NDS</td><td>mAP</td></tr>
<tr class="ltx_tr"><td>Base [ 3 ]</td><td>0.600</td><td>0.500</td></tr>
<tr class="ltx_tr"><td><span class="ltx_font_bold">Demo (Ours)</span></td><td><span class="ltx_font_bold">0.650</span></td><td>0.550</td></tr>
</table></figure></body></html>
"""
BENCH = {"id": "nuscenes-detection", "dataset": "nuScenes", "task": "3D object detection",
         "metrics": [{"id": "nds", "label": "NDS"}, {"id": "map", "label": "mAP"}]}
SENT = "Following common practice, all results in this paper are reported on the nuScenes validation set."
POLICY = {"role": ["sonnet", "opus"], "cols": ["sonnet", "opus"], "rows": ["sonnet", "opus"], "split": ["sonnet", "opus"], "checks": True,
          "scan_split": True}


def claim(split="val", sentence=SENT, evidence="reported on the nuScenes validation set"):
    return {"split": split, "sentence": sentence, "evidence": evidence}


@unittest.skipIf(ht is None, "beautifulsoup4 is not installed")
class FindSplitsTests(unittest.TestCase):
    def setUp(self):
        self.paper = ht.parse_paper(HTML)
        self.table = self.paper["tables"][0]

    def test_the_sentences_are_those_about_a_split_and_not_about_how_the_dataset_is_divided(self):
        sentences = fs.split_sentences(self.paper["body"], ["nuscenes"])
        self.assertEqual(sentences, [SENT])

    def test_at_most_the_limit_of_sentences_is_kept_in_the_order_of_the_paper(self):
        body = " ".join(f"We evaluate run {i} on the test set of the benchmark." for i in range(10)) + " Final: we report the validation set."
        out = fs.split_sentences(body, ["nuscenes"], limit=4)
        self.assertEqual(len(out), 4)
        self.assertEqual(out, sorted(out, key=body.index))

    def _rec(self, scan):
        agree = {"role": "main_results", "columns": {1: "nds", 2: "map"}, "col_split": {1: "unknown", 2: "unknown"},
                 "row_split": {}, "own_rows": {2: {"tta": None}}, "standard_protocol": None, "split_evidence": None, "why": ""}
        rec = rt.analyse_table(self.table, BENCH, self.paper["title"], [], call=False)
        rec["models"] = {"sonnet": {"answer": copy.deepcopy(agree)}, "opus": {"answer": copy.deepcopy(agree)}}
        rec["scan"] = scan
        return rec

    def split_of(self, scan, policy=POLICY):
        res, _ = dc.decide_table(self._rec(scan), self.table, BENCH, policy)
        self.assertEqual(len(res), 1)
        return res[0]["split"]

    def test_a_split_the_whole_paper_states_is_used_when_both_models_find_it(self):
        self.assertEqual(self.split_of({"sonnet": claim(), "opus": claim()}), "val")

    def test_without_a_scan_or_the_policy_flag_the_split_stays_unknown(self):
        self.assertEqual(self.split_of(None), "unknown")
        self.assertEqual(self.split_of({"sonnet": claim(), "opus": claim()}, dict(POLICY, scan_split=False)), "unknown")

    def test_one_model_that_found_nothing_or_another_split_leaves_it_unknown(self):
        self.assertEqual(self.split_of({"sonnet": claim(), "opus": claim("unknown", None, None)}), "unknown")
        self.assertEqual(self.split_of({"sonnet": claim(), "opus": claim("test", SENT, "reported on the nuScenes validation set")}), "unknown")
        self.assertEqual(self.split_of({"sonnet": claim()}), "unknown")

    def test_a_claim_is_checked_again_when_the_result_is_decided(self):
        made_up = claim(evidence="evaluated on the hidden test server")                     # words that are not in the sentence
        self.assertEqual(self.split_of({"sonnet": made_up, "opus": made_up}), "unknown")
        desc = "The dataset contains 700 training scenes and 150 validation scenes."
        about_size = claim(sentence=desc, evidence="150 validation scenes")                 # describes the dataset, not the evaluation
        self.assertEqual(self.split_of({"sonnet": about_size, "opus": about_size}), "unknown")
        no_word = claim(evidence="all results in this paper")                               # names no split
        self.assertEqual(self.split_of({"sonnet": no_word, "opus": no_word}), "unknown")

    def test_a_non_standard_protocol_is_never_shown_as_val_or_test(self):
        rec = self._rec({"sonnet": claim(), "opus": claim()})
        rec["models"]["sonnet"]["answer"]["standard_protocol"] = False
        res, _ = dc.decide_table(rec, self.table, BENCH, POLICY)
        self.assertEqual(res[0]["split"], "other")

    def test_a_split_the_table_states_is_not_overruled_by_the_scan(self):
        rec = self._rec({"sonnet": claim("test", SENT, "reported on the nuScenes validation set"), "opus": claim("test", SENT, "reported on the nuScenes validation set")})
        for m in ("sonnet", "opus"):
            rec["models"][m]["answer"]["col_split"] = {1: "val", 2: "val"}
            rec["models"][m]["answer"]["split_evidence"] = "Comparison on nuScenes"
        res, _ = dc.decide_table(rec, self.table, BENCH, dict(POLICY, require_split_evidence=False))
        self.assertEqual(res[0]["split"], "val")

    def test_the_stored_scan_is_put_on_the_tables_of_a_paper(self):
        analysis = {"arxiv_id": "9999.99999", "board": "demo-board", "analyses": [{"table": "S4.T1"}, {"table": "S5.T1"}]}
        stored = {"tables": {"S4.T1": {"sonnet": claim()}}}
        old = fs.load
        fs.load = lambda name, board, aid: stored if (name, board, aid) == ("prod", "demo-board", "9999.99999") else None
        try:
            fs.attach(analysis, "prod")
        finally:
            fs.load = old
        self.assertEqual(analysis["analyses"][0]["scan"], {"sonnet": claim()})
        self.assertIsNone(analysis["analyses"][1]["scan"])


if __name__ == "__main__":
    unittest.main()
