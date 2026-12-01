import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build as bl  # noqa: E402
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


@unittest.skipIf(ht is None, "beautifulsoup4 is not installed")
class SplitEvidenceTests(unittest.TestCase):
    """A val or test claim needs words that state which split the numbers are for. A sentence that only
    describes how the dataset is divided does not."""

    def setUp(self):
        self.table = ht.parse_paper(HTML)["tables"][0]       # caption: "Results on the nuScenes test set."

    def ok(self, quote, *context):
        return dc.evidence_ok(quote, self.table, {"context": list(context)})

    def test_words_of_the_caption_count(self):
        self.assertTrue(self.ok("the nuScenes test set"))

    def test_an_evaluation_sentence_counts(self):
        self.assertTrue(self.ok("evaluate on the nuScenes validation set", "We evaluate on the nuScenes validation set."))
        self.assertTrue(self.ok("validation split", "Results are reported on the validation split (6,019 samples)."))
        self.assertTrue(self.ok("evaluate on the validation set", "We train on the training set and evaluate on the validation set."))

    def test_a_description_of_the_dataset_does_not_count(self):
        self.assertFalse(self.ok("150 validation scenes", "The dataset contains 700 training scenes and 150 validation scenes."))
        self.assertFalse(self.ok("9,041 instances in the test set",
                                 "We train and evaluate with 32,186 instances in the train set, 8,560 instances in the validation set and 9,041 instances in the test set."))

    def test_a_sentence_about_the_evaluated_set_counts_even_with_a_number(self):
        self.assertTrue(self.ok("6019 samples of nuScenes val split",
                                "For 6019 samples of nuScenes val split, the number of final valid samples is 5119 (85% of all samples)."))

    def test_what_a_dataset_contains_does_not_count(self):
        self.assertFalse(self.ok("the validation set", "The validation set has 6,019 samples."))
        self.assertFalse(self.ok("the test set", "The test set consists of 150 scenes."))

    def test_a_server_or_leaderboard_phrase_is_evidence_of_a_test_claim_only(self):
        ctx = "We submit to the official evaluation server, which scores the 100 secret routes."
        self.assertTrue(dc.evidence_ok("100 secret routes", self.table, {"context": [ctx]}, "test"))
        self.assertTrue(dc.evidence_ok("official evaluation server", self.table, {"context": [ctx]}, "test"))
        self.assertFalse(dc.evidence_ok("official evaluation server", self.table, {"context": [ctx]}, "val"))   # no val claim from it
        self.assertFalse(dc.evidence_ok("official evaluation server", self.table, {"context": [ctx]}))          # and no claim without a split

    def test_a_split_name_from_the_board_counts_as_the_split_it_names(self):
        ctx = "We report results on the NAVSIM navtest split."
        words = {"test": ["navtest"]}
        self.assertTrue(dc.evidence_ok("NAVSIM navtest split", self.table, {"context": [ctx]}, "test", words))
        self.assertFalse(dc.evidence_ok("NAVSIM navtest split", self.table, {"context": [ctx]}, "test"))        # not a board that lists it
        self.assertFalse(dc.evidence_ok("NAVSIM navtest split", self.table, {"context": [ctx]}, "val", words))

    def test_words_that_are_not_there_do_not_count(self):
        self.assertFalse(self.ok("the nuScenes validation set"))
        self.assertFalse(self.ok("", "We evaluate on the validation set."))
        self.assertFalse(self.ok("evaluate on the set", "We evaluate on the validation set."))


@unittest.skipIf(ht is None, "beautifulsoup4 is not installed")
class BoardLimitsInPromptTests(unittest.TestCase):
    def test_the_prompt_states_what_the_board_is_not(self):
        bench = dict(BENCH, not_this="semantic scene completion")
        with_text = rt.board_description(bench)
        self.assertIn("NOT this benchmark: semantic scene completion", with_text)
        self.assertNotIn("NOT this benchmark", rt.board_description(BENCH))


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


@unittest.skipIf(ht is None, "beautifulsoup4 is not installed")
class BracketOnlyNameTests(unittest.TestCase):
    def test_a_setup_in_brackets_gets_the_papers_method_name_in_front(self):
        import read_papers as rpap
        self.assertEqual(rpap.method_name("(6C)", "Foo: A Planner", "Foo"), "Foo (6C)")
        self.assertEqual(rpap.method_name("Foo (6C)", "Foo: A Planner", "Foo"), "Foo (6C)")
        self.assertEqual(rpap.method_name("(Ours) (6C)", "Foo: A Planner", "Foo"), "Foo (6C)")   # "Ours" goes, the setup stays
        self.assertEqual(rpap.method_name("Ours (Foo)", "Bar: A Planner", "Foo"), "Foo")           # the bracket already is the name
        self.assertEqual(rpap.method_name("(6C)", "", ""), "(6C)")                                # nothing at all to put in front

    def test_without_an_own_name_the_start_of_the_title_stands_in(self):
        import read_papers as rpap
        self.assertIs(rpap.short_title, bl.short_title)

    def test_which_labels_lack_a_name(self):
        import read_papers as rpap
        for label in ("Ours", "(6C)", "Ours (6C)", "(Ours)", "Our proposed method"):
            self.assertTrue(rpap.lacks_name(label), label)
        for label in ("Foo", "Foo (6C)", "DeepInteraction++"):
            self.assertFalse(rpap.lacks_name(label), label)



@unittest.skipIf(ht is None, "beautifulsoup4 is not installed")
class MethodNameTests(unittest.TestCase):
    def test_a_row_called_ours_takes_the_name_the_paper_gives_its_method(self):
        import read_papers as rpap
        self.assertEqual(rpap.method_name("Ours", "3D Multi-Object Tracking: A Baseline", "AB3DMOT"), "AB3DMOT")
        self.assertEqual(rpap.method_name("Our proposed method", "3D Multi-Object Tracking: A Baseline", "AB3DMOT"), "AB3DMOT")
        self.assertEqual(rpap.method_name("Ours (ours)", "Foo: A Detector", ""), "Foo")                    # no own name: the title head, as before
        self.assertEqual(rpap.method_name("PointPillars", "Foo: A Detector", "Foo"), "PointPillars")       # a real name stays
        self.assertEqual(rpap.method_name("Ours-E", "Foo: A Detector", "Foo"), "Ours-E")                   # a variant keeps its label


@unittest.skipIf(ht is None, "beautifulsoup4 is not installed")
class CrossPaperReferenceTests(unittest.TestCase):
    def test_other_papers_rows_are_the_references_and_the_paper_itself_is_left_out(self):
        import read_papers as rpap
        bench = {"metrics": [{"id": "nds", "unit": "fraction"}, {"id": "map", "unit": "fraction"}]}
        by_paper = {"2501.00001": [{"name": "A", "split": "val", "values": {"nds": 70.0, "map": 65.0}}],
                    "2501.00002": [{"name": "B", "split": "val", "values": {"nds": 0.72, "map": 0.66}}]}
        refs = rpap.other_papers_refs(bench, by_paper, "2501.00002")
        self.assertEqual(len(refs), 1)
        self.assertEqual(refs[0]["method"], "A")
        self.assertAlmostEqual(refs[0]["values"]["nds"], 0.70)          # a percent put on the metric's own scale
        self.assertEqual(rpap.other_papers_refs(bench, by_paper, "2501.99999")[0]["method"], "A")


if __name__ == "__main__":
    unittest.main()
