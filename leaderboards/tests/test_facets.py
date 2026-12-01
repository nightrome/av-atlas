import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

LB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LB / "scripts"))
import build as bl  # noqa: E402
import tag_entries as te  # noqa: E402

SHARED = {
    "supervision": {"label": "Supervision", "note": "How it was trained.",
                    "values": {"supervised": "Supervised", "unsupervised": "Unsupervised"}, "tips": {"supervised": "labels"}},
    "privileged": {"label": "Privileged input", "values": {"no": "None", "yes": "Oracle"}},
}


def entry(name, arxiv=None, source="sceneflow_av2", **extra):
    e = {"source": source, "name": name, "arxiv_id": arxiv, "methodology": None, "tags": None}
    e.update(extra)
    return e


class ResolveFacetsTests(unittest.TestCase):
    def test_a_shared_facet_is_switched_on_by_naming_it_in_filters(self):
        filters, facets = bl.resolve_facets({"id": "b", "filters": ["supervision", "year"]}, SHARED)
        self.assertEqual(filters, ["supervision", "year"])
        self.assertEqual(list(facets), ["supervision"])
        f = facets["supervision"]
        self.assertEqual((f["label"], f["note"], f["order"]), ("Supervision", "How it was trained.", ["supervised", "unsupervised"]))
        self.assertEqual(f["tips"], {"supervised": "labels"})

    def test_a_listed_facet_is_added_to_filters_when_missing(self):
        filters, facets = bl.resolve_facets({"id": "b", "filters": ["year"], "facets": ["privileged"]}, SHARED)
        self.assertEqual(filters, ["year", "privileged"])
        self.assertIn("privileged", facets)

    def test_a_board_can_override_or_define_a_facet(self):
        board = {"id": "b", "filters": ["supervision", "weather"], "facets": [
            {"id": "supervision", "note": "Board note.", "values": {"supervised": "Fully supervised", "unsupervised": "Unsupervised"}},
            {"id": "weather", "label": "Weather", "values": {"dry": "Dry", "rain": "Rain"}}]}
        filters, facets = bl.resolve_facets(board, SHARED)
        self.assertEqual(filters, ["supervision", "weather"])
        self.assertEqual(facets["supervision"]["note"], "Board note.")
        self.assertEqual(facets["supervision"]["values"]["supervised"], "Fully supervised")
        self.assertEqual(facets["supervision"]["label"], "Supervision")  # kept from the shared definition
        self.assertEqual(facets["weather"]["order"], ["dry", "rain"])

    def test_a_facet_without_values_is_an_error(self):
        with self.assertRaises(ValueError):
            bl.resolve_facets({"id": "b", "facets": ["nonsense"]}, SHARED)
        with self.assertRaises(ValueError):
            bl.resolve_facets({"id": "b", "facets": [{"id": "year", "values": {"a": "A"}}]}, SHARED)

    def test_boards_without_facets_are_unchanged(self):
        filters, facets = bl.resolve_facets({"id": "b", "filters": ["modality", "paper", "year"]}, SHARED)
        self.assertEqual((filters, facets), (["modality", "paper", "year"], {}))

    def test_every_configured_board_resolves_with_the_real_facet_definitions(self):
        cfg = json.loads(bl.CONFIG.read_text(encoding="utf-8"))
        shared = bl.load_facets()
        for needed in ("supervision", "test_time", "future_frames", "privileged", "extra_data"):
            self.assertIn(needed, shared)
        for bench in cfg["benchmarks"]:
            filters, facets = bl.resolve_facets(bench, shared)
            for fid, f in facets.items():
                self.assertIn(fid, filters)
                self.assertTrue(f["values"])
                self.assertNotIn("unknown", f["values"], "Not stated is added by the page")
        scene = {b["id"]: b for b in cfg["benchmarks"]}
        for bid in ("sceneflow-challenge", "sceneflow-av2", "sceneflow-waymo", "sceneflow-nuscenes", "sceneflow-truckscenes", "sceneflow-aeva"):
            self.assertIn("supervision", bl.resolve_facets(scene[bid], shared)[1])


class TagHandlingTests(unittest.TestCase):
    def test_tags_of_other_facets_and_unknown_values_are_dropped(self):
        facets = {"supervision": {"values": {"supervised": "S"}}}
        self.assertEqual(bl.clean_tags({"supervision": "supervised", "privileged": "yes"}, facets), {"supervision": "supervised"})
        self.assertEqual(bl.clean_tags({"supervision": "maybe"}, facets), {})
        self.assertEqual(bl.clean_tags(None, facets), {})

    def test_the_first_source_with_a_tag_wins(self):
        by_source = {"official": {"tags": {"supervision": "unsupervised"}}, "paper": {"tags": {"supervision": "supervised", "privileged": "no"}}}
        self.assertEqual(bl.merge_tags(by_source, ["official", "paper"]), {"supervision": "unsupervised", "privileged": "no"})
        self.assertEqual(bl.merge_tags(by_source, ["paper", "official"])["supervision"], "supervised")

    def test_paper_reader_passes_tags_and_marks_own_rows(self):
        bench = {"metrics": [{"id": "dyn", "unit": "m"}]}
        raw = {"entries": [
            {"name": "Demo-Flow (Ours)", "values": {"dyn": 0.1}, "arxiv_id": "2401.00001", "tags": {"supervision": "supervised"}},
            {"name": "Baseline-Flow", "values": {"dyn": 0.2}, "arxiv_id": "2401.00001", "own": False}]}
        raw["entries"].insert(1, {"name": "Demo-Flow-large", "values": {"dyn": 0.12}, "arxiv_id": "2401.00001"})     # no "Ours" in the name: still the paper's own
        own, large, other = bl.entries_paper(bench, {}, raw)
        self.assertTrue(own["own_row"])
        self.assertTrue(large["own_row"])
        self.assertEqual(own["tags"], {"supervision": "supervised"})
        self.assertFalse(other["own_row"])
        self.assertIsNone(other["tags"])

    def test_entry_carries_tags_only_when_there_are_some(self):
        defs = {"official": {"label": "Official", "kind": "official"}}
        bench = {"id": "b", "primary_metric": "dyn", "metrics": [{"id": "dyn", "label": "Dyn", "direction": "lower", "unit": "m"}]}
        base = {"source": "official", "name": "Demo", "date": "2026-01-01", "paper_url": None, "arxiv_id": None, "code_url": None,
                "affiliation": None, "split": "test", "modality": [], "external_data": None, "map_data": None,
                "values": {"dyn": 0.1}, "notes": set(), "source_url": None}
        plain = bl.build_entry(bench, {"base": base, "by_source": {"official": base}}, defs, {"by_arxiv": {}, "by_title": {}})
        self.assertNotIn("tags", plain)
        tagged = dict(base, tags={"supervision": "supervised"})
        out = bl.build_entry(bench, {"base": tagged, "by_source": {"official": tagged}}, defs, {"by_arxiv": {}, "by_title": {}})
        self.assertEqual(out["tags"], {"supervision": "supervised"})


class BuildBenchmarkTests(unittest.TestCase):
    """A whole board with the facet switched on, from raw rows to the built entries."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "raw").mkdir()
        rows = [
            {"name": "Demo-Flow unsupervised", "project_url": None, "team": "T", "date": "2026-04-16", "notes": "", "summary": {"mean Dynamic": 0.2}, "details": {}},
            {"name": "Alpha-Flow", "project_url": "https://arxiv.org/abs/2401.00002", "team": "T", "date": "2026-04-17", "notes": "", "summary": {"mean Dynamic": 0.3}, "details": {}},
            {"name": "Beta-Flow", "project_url": None, "team": "T", "date": "2026-04-18", "notes": "", "summary": {"mean Dynamic": 0.4}, "details": {}},
        ]
        (self.root / "raw" / "toy.sceneflow_av2.json").write_text(json.dumps(rows), encoding="utf-8")
        papers = {"entries": [
            {"name": "Gamma-Flow (ours)", "values": {"mean": 0.5}, "arxiv_id": "2401.00003", "split": "test"},
            {"name": "Alpha-Flow baseline", "values": {"mean": 0.3}, "arxiv_id": "2401.00002", "split": "test", "own": False}]}
        (self.root / "raw" / "toy.paper.json").write_text(json.dumps(papers), encoding="utf-8")
        cache = {"2401.00002": {"value": "supervised", "quote": "q"}, "2401.00003": {"value": "unsupervised", "quote": "q"}}
        (self.root / "tags_supervision.json").write_text(json.dumps(cache), encoding="utf-8")
        self.bench = {"id": "toy", "dataset": "Toy", "task": "flow", "primary_metric": "mean", "split": "test",
                      "metrics": [{"id": "mean", "label": "Mean", "direction": "lower", "unit": "m", "decimals": 3}],
                      "filters": ["supervision", "year"],
                      "sources": {"sceneflow_av2": {"page": "https://example.org/", "dataset": "Overall", "metrics": {"mean": ["summary", "mean Dynamic"]}}}}
        self.cfg = {"sources": {"sceneflow_av2": {"label": "AV2 page", "kind": "official"}}}
        self.patches = [mock.patch.object(bl, "RAW", self.root / "raw"), mock.patch.object(te, "DATA", self.root)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_tags_come_from_the_name_the_cache_and_own_rows_only(self):
        out = bl.build_benchmark(self.bench, self.cfg, {"by_arxiv": {}, "by_title": {}})
        tags = {e["method"]: e.get("tags", {}).get("supervision") for e in out["entries"]}
        self.assertEqual(tags["Demo-Flow"], "unsupervised")                # the name said so; the track then moved out of the name
        demo = next(e for e in out["entries"] if e["method"] == "Demo-Flow")
        self.assertEqual(demo["setup"], "unsupervised")
        self.assertEqual(tags["Alpha-Flow"], "supervised")                 # official row linking a paper with a decision
        self.assertIsNone(tags["Beta-Flow"])                               # no rule, no paper: Not stated
        self.assertEqual(tags["Gamma-Flow"], "unsupervised")               # the paper's own row
        # the paper row that agrees with the official Alpha-Flow row merged into it; it does not tag on its own
        self.assertEqual(len([e for e in out["entries"] if "Alpha" in e["method"]]), 1)
        self.assertEqual(out["filters"], ["supervision", "year", "checked"])       # the entries differ in how well they are backed
        self.assertEqual(out["facets"]["supervision"]["order"], ["supervised", "unsupervised", "test_time_opt"])
        self.assertEqual(out["coverage"]["facets"]["supervision"], {"supervised": 1, "unsupervised": 2, "test_time_opt": 0, "unknown": 1})

    def test_a_baseline_row_of_a_paper_is_not_tagged_by_the_paper_decision(self):
        raw = json.loads((self.root / "raw" / "toy.paper.json").read_text(encoding="utf-8"))
        raw["entries"] = [{"name": "Delta-Flow", "values": {"mean": 0.7}, "arxiv_id": "2401.00003", "split": "test", "own": False}]
        (self.root / "raw" / "toy.paper.json").write_text(json.dumps(raw), encoding="utf-8")
        out = bl.build_benchmark(self.bench, self.cfg, {"by_arxiv": {}, "by_title": {}})
        delta = next(e for e in out["entries"] if e["method"] == "Delta-Flow")
        self.assertNotIn("tags", delta)

    def test_a_board_without_facets_has_none(self):
        bench = dict(self.bench, filters=["year"])
        out = bl.build_benchmark(bench, self.cfg, {"by_arxiv": {}, "by_title": {}})
        self.assertEqual(out["facets"], {})
        self.assertNotIn("facets", out["coverage"])
        self.assertTrue(all("tags" not in e for e in out["entries"]))


class SupervisionRuleTests(unittest.TestCase):
    def test_name_rule_needs_unambiguous_words(self):
        rule = te.supervision_name_rule
        self.assertEqual(rule("Demo-Flow unsupervised"), "unsupervised")
        self.assertEqual(rule("Demo-Flow Unsupervised track. Feed-forward SSL on av2 only"), "unsupervised")
        self.assertEqual(rule("Demo-Flow (self-supervised)"), "unsupervised")
        self.assertEqual(rule("Demo-Flow supervised on four datasets"), "supervised")
        self.assertEqual(rule("Demo-Flow test-time optimization baseline"), "test_time_opt")
        self.assertIsNone(rule("Demo-Flow"))
        self.assertIsNone(rule("Demo-Flow semi-supervised"))
        self.assertIsNone(rule("Demo-Flow weakly supervised"))
        self.assertIsNone(rule("self-supervised pre-training, then supervised fine-tuning"))  # both: ambiguous
        self.assertIsNone(rule(""))

    def test_quotes_must_occur_in_the_text(self):
        text = "We  train\nour model with’ ground-truth flow."
        self.assertTrue(te.quote_in_text("we train our model with' ground‐truth flow", text))
        self.assertFalse(te.quote_in_text("we train our model with pseudo-labels", text))
        self.assertFalse(te.quote_in_text("we train", text))  # too short to prove anything

    def test_there_are_no_keyword_rules_that_judge_a_models_answer(self):
        # what a paper says is the model's call; the code keeps no list of words that second-guesses it
        for gone in ("supervision_check", "future_check", "future_name_rule", "OWN_RE", "OTHERS_RE", "OFFLINE_RE", "ONLINE_RE"):
            self.assertFalse(hasattr(te, gone), gone)
        for facet in te.SPECS.values():
            self.assertNotIn("check", facet)


class DecisionTests(unittest.TestCase):
    PAPER = {"title": "Demo-Flow: Fast Flow", "abstract": "We train Demo-Flow with ground-truth flow labels from the training set.", "body": ""}

    def ask(self, answer):
        calls = []

        def fake(prompt, model, tag):
            calls.append((prompt, model, tag))
            return answer, {"in": 1, "out": 1}
        fake.calls = calls
        return fake

    def test_accepted_answer_is_stored_with_its_quote(self):
        ask = self.ask({"value": "supervised", "quote": "We train Demo-Flow with ground-truth flow labels from the training set."})
        rec = te.decide("supervision", self.PAPER, "abstract", ask)
        self.assertEqual(rec["value"], "supervised")
        self.assertEqual((rec["text"], rec["v"]), ("abstract", te.PROMPT_VERSION))
        self.assertNotIn("why", rec)
        self.assertEqual(ask.calls[0][1:], ("sonnet", "tag:supervision"))
        self.assertIn("TEXT:", ask.calls[0][0])
        self.assertIn("not for methods it compares with or cites", ask.calls[0][0])           # the judgement is asked for in the prompt

    def test_invented_quote_is_refused(self):
        rec = te.decide("supervision", self.PAPER, "abstract", self.ask({"value": "supervised", "quote": "The model is trained with ground-truth labels only."}))
        self.assertIsNone(rec["value"])
        self.assertEqual(rec["why"], "quote is not in the text")

    def test_unclear_and_unusable_answers_leave_the_paper_untagged(self):
        self.assertEqual(te.decide("supervision", self.PAPER, "abstract", self.ask({"value": "unclear", "quote": ""}))["why"], "model says unclear")
        self.assertEqual(te.decide("supervision", self.PAPER, "abstract", self.ask({"value": "whatever", "quote": "x"}))["why"], "unexpected value")
        self.assertIn("no usable answer", te.decide("supervision", self.PAPER, "abstract", self.ask(None))["why"])

    def test_a_real_quote_is_enough_the_model_decides_what_it_means(self):
        paper = {"title": "Demo-Track: Fast Tracking", "abstract": "Demo-Track is run offline over the whole recorded sequence, so every frame sees the frames after it.", "body": ""}
        ask = self.ask({"value": "offline", "quote": "Demo-Track is run offline over the whole recorded sequence, so every frame sees the frames after it."})
        rec = te.decide("future_frames", paper, "abstract", ask)
        self.assertEqual(rec["value"], "offline")
        self.assertIn("only for later frames used as input at test time", ask.calls[0][0])       # what counts is spelled out for the model
        self.assertIn("training", ask.calls[0][0])

    def test_sentences_about_the_facet_are_picked_from_the_body(self):
        body = ("Intro text about driving. Filler sentence is about nothing. "
                "We train with ground-truth flow labels. Unrelated words here. The loss is supervised by ground-truth flow labels.")
        picked = te.select_sentences(body, te.SPECS["supervision"]["cues"])
        self.assertEqual(picked, ["We train with ground-truth flow labels.", "The loss is supervised by ground-truth flow labels."])
        self.assertEqual(te.select_sentences("", te.SPECS["supervision"]["cues"]), [])

    def test_text_shown_to_the_model_holds_title_abstract_and_picked_sentences(self):
        t = dict(self.PAPER, body="Plain intro. We train with ground-truth flow labels.")
        text = te.join_text(t)
        self.assertIn("Title: Demo-Flow: Fast Flow", text)
        self.assertIn("Abstract: We train Demo-Flow", text)
        self.assertIn("Sentences from the paper:\nWe train with ground-truth flow labels.", text)
        self.assertNotIn("Plain intro", text)


class EntryTagTests(unittest.TestCase):
    CACHES = {"supervision": {"2401.00002": {"value": "supervised"}, "2401.00003": {"value": None, "why": "model says unclear"}}}

    def test_precedence_is_own_tags_then_name_then_paper(self):
        f = ["supervision"]
        self.assertEqual(te.entry_tags(entry("X", tags={"supervision": "supervised"}, methodology="Unsupervised track."), f, self.CACHES), {"supervision": "supervised"})
        self.assertEqual(te.entry_tags(entry("X unsupervised", arxiv="2401.00002"), f, self.CACHES), {"supervision": "unsupervised"})
        self.assertEqual(te.entry_tags(entry("X", arxiv="2401.00002"), f, self.CACHES), {"supervision": "supervised"})

    def test_undecided_papers_and_missing_ids_give_no_tag(self):
        f = ["supervision"]
        self.assertEqual(te.entry_tags(entry("X", arxiv="2401.00003"), f, self.CACHES), {})
        self.assertEqual(te.entry_tags(entry("X"), f, self.CACHES), {})
        self.assertEqual(te.entry_tags(entry("X", arxiv="2499.99999"), f, self.CACHES), {})

    def test_only_a_papers_own_method_takes_the_paper_decision(self):
        f = ["supervision"]
        self.assertEqual(te.entry_tags(entry("X", "2401.00002", source="paper", own_row=False), f, self.CACHES, "extracted"), {})
        self.assertEqual(te.entry_tags(entry("X", "2401.00002", source="paper", own_row=True), f, self.CACHES, "extracted"), {"supervision": "supervised"})
        self.assertEqual(te.entry_tags(entry("X", "2401.00002", source="pwc"), f, self.CACHES, "aggregator"), {})

    def test_facets_without_rules_take_only_tags_the_source_carries(self):
        self.assertEqual(te.entry_tags(entry("X", tags={"privileged": "yes", "extra": "1"}), ["privileged"], {}), {"privileged": "yes"})

    def test_attach_reads_the_cache_file(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(te, "DATA", Path(d)):
                te.save_cache("supervision", {"2401.00002": {"value": "supervised"}})
                self.assertEqual(te.load_cache("supervision")["2401.00002"]["value"], "supervised")
                per_source = {"official": [entry("X", "2401.00002"), entry("Y")]}
                te.attach(per_source, ["supervision"], {"official": {"kind": "official"}})
                self.assertEqual([e["tags"] for e in per_source["official"]], [{"supervision": "supervised"}, {}])
                self.assertEqual(te.load_cache("privileged"), {})


class PaperTextTests(unittest.TestCase):
    def test_corpus_abstract_is_cut_out_of_the_big_file(self):
        papers = [
            {"title": "Other", "abstract": "No.", "arxiv_url": None},
            {"title": "Demo-Flow: Fast Flow", "abstract": "It is trained on {braces} and \"quotes\".", "arxiv_url": "https://arxiv.org/abs/2401.00002"},
            {"title": "Third", "abstract": None, "arxiv_url": "https://arxiv.org/abs/2401.00009"}]
        with tempfile.TemporaryDirectory() as d:
            corpus = Path(d) / "papers_full.json"
            corpus.write_text(json.dumps(papers, indent=2), encoding="utf-8")
            with mock.patch.object(te, "CORPUS", corpus):
                got = te.corpus_records(["2401.00002", "2401.00009", "2499.00000"])
        self.assertEqual(got, {"2401.00002": {"title": "Demo-Flow: Fast Flow", "abstract": "It is trained on {braces} and \"quotes\"."}})

    def test_html_cache_wins_over_the_abstract_and_drops_the_repeated_abstract(self):
        abstract = "We propose Demo-Flow, a flow model trained with ground-truth labels in the abstract text."
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "2401.00002.json").write_text(json.dumps({"title": "Demo-Flow: Fast", "abstract": abstract, "body": abstract + " Intro starts here.", "tables": []}), encoding="utf-8")
            with mock.patch.object(te, "TABLES", Path(d)):
                t, kind = te.paper_text("2401.00002", corpus={})
                none_t, none_kind = te.paper_text("2401.00004", corpus={})
        self.assertEqual(kind, "html")
        self.assertEqual(t["body"], "Intro starts here.")
        self.assertEqual((none_t, none_kind), (None, None))

    def test_abstract_is_the_fallback(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(te, "TABLES", Path(d)), mock.patch.object(te, "HTML_DIR", Path(d)):
            t, kind = te.paper_text("2401.00002", corpus={"2401.00002": {"title": "T", "abstract": "A"}})
        self.assertEqual((kind, t["abstract"], t["body"]), ("abstract", "A", ""))


class PageFilesTests(unittest.TestCase):
    """Static guards for the filter bar: one chevron, the helper script loaded before the page script."""

    def test_filter_bar_controls_share_one_chevron(self):
        css = (LB / "site" / "leaderboards.css").read_text(encoding="utf-8")
        html = (LB / "site" / "benchmark.html").read_text(encoding="utf-8")
        js = (LB / "site" / "benchmark.js").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"--chev:\s*url\(", css)), 1)
        self.assertIn(".btn.drop::after, .sel::after", css)
        for text in (html, js):
            self.assertNotIn("▾", text)       # no typed triangle next to the label
            self.assertNotIn("&#9662;", text)
        self.assertIn('<span class="sel"', html)  # the native select sits in the wrapper that draws the chevron

    def test_helper_script_is_loaded_before_the_page_script(self):
        html = (LB / "site" / "benchmark.html").read_text(encoding="utf-8")
        self.assertLess(html.index("facets.js"), html.index("benchmark.js"))


class FacetsJsTests(unittest.TestCase):
    def test_node_tests_pass(self):
        script = LB / "tests" / "facets.test.js"
        try:
            r = subprocess.run(["node", str(script)], capture_output=True, text=True, timeout=60)
        except (FileNotFoundError, OSError):
            self.skipTest("node is not installed")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


class NotComparableTests(unittest.TestCase):
    def test_ground_truth_inputs_are_kept_out_of_the_default_and_marked_as_a_caveat(self):
        shared = bl.load_facets()
        _, facets = bl.resolve_facets({"id": "b", "filters": ["privileged"]}, shared)
        self.assertEqual(facets["privileged"]["hidden_by_default"], ["yes"])
        self.assertEqual(facets["privileged"]["caveats"], {"yes": "Oracle inputs"})

    def test_test_time_tricks_are_a_caveat_but_stay_in_the_default(self):
        shared = bl.load_facets()
        _, facets = bl.resolve_facets({"id": "b", "filters": ["test_time"]}, shared)
        self.assertIn("tta", facets["test_time"]["caveats"])
        self.assertNotIn("hidden_by_default", facets["test_time"])


class FutureFramesTests(unittest.TestCase):
    def test_future_frames_have_no_name_rule(self):
        self.assertIsNone(te.name_rule("future_frames", "Sparse4D-v3-offline"))      # the reader and the paper question decide, not a word in the name
        self.assertIn("name_rule", te.SPECS["supervision"])

    def test_the_facet_is_a_caveat_and_stays_in_the_default(self):
        shared = bl.load_facets()
        _, facets = bl.resolve_facets({"id": "b", "filters": ["future_frames"]}, shared)
        self.assertNotIn("hidden_by_default", facets["future_frames"])
        self.assertEqual(facets["future_frames"]["caveats"], {"offline": "Uses future frames"})

    def test_waymo_and_tracking_boards_have_the_filter(self):
        cfg = {b["id"]: b for b in json.loads(bl.CONFIG.read_text(encoding="utf-8"))["benchmarks"]}
        for bid in ("waymo-detection", "waymo-3d-mot", "waymo-segmentation", "kitti-3d-mot", "nuscenes-tracking"):
            self.assertIn("future_frames", cfg[bid]["filters"] + [f if isinstance(f, str) else f.get("id") for f in cfg[bid].get("facets", [])], bid)


if __name__ == "__main__":
    unittest.main()
