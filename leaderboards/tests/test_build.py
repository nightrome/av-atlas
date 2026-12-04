import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build as bl  # noqa: E402

BENCH = {
    "id": "toy-detection", "dataset": "Toy", "task": "detection", "primary_metric": "score",
    "metrics": [
        {"id": "score", "label": "Score", "direction": "higher", "unit": "fraction", "decimals": 3, "pwc": ["Score"]},
        {"id": "err", "label": "Err", "direction": "lower", "unit": "m", "decimals": 3, "pwc": ["Err"]},
    ],
}
SOURCE_DEFS = {
    "official": {"label": "Official", "kind": "official"},
    "agg": {"label": "Aggregator", "kind": "aggregator"},
}
ATLAS = {"by_arxiv": {}, "by_title": {}}


def ent(source, name, split="test", arxiv=None, **values):
    return {"source": source, "name": name, "date": "2025-01-01", "paper_url": None, "arxiv_id": arxiv, "code_url": None,
            "affiliation": None, "split": split, "modality": [], "external_data": None, "map_data": None,
            "values": values, "notes": set(), "source_url": None}


def merge(official, agg):
    return bl.merge_sources(BENCH, {"official": official, "agg": agg}, SOURCE_DEFS)


class HelperTests(unittest.TestCase):
    def test_names_ignore_case_symbols_and_brackets(self):
        self.assertEqual(bl.norm_name("Method-A (Tiny)"), bl.norm_name("method a"))
        self.assertNotEqual(bl.norm_name("Method A"), bl.norm_name("Method B"))

    def test_arxiv_id_from_links(self):
        self.assertEqual(bl.arxiv_of("https://arxiv.org/pdf/2403.07284.pdf"), "2403.07284")
        self.assertEqual(bl.arxiv_of("https://example.org/paper"), None)

    def test_percent_is_converted_and_noted(self):
        notes = set()
        self.assertAlmostEqual(bl.normalise_value(BENCH["metrics"][0], "75.6", notes), 0.756)
        self.assertIn("percent_to_fraction", notes)
        notes = set()
        self.assertAlmostEqual(bl.normalise_value(BENCH["metrics"][1], 12.5, notes), 12.5)
        self.assertFalse(notes)

    def test_a_metric_can_name_its_own_percent_limit(self):
        absrel = {"id": "absrel", "unit": "score", "percent_above": 1.5}
        notes = set()
        self.assertAlmostEqual(bl.normalise_value(absrel, "4.21", notes), 0.0421)      # printed in percent
        self.assertIn("percent_to_fraction", notes)
        notes = set()
        self.assertAlmostEqual(bl.normalise_value(absrel, 0.039, notes), 0.039)        # already a fraction
        self.assertFalse(notes)
        mate = {"id": "mate", "unit": "m", "percent_above": 5}
        self.assertAlmostEqual(bl.normalise_value(mate, 24.1, set()), 0.241)
        self.assertAlmostEqual(bl.normalise_value(mate, 0.62, set()), 0.62)
        self.assertAlmostEqual(bl.normalise_value({"id": "x", "unit": "score"}, 24.1, set()), 24.1)    # no limit, nothing converted

    def test_a_percent_metric_printed_as_a_fraction_is_scaled_up(self):
        hd = {"id": "hdscore", "unit": "score", "fraction_up_to": 1.0}
        notes = set()
        self.assertAlmostEqual(bl.normalise_value(hd, 0.361, notes), 36.1)
        self.assertIn("fraction_to_percent", notes)
        notes = set()
        self.assertAlmostEqual(bl.normalise_value(hd, 46.6, notes), 46.6)
        self.assertAlmostEqual(bl.normalise_value(hd, 2.4, notes), 2.4)               # a low score stays what it is
        self.assertFalse(notes)
        self.assertIsNone(bl.normalise_value(hd, None, notes))

    def test_agreement_allows_rounding_only(self):
        score = BENCH["metrics"][0]
        self.assertTrue(bl.agree(score, 0.7612, 0.761))
        self.assertFalse(bl.agree(score, 0.745, 0.750))

    def test_ours_is_dropped_from_names(self):
        self.assertEqual(bl.clean_name("Method A (Ours) 4f"), "Method A 4f")
        self.assertEqual(bl.clean_name("Ours"), "")
        self.assertEqual(bl.clean_name("Method A"), "Method A")

    def test_placeholder_names_are_noise(self):
        self.assertTrue(bl.is_placeholder_name("Ours"))
        self.assertFalse(bl.is_placeholder_name("Method A"))

    def test_split_is_read_from_the_method_text(self):
        self.assertEqual(bl.split_from_text("official nuScenes test split", None), "test")
        self.assertEqual(bl.split_from_text("reported on the validation set", None), "val")
        self.assertEqual(bl.split_from_text("", "val"), "val")
        self.assertEqual(bl.split_from_text("", None), "unknown")

    def test_rows_of_one_paper_that_share_the_start_of_their_name_become_variants_of_one_method(self):
        def rows(paper, *names):
            return [{"method": n, "arxiv_id": paper, "split": "val", "values": {}} for n in names]
        entries = (rows("2307.09472", "GroupLane-Res18", "GroupLane-Res50", "GroupLane-CN-B")
                   + rows("2406.16072", "DV-3DLane-Large", "DV-3DLane-Base")
                   + rows("2404.01064", "Pro3D w/ BEVSpread", "Pro3D w/ BEVHeight")
                   + rows("2412.16889", "Anchor3DLane++ (R50)†", "Anchor3DLane++ (R18+SE)", "Anchor3DLane++")
                   + rows("2301.02371", "Anchor3DLane", "Anchor3DLane-T†")
                   # not variants: other words after the start, a generic start, two papers, one name
                   + rows("2501.00001", "MinkUnet", "OACNNs", "Octformer")
                   + rows("2501.00002", "ViT-L", "ViT-B")
                   + rows("2501.00003", "Alpha-A") + rows("2501.00004", "Alpha-B")
                   + rows("2501.00005", "Same", "Same"))
        bl.group_siblings(entries)
        got = [(e["method"], e.get("setup")) for e in entries]
        self.assertEqual(got[:3], [("GroupLane", "Res18"), ("GroupLane", "Res50"), ("GroupLane", "CN-B")])
        self.assertEqual(got[3:5], [("DV-3DLane", "Large"), ("DV-3DLane", "Base")])
        self.assertEqual(got[5:7], [("Pro3D", "w/ BEVSpread"), ("Pro3D", "w/ BEVHeight")])
        self.assertEqual(got[7:10], [("Anchor3DLane++", "R50"), ("Anchor3DLane++", "R18+SE"), ("Anchor3DLane++", None)])
        self.assertEqual(got[10:12], [("Anchor3DLane", None), ("Anchor3DLane", "T")])   # another paper: a method of its own
        self.assertEqual([m for m, _ in got[12:]], ["MinkUnet", "OACNNs", "Octformer", "ViT-L", "ViT-B", "Alpha-A", "Alpha-B", "Same", "Same"])

    def test_notes_and_labels_start_with_a_capital_unless_the_first_word_is_a_spelling_of_its_own(self):
        self.assertEqual(bl.capfirst("table S4.T1, row 9"), "Table S4.T1, row 9")
        self.assertEqual(bl.capfirst("mean average precision"), "Mean average precision")
        self.assertEqual(bl.capfirst("ensemble"), "Ensemble")
        self.assertEqual(bl.capfirst("w/ TTA"), "W/ TTA")
        for kept in ("nuScenes official test split", "mIoU on the fog images.", "arXiv v1", "3D average precision", "Already"):
            self.assertEqual(bl.capfirst(kept), kept)
        self.assertIsNone(bl.capfirst(None))
        self.assertEqual(bl.capfirst_parts("ensemble · table S4.T3, row 14"), "Ensemble · Table S4.T3, row 14")

    def test_the_card_of_a_board_counts_the_rows_its_page_lists_before_a_filter_is_touched(self):
        named = {"paper_url": "https://arxiv.org/abs/2401.00001"}
        bare = {"method": "team_x"}                                                           # no paper and no code
        off = bl.default_off([named, bare], {})
        self.assertTrue(bl.listed_by_default(named, off))
        self.assertTrue(bl.listed_by_default({"code_url": "https://github.com/a/b"}, off))
        self.assertFalse(bl.listed_by_default(bare, off))
        facets = {"privileged": {"hidden_by_default": ["yes"]}}
        rows = [dict(named, tags={"privileged": "yes"}), dict(named, tags={"privileged": "no"}), named]
        off = bl.default_off(rows, facets)
        self.assertFalse(bl.listed_by_default(rows[0], off))
        self.assertTrue(bl.listed_by_default(rows[1], off))
        self.assertTrue(bl.listed_by_default(rows[2], off))

    def test_a_filter_whose_every_option_would_be_left_out_starts_with_all_of_them(self):
        # as LBFacets.defaultAtoms: a board where nothing names a paper or code lists everything
        rows = [{"method": "team_a"}, {"method": "team_b"}]
        self.assertEqual(bl.default_off(rows, {}), {})
        self.assertEqual(bl.listed_count(rows, rows, {}), 2)
        only_yes = [{"paper_url": "u", "tags": {"privileged": "yes"}}]
        self.assertNotIn("privileged", bl.default_off(only_yes, {"privileged": {"hidden_by_default": ["yes"]}}))

    def test_the_card_counts_one_row_for_the_variants_of_a_method(self):
        rows = [{"method": "Foo", "setup": "Ensemble", "split": "test", "arxiv_id": "2401.00001"},
                {"method": "Foo", "setup": "w/ TTA", "split": "test", "arxiv_id": "2401.00001"},
                {"method": "foo", "split": "val", "arxiv_id": "2401.00001"},                      # another split: another row
                {"method": "Foo", "split": "test", "arxiv_id": "2401.00002"},                     # another paper: another row
                {"method": "team_x", "split": "test"}]                                           # no paper, no code: not listed
        self.assertEqual(bl.listed_count(rows, rows, {}), 3)

    def test_a_task_is_shown_in_title_case(self):
        shown = {
            "novel view synthesis": "Novel View Synthesis",
            "closed-loop driving": "Closed-Loop Driving",
            "Closed-loop driving": "Closed-Loop Driving",
            "end-to-end planning": "End-to-End Planning",
            "online mapping and lane topology reasoning": "Online Mapping and Lane Topology Reasoning",
            "LiDAR scene flow (five datasets)": "LiDAR Scene Flow (Five Datasets)",
            "Scenario mining, temporal track": "Scenario Mining, Temporal Track",
            "3D multi-object tracking": "3D Multi-Object Tracking",
            "BEV future instance prediction": "BEV Future Instance Prediction",
            "online vectorized HD map construction": "Online Vectorized HD Map Construction",
            "monocular 3d object detection": "Monocular 3D Object Detection",
            "LiDAR semantic segmentation (val)": "LiDAR Semantic Segmentation (Val)",
        }
        for raw, want in shown.items():
            self.assertEqual(bl.display_task(raw), want, raw)

    def test_every_task_of_the_config_is_shown_in_one_spelling(self):
        import json
        cfg = json.loads(bl.CONFIG.read_text(encoding="utf-8"))
        shown = {}
        for b in cfg["benchmarks"]:
            shown.setdefault(bl.display_task(b["task"]).lower(), set()).add(bl.display_task(b["task"]))
            words = [w for w in bl.display_task(b["task"]).replace("-", " ").split() if w.strip("(),").lower() not in bl.SMALL_WORDS]
            self.assertTrue(all(w.strip("(),")[0].isupper() or w.strip("(),")[0].isdigit() for w in words), b["task"])
        self.assertTrue(all(len(v) == 1 for v in shown.values()), shown)      # "Closed-loop driving" and "closed-loop driving" are one task

    def test_a_board_needs_enough_papers_and_methods_to_be_revealed(self):
        def board(entries, hidden=False):
            return {"entries": entries, "hidden": hidden, "default_split": "test"}
        paper = lambda i, m="A": {"arxiv_id": f"2501.{i:05d}", "method": m, "split": "test"}
        four = [paper(i) for i in range(bl.MIN_PAPERS - 1)]
        self.assertFalse(bl.reveal(board(four))["revealed"])
        self.assertEqual(bl.reveal(board(four))["paper_count"], bl.MIN_PAPERS - 1)
        self.assertTrue(bl.reveal(board(four + [paper(99)]))["revealed"])
        self.assertTrue(bl.reveal(board(four + [paper(99)]))["paper_count"] == bl.MIN_PAPERS)
        # many rows of one paper are still one paper
        self.assertEqual(bl.paper_count([paper(1, "A"), paper(1, "B"), paper(1, "C")]), 1)
        # a row without a paper (official leaderboard) counts once per method name, and the same team twice counts once
        official = [{"method": "Team A"}, {"method": "team a"}, {"method": "Team B"}]
        self.assertEqual(bl.paper_count(official), 2)
        # a board that is part of another is never revealed on its own
        self.assertFalse(bl.reveal(board(four + [paper(99)], hidden=True))["revealed"])

    def test_a_board_whose_page_lists_few_methods_is_thin_and_not_revealed(self):
        papers = [{"arxiv_id": f"2501.{i:05d}", "method": "A", "split": "test"} for i in range(bl.MIN_PAPERS)]
        # five papers, but the page lists their rows for other splits than the one it opens on, and a bare team entry
        thin = papers[:2] + [dict(p, split="val") for p in papers[2:]] + [{"method": "Team", "split": "test"}]
        r = bl.reveal({"entries": thin, "default_split": "test"})
        self.assertEqual((r["paper_count"], r["listed_methods"], r["revealed"]), (bl.MIN_PAPERS + 1, 2, False))
        r = bl.reveal({"entries": papers, "default_split": "test"})
        self.assertEqual((r["listed_methods"], r["revealed"]), (bl.MIN_PAPERS, True))

    def test_the_rows_of_a_folded_board_are_added_without_repeating_a_row_the_board_has(self):
        import json
        import tempfile
        row = lambda name, table, r, split="val": {"name": name, "split": split, "paper_url": "https://arxiv.org/abs/2501.00001", "table": table, "row": r, "values": {"score": 0.5}}
        folded = [row("A", "S4.T1", 1), row("B", "S4.T1", 2), row("C", "S8.T2", 4)]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "old-board.paper.json").write_text(json.dumps(folded), encoding="utf-8")
            per_source, counts = {"paper": [row("A", "S4.T1", 1, "test")]}, {"paper": 1}
            with mock.patch.object(bl, "RAW", Path(tmp)), mock.patch.dict(bl.READERS, {"paper": lambda bench, spec, raw: raw}):
                bl.add_folded_board({"sources": {}}, "old-board", per_source, counts)
        # the first row is the same table row as one the board has; the other two are new
        self.assertEqual([r["name"] for r in per_source["paper"]], ["A", "B", "C"])
        self.assertEqual(counts["paper"], 3)


class MergeTests(unittest.TestCase):
    def test_same_paper_is_merged_across_sources(self):
        merged = merge([ent("official", "Method A", arxiv="2501.00001", score=0.7)],
                       [ent("agg", "Method A (large)", arxiv="2501.00001", score=0.7)])
        self.assertEqual(len(merged), 1)
        self.assertEqual(set(merged[0]["by_source"]), {"official", "agg"})

    def test_different_splits_are_never_merged(self):
        merged = merge([ent("official", "Method A", split="test", score=0.7)],
                       [ent("agg", "Method A", split="val", score=0.8)])
        self.assertEqual(len(merged), 2)

    def test_unknown_split_may_join_a_known_one(self):
        merged = merge([ent("official", "Method A", split="test", score=0.7)],
                       [ent("agg", "Method A", split="unknown", score=0.7)])
        self.assertEqual(len(merged), 1)

    def test_one_official_entry_takes_at_most_one_aggregator_row(self):
        merged = merge([ent("official", "Method A", score=0.7)],
                       [ent("agg", "Method A", score=0.7), ent("agg", "Method A", score=0.5)])
        self.assertEqual(len(merged), 2)

    def test_nearest_value_wins_when_names_repeat(self):
        merged = merge([ent("official", "Method A", score=0.60), ent("official", "Method A", score=0.70)],
                       [ent("agg", "Method A", score=0.701)])
        joined = [m for m in merged if len(m["by_source"]) == 2][0]
        self.assertEqual(joined["base"]["values"]["score"], 0.70)


class EntryTests(unittest.TestCase):
    def build(self, official, agg):
        merged = merge(official, agg)
        return [bl.build_entry(BENCH, m, SOURCE_DEFS, ATLAS) for m in merged]

    def test_disagreement_is_flagged_and_keeps_both_values(self):
        e = self.build([ent("official", "Method A", score=0.745)], [ent("agg", "Method A", score=0.750)])[0]
        self.assertTrue(any(f["code"] == "value_mismatch" for f in e["flags"]))
        self.assertFalse(e["values"]["score"]["agree"])
        self.assertEqual(e["values"]["score"]["by"], {"official": 0.745, "agg": 0.750})
        self.assertEqual(e["values"]["score"]["from"], "official")

    def test_agreeing_sources_raise_no_mismatch(self):
        e = self.build([ent("official", "Method A", score=0.7, err=0.2)], [ent("agg", "Method A", score=0.7)])[0]
        self.assertFalse(any(f["code"] == "value_mismatch" for f in e["flags"]))
        self.assertEqual([s["id"] for s in e["sources"]], ["official", "agg"])

    def test_official_value_is_shown_first(self):
        e = self.build([ent("official", "Method A", score=0.700)], [ent("agg", "Method A", score=0.7004)])[0]
        self.assertEqual(e["values"]["score"]["v"], 0.700)

    def test_unknown_split_and_missing_paper_are_flagged(self):
        e = self.build([], [ent("agg", "Method B", split="unknown", score=0.5)])[0]
        codes = {f["code"] for f in e["flags"]}
        self.assertIn("split_not_stated", codes)
        self.assertIn("no_paper", codes)

    def test_atlas_paper_is_linked_by_arxiv_id(self):
        atlas = {"by_arxiv": {"2501.00001": {"title": "A Paper"}}, "by_title": {}}
        merged = merge([ent("official", "Method A", arxiv="2501.00001", score=0.7)], [])
        e = bl.build_entry(BENCH, merged[0], SOURCE_DEFS, atlas)
        self.assertEqual(e["atlas_title"], "A Paper")


class RankTests(unittest.TestCase):
    def entries(self, scores, split="test"):
        return [{"split": split, "date": "2025-01-0%d" % (i + 1), "values": {"score": {"v": v}}} for i, v in enumerate(scores)]

    def test_higher_is_better_ranks_descending_with_ties(self):
        rows = self.entries([0.5, 0.7, 0.7, 0.6])
        kept, counts = bl.rank_entries(BENCH, rows)
        self.assertEqual([e["rank"] for e in kept], [1, 1, 3, 4])
        self.assertEqual(counts, {"test": 4})

    def test_lower_is_better_ranks_ascending(self):
        bench = dict(BENCH, primary_metric="err")
        rows = [{"split": "test", "date": None, "values": {"err": {"v": v}}} for v in (0.5, 0.2, 0.9)]
        kept, _ = bl.rank_entries(bench, rows)
        self.assertEqual([e["values"]["err"]["v"] for e in kept], [0.2, 0.5, 0.9])

    def test_splits_are_ranked_separately_and_cut_at_top_n(self):
        old = bl.TOP_N
        bl.TOP_N = 2
        try:
            rows = self.entries([0.1, 0.2, 0.3]) + self.entries([0.9], split="val")
            kept, counts = bl.rank_entries(BENCH, rows)
        finally:
            bl.TOP_N = old
        self.assertEqual(sum(1 for e in kept if e["split"] == "test"), 2)
        self.assertEqual(counts, {"test": 3, "val": 1})
        self.assertEqual([e["rank"] for e in kept if e["split"] == "val"], [1])


class ReaderTests(unittest.TestCase):
    def test_paperswithcode_rows_are_grouped_and_percent_converted(self):
        raw = {"results": [
            {"paper_id": "1", "model_name": "Method A", "metrics": {"Score": 0.7}, "methodology": "official test split"},
            {"paper_id": "1", "model_name": "Method A†", "metrics": {"Err": "0.25"}, "methodology": ""},
            {"paper_id": "2", "model_name": "Ours", "metrics": {"Score": 0.9}},
            {"paper_id": "3", "model_name": "Method C", "metrics": {"Score": "61.5"}},
        ]}
        out = bl.entries_pwc(BENCH, {}, raw)
        names = sorted(e["name"] for e in out)
        self.assertEqual(names, ["Method A", "Method C"])
        a = next(e for e in out if e["name"] == "Method A")
        self.assertEqual(a["values"], {"score": 0.7, "err": 0.25})
        self.assertEqual(a["split"], "test")
        c = next(e for e in out if e["name"] == "Method C")
        self.assertAlmostEqual(c["values"]["score"], 0.615)
        self.assertEqual(c["split"], "unknown")

    def test_official_entries_follow_the_configured_paths(self):
        spec = {"split": "test", "name": "meta.name", "date": "meta.when", "paper_url": "meta.url", "project_url": "meta.code",
                "affiliation": "meta.org", "flags": {"camera": "meta.cam", "lidar": "meta.lid", "radar": "meta.rad", "map_data": "meta.map", "external_data": "meta.ext"},
                "metrics": {"score": "res.s", "err": "res.deep.e"}}
        raw = [{"meta": {"name": "Method A", "when": "2025-02-03T10:00:00", "url": "https://arxiv.org/abs/2502.00001", "code": "n/a", "org": "Some Lab",
                         "cam": True, "lid": True, "rad": False, "map": False, "ext": True},
                "res": {"s": 0.8, "deep": {"e": 0.3}}}]
        out = bl.entries_nuscenes_org(BENCH, spec, raw)
        self.assertEqual(len(out), 1)
        e = out[0]
        self.assertEqual((e["name"], e["date"], e["arxiv_id"]), ("Method A", "2025-02-03", "2502.00001"))
        self.assertEqual(e["modality"], ["camera", "lidar"])
        self.assertIsNone(e["code_url"])
        self.assertEqual(e["values"], {"score": 0.8, "err": 0.3})


class FirstReleaseTests(unittest.TestCase):
    defs = {"nuscenes_org": {"kind": "official", "label": "nuScenes.org"}, "paper": {"kind": "extracted", "label": "Paper tables"},
            "pwc": {"kind": "aggregator", "label": "Papers with Code"}}

    def test_arxiv_day_and_earliest_source_come_first(self):
        by = {"nuscenes_org": {"date": "2024-09-30"}, "paper": {"date": "2024-08-01"}}
        out = bl.first_release("2408.00001", by, ["nuscenes_org", "paper"], self.defs, {"2408.00001": "2024-08-12"})
        self.assertEqual([x["date"] for x in out], ["2024-08-12", "2024-09-30"])
        self.assertEqual(out[0]["label"], "arXiv v1")

    def test_paper_month_is_used_only_without_an_exact_arxiv_day(self):
        by = {"paper": {"date": "2024-08-01"}}
        out = bl.first_release("2408.00001", by, ["paper"], self.defs, {})
        self.assertEqual(out[0]["date"], "2024-08-01")
        self.assertIn("month", out[0]["label"])


class DefaultSplitTests(unittest.TestCase):
    def test_configured_split_wins_unless_another_has_twice_the_rows(self):
        kept = [{"split": "test"}] * 5 + [{"split": "unknown"}] * 8
        self.assertEqual(bl.default_split({"split": "test"}, kept), "test")
        kept = [{"split": "test"}] * 3 + [{"split": "unknown"}] * 8
        self.assertEqual(bl.default_split({"split": "test"}, kept), "unknown")


class ChartPointsTests(unittest.TestCase):
    def row(self, date, v, split="test", modality=None):
        return {"split": split, "date": date, "modality": modality or [], "values": {"m": {"v": v}}}

    def test_the_rows_the_page_plots_are_the_points(self):
        rows = [self.row("2020-01-01", 0.5, modality=["lidar", "camera"]), self.row("2021-01-01", 0.6),
                self.row("2021-02-01", 0.7, "val"), self.row(None, 0.9)]
        self.assertEqual(bl.chart_points(rows, "test", "m"), [["2020-01-01", 0.5, "camera+lidar"], ["2021-01-01", 0.6, "unknown"]])

    def test_rows_without_the_metric_are_left_out(self):
        rows = [self.row("2020-01-01", 0.5), {"split": "test", "date": "2020-02-01", "values": {}}]
        self.assertEqual(len(bl.chart_points(rows, "test", "m")), 1)

    def test_inputs_are_informative_only_when_the_methods_differ(self):
        cam, lid, none = {"modality": ["camera"]}, {"modality": ["camera", "lidar"]}, {}
        self.assertTrue(bl.inputs_informative([cam, lid, none]))
        self.assertFalse(bl.inputs_informative([cam, cam, none, none]))      # everyone camera, the rest unknown
        self.assertFalse(bl.inputs_informative([none, none]))
        self.assertFalse(bl.inputs_informative([]))

    def test_the_input_key_is_in_a_fixed_order(self):
        self.assertEqual(bl.modality_key(["radar", "camera"]), "camera+radar")
        self.assertEqual(bl.modality_key(["lidar", "camera", "radar"]), "camera+lidar+radar")
        self.assertEqual(bl.modality_key(["event"]), "event")
        self.assertEqual(bl.modality_key([]), "unknown")
        self.assertEqual(bl.modality_key(None), "unknown")


class UnionBoardTests(unittest.TestCase):
    def setUp(self):
        import json
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.old_out = bl.OUT
        bl.OUT = Path(self.tmp.name)

        def member(board, names):
            entries = [{"method": n, "split": "test", "rank": i + 1, "values": {"epdms": {"v": 90 - i}}, "arxiv_id": "2401.0000" + str(i)} for i, n in enumerate(names)]
            (bl.OUT / (board + ".json")).write_text(json.dumps({
                "id": board, "primary_metric": "epdms", "default_sort": "epdms", "default_split": "test", "metrics": [{"id": "epdms", "label": "EPDMS", "direction": "higher", "unit": "score"}],
                "filters": ["paper"], "facets": {}, "generated": "2026-12-01", "sources": {"pwc": {"label": "PwC", "entries": len(names)}},
                "coverage": {"entries_before_cut": len(names), "by_split": {"test": len(names)}, "in_several_sources": 1, "with_mismatch": 0},
                "entries": entries}), encoding="utf-8")
        member("m-a", ["A1", "A2", "A3"])
        member("m-b", ["B1", "B2"])
        self.bench = {"id": "u", "dataset": "Data", "task": "Task", "area": "Area", "family": "Fam",
                      "union_of": [{"board": "m-a", "variant": "a", "label": "Part A"}, {"board": "m-b", "variant": "b", "label": "Part B"}]}

    def tearDown(self):
        bl.OUT = self.old_out
        self.tmp.cleanup()

    def test_rows_of_the_members_are_tagged_with_their_variant_and_keep_their_rank(self):
        out = bl.build_union(self.bench)
        self.assertEqual([(e["method"], e["variant"], e["rank"]) for e in out["entries"]],
                         [("A1", "a", 1), ("A2", "a", 2), ("A3", "a", 3), ("B1", "b", 1), ("B2", "b", 2)])

    def test_the_first_member_is_the_default_and_the_variants_are_listed(self):
        out = bl.build_union(self.bench)
        self.assertEqual(out["default_variant"], "a")
        self.assertEqual([v["label"] for v in out["variants"]], ["Part A", "Part B"])
        self.assertEqual(out["sources"]["pwc"]["entries"], 5)
        self.assertEqual(out["coverage"]["by_split"], {"test": 5})

    def test_the_index_shows_the_default_variant_only(self):
        entry = bl.index_entry(bl.build_union(self.bench))
        self.assertEqual(entry["entries"], 3)
        self.assertEqual(entry["top"]["method"], "A1")
        self.assertEqual([v["id"] for v in entry["variants"]], ["a", "b"])

    def test_a_union_of_boards_that_were_not_built_is_nothing(self):
        self.assertIsNone(bl.build_union(dict(self.bench, union_of=[{"board": "missing", "variant": "x"}])))


class PwcSplitDatasetsTests(unittest.TestCase):
    BENCH = {"metrics": [{"id": "mmota", "unit": "percent", "pwc": ["mMOTA"]}]}

    def test_rows_of_two_split_datasets_stay_apart_and_keep_their_split(self):
        raw = {"results": [
            {"paper_id": "p1", "model_name": "Tracker", "metrics": {"mMOTA": 40.0}, "_split": "val", "paper_title": "T"},
            {"paper_id": "p1", "model_name": "Tracker", "metrics": {"mMOTA": 38.0}, "_split": "test", "paper_title": "T"},
            {"paper_id": "p2", "model_name": "Other", "metrics": {"mMOTA": 30.0}, "_split": "val"}]}
        rows = bl.entries_pwc(self.BENCH, {"default_split": "val"}, raw)
        got = sorted((r["name"], r["split"], r["values"]["mmota"]) for r in rows)
        self.assertEqual(got, [("Other", "val", 30.0), ("Tracker", "test", 38.0), ("Tracker", "val", 40.0)])


class NormalisedReaderTests(unittest.TestCase):
    BENCH = {"metrics": [{"id": "ds", "unit": "score"}, {"id": "rc", "unit": "fraction"}]}

    def test_rows_from_a_fetcher_become_entries_with_the_scale_put_right(self):
        raw = [{"name": "Team Alpha", "date": "2025-03-04", "split": "test", "values": {"ds": 61.2, "rc": 85.0, "other": 1},
                "paper_url": "https://arxiv.org/abs/2401.00001", "code_url": "https://github.com/x/y", "team": "T", "source_url": "https://example.org/board"},
               {"name": "No score", "values": {}}, {"name": "", "values": {"ds": 1.0}}]
        rows = bl.entries_normalised("carla_leaderboard")(self.BENCH, {}, raw)
        self.assertEqual(len(rows), 1)
        e = rows[0]
        self.assertEqual((e["source"], e["name"], e["split"], e["date"]), ("carla_leaderboard", "Team Alpha", "test", "2025-03-04"))
        self.assertEqual(e["values"], {"ds": 61.2, "rc": 0.85})                 # a percent printed for a fraction metric is divided by 100
        self.assertEqual((e["arxiv_id"], e["code_url"], e["affiliation"]), ("2401.00001", "https://github.com/x/y", "T"))
        self.assertIn("percent_to_fraction", e["notes"])

    def test_every_official_fetcher_source_has_a_reader(self):
        for sid in ("carla_leaderboard", "hf_competition", "once_benchmark", "smiyc", "idd", "vod", "evalai"):
            self.assertIn(sid, bl.READERS)


class CheckedLevelTests(unittest.TestCase):
    def test_two_agreeing_sources_corroborate(self):
        self.assertEqual(bl.checked_level(["paper", "aggregator"], True, False), "corroborated")
        self.assertEqual(bl.checked_level(["official", "paper"], True, False), "corroborated")

    def test_sources_that_disagree_do_not(self):
        self.assertEqual(bl.checked_level(["paper", "aggregator"], False, False), "listed")

    def test_a_table_that_matches_other_papers_corroborates_a_single_reading(self):
        self.assertEqual(bl.checked_level(["paper"], True, True), "corroborated")

    def test_one_leaderboard_entry_is_listed_and_one_paper_reading_is_single(self):
        self.assertEqual(bl.checked_level(["official"], True, False), "listed")
        self.assertEqual(bl.checked_level(["aggregator"], True, False), "listed")
        self.assertEqual(bl.checked_level(["paper"], True, False), "single")

    def test_the_paper_source_is_called_extracted_and_counts_as_a_paper(self):
        # the kind build.py gives the paper tables; once this was taken for a leaderboard and every paper reading showed as "listed"
        self.assertEqual(bl.checked_level(["extracted"], True, False), "single")
        self.assertEqual(bl.checked_level(["extracted"], True, True), "corroborated")
        self.assertEqual(bl.checked_level(["extracted", "official"], True, False), "corroborated")
        self.assertEqual(bl.checked_level(["extracted", "aggregator"], False, False), "listed")

    def test_the_filter_is_offered_only_when_entries_differ_in_level(self):
        self.assertTrue(bl.levels_informative([{"checked": "single"}, {"checked": "corroborated"}]))
        self.assertFalse(bl.levels_informative([{"checked": "single"}, {"checked": "single"}]))
        self.assertFalse(bl.levels_informative([]))

    def test_the_paper_entry_carries_the_anchor_flag(self):
        bench = {"metrics": [{"id": "m", "unit": "score"}]}
        e = bl.entries_paper(bench, {}, {"entries": [{"name": "Foo", "values": {"m": 1.0}, "anchored": True, "split": "val"}]})
        self.assertTrue(e[0]["anchored"])


class CleanNameTests(unittest.TestCase):
    def test_an_author_year_citation_after_a_name_is_dropped(self):
        self.assertEqual(bl.clean_name("DriveAdapter* (Jia et al., 2023a)"), "DriveAdapter*")
        self.assertEqual(bl.clean_name("TCP-traj w/o distill. (Wu et al., 2022)"), "TCP-traj w/o distill.")
        self.assertEqual(bl.clean_name("Hydra-MDP (ViT-L)"), "Hydra-MDP (ViT-L)")                 # a setup in brackets stays

    def test_what_removing_ours_leaves_in_brackets_is_tidied(self):
        self.assertEqual(bl.clean_name("AUGUstus (Ours, 3-step denoising)"), "AUGUstus (3-step denoising)")
        self.assertEqual(bl.clean_name("AUGUstus ( , 3-step denoising)"), "AUGUstus (3-step denoising)")
        self.assertEqual(bl.clean_name("Marigold V2 (depth, )"), "Marigold V2 (depth)")
        self.assertEqual(bl.clean_name("Cityscapes (Flat-Euc )"), "Cityscapes (Flat-Euc)")
        self.assertEqual(bl.clean_name("Foo (Ours)"), "Foo")
        self.assertEqual(bl.clean_name("Foo ()"), "Foo")

    def test_a_lone_plus_at_the_end_goes_but_a_plus_in_the_name_stays(self):
        self.assertEqual(bl.clean_name("DrivoR (+SimScale) +"), "DrivoR (+SimScale)")
        self.assertEqual(bl.clean_name("AutoMoT +"), "AutoMoT")
        self.assertEqual(bl.clean_name("DrivoR (+SimScale) + Ours"), "DrivoR (+SimScale)")
        self.assertEqual(bl.clean_name("DeepInteraction++"), "DeepInteraction++")
        self.assertEqual(bl.clean_name("DeepLabV3+"), "DeepLabV3+")

    def test_latex_leftovers_go(self):
        self.assertEqual(bl.clean_name(r"\rowcolorreportLightTint \texorpdfstring\pdfxform4SafeDriveVLA (CMD PDM-Lite)"), "SafeDriveVLA (CMD PDM-Lite)")

    def test_ours_alone_is_no_name(self):
        self.assertEqual(bl.clean_name("Ours"), "")
        self.assertEqual(bl.clean_name("(Ours)"), "")


class OtherRepositoriesTests(unittest.TestCase):
    def setUp(self):
        self._gh = dict(bl._GITHUB_LINKS)
        bl._GITHUB_LINKS.clear()
        bl._GITHUB_LINKS["2501.00001"] = {"checked": "2026-12-01", "candidates": [
            {"url": "https://github.com/lab/foo", "kind": "official", "stars": 100},
            {"url": "https://github.com/fan/foo", "kind": "community", "stars": 5},
            {"url": "https://github.com/dev/foo", "kind": "unclear", "stars": 9},
            {"url": "https://github.com/other/foo", "kind": "community", "stars": 40}]}

    def tearDown(self):
        bl._GITHUB_LINKS.clear()
        bl._GITHUB_LINKS.update(self._gh)

    def test_the_other_repositories_follow_the_one_shown_official_first(self):
        alt = bl.code_alternatives("2501.00001", "https://github.com/Lab/Foo")
        self.assertEqual([a["url"] for a in alt], ["https://github.com/dev/foo", "https://github.com/other/foo", "https://github.com/fan/foo"])

    def test_no_more_than_the_limit_and_nothing_for_an_unknown_paper(self):
        self.assertEqual(len(bl.code_alternatives("2501.00001", "https://github.com/lab/foo", limit=2)), 2)
        self.assertEqual(bl.code_alternatives("2501.99999", "https://github.com/lab/foo"), [])


class SetupSplitTests(unittest.TestCase):
    def test_the_last_bracket_group_is_the_setup(self):
        self.assertEqual(bl.split_setup("Hydra-MDP-C (256x1024 ViT-L)"), ("Hydra-MDP-C", "256x1024 ViT-L"))
        self.assertEqual(bl.split_setup("RoboDistill(L) (VoxelNet SAM 100.31M)"), ("RoboDistill(L)", "VoxelNet SAM 100.31M"))
        self.assertEqual(bl.split_setup("MetricTrail ((Stereo) w/ LC)"), ("MetricTrail", "(Stereo) w/ LC"))
        self.assertEqual(bl.split_setup("DrivoR (+SimScale)"), ("DrivoR", "+SimScale"))

    def test_a_name_without_brackets_stays_whole(self):
        self.assertEqual(bl.split_setup("DeepInteraction++"), ("DeepInteraction++", ""))
        self.assertEqual(bl.split_setup("TFv6"), ("TFv6", ""))

    def test_the_place_the_reader_added_is_not_part_of_the_name(self):
        self.assertEqual(bl.split_setup("TFv6 (360°) (table S4.T5 row 3)"), ("TFv6", "360°"))
        self.assertEqual(bl.split_setup("Foo (table S4.T5 row 3)"), ("Foo", ""))

    def test_a_row_that_removes_a_part_is_a_setup_of_the_method_in_its_bracket_or_of_the_papers_own_method(self):
        self.assertEqual(bl.split_setup("w/o dist. (SimLingo PDM-lite)"), ("SimLingo PDM-lite", "w/o dist."))
        self.assertEqual(bl.split_setup("w/ TFA", "Lift-Attend-Splat"), ("Lift-Attend-Splat", "w/ TFA"))
        self.assertEqual(bl.split_setup("w/ TFA"), ("w/ TFA", ""))                                  # no method to attach it to

    def test_training_data_runs_and_sizes_name_no_method(self):
        self.assertEqual(bl.split_setup("C+T+S+K+H", "FlowFormer"), ("FlowFormer", "C+T+S+K+H"))
        self.assertEqual(bl.split_setup("Run 2", "AlignDrive"), ("AlignDrive", "Run 2"))
        self.assertEqual(bl.split_setup("Tiny", "Foo"), ("Foo", "Tiny"))
        self.assertEqual(bl.split_setup("Average", "Foo"), ("Foo", "Average"))
        self.assertEqual(bl.split_setup("V", "Foo"), ("Foo", "V"))
        self.assertEqual(bl.split_setup("Run 2"), ("Run 2", ""))
        self.assertEqual(bl.split_setup("offl. (3D)", "FutrTrack"), ("FutrTrack", "offl. (3D)"))        # a label that only says offline or online
        self.assertEqual(bl.split_setup("MV2DFusion-e"), ("MV2DFusion", "ensemble"))                      # nuScenes submissions: "-e" is an ensemble
        self.assertEqual(bl.split_setup("SparseLIF-e"), ("SparseLIF", "ensemble"))
        self.assertEqual(bl.split_setup("Lift-Attend-Splat-e"), ("Lift-Attend-Splat", "ensemble"))
        self.assertEqual(bl.split_setup("FocalFormer3D-TTA"), ("FocalFormer3D", "TTA"))
        self.assertEqual(bl.split_setup("Re-e"), ("Re-e", ""))                                          # too short to be a name and a suffix
        self.assertEqual(bl.split_setup("SeFlow-av2 unsupervised"), ("SeFlow-av2", "unsupervised"))      # the AV2 scene flow track is not part of the name
        self.assertEqual(bl.split_setup("TrackCue + Seflow Unsupervised"), ("TrackCue + Seflow", "unsupervised"))
        self.assertEqual(bl.split_setup("Unsupervised"), ("Unsupervised", ""))                           # a label that is only the word stays as it is

    def test_citation_keys_leaked_from_tables_are_dropped(self):
        self.assertEqual(bl.clean_name("Sparse4Dv3 [lin2023sparse4d]"), "Sparse4Dv3")
        self.assertEqual(bl.clean_name("UniAD [12]"), "UniAD")
        self.assertEqual(bl.clean_name("Foo [1, 2]"), "Foo")
        self.assertEqual(bl.clean_name("Foo [Bar]"), "Foo [Bar]")                      # a bracket that is no citation stays


def paper_row(name, values, table="S4.T1", row=1, split="test", arxiv="2501.00001"):
    return {"name": name, "values": values, "table": table, "row": row, "split": split, "arxiv_id": arxiv}


class ShortTitleTests(unittest.TestCase):
    def test_the_first_words_of_a_title_stand_in_for_a_missing_name(self):
        self.assertEqual(bl.short_title(": Recipes for Training and Deploying World-Action Models"), "Recipes for Training and Deploying…")
        self.assertEqual(bl.short_title("A Short Title"), "A Short Title")
        self.assertEqual(bl.short_title(""), "")


class CollapseRepeatsTests(unittest.TestCase):
    def test_the_same_row_in_two_tables_of_one_paper_counts_once_and_the_main_table_wins(self):
        rows = [paper_row("Foo", {"a": 1.5, "b": 2.5}, "A1.T9", 4), paper_row("Foo", {"a": 1.5, "b": 2.5}, "S4.T1", 7)]
        out = bl.collapse_repeats(rows)
        self.assertEqual([(e["table"], e["row"]) for e in out], [("S4.T1", 7)])

    def test_a_clear_name_beats_a_label_that_names_no_method(self):
        rows = [paper_row("C (table A2.T14 row 1)", {"a": 1.0}, "A2.T14", 1), paper_row("FAMix (table S3.T2 row 16)", {"a": 1.0}, "S3.T2", 16)]
        out = bl.collapse_repeats(rows)
        self.assertEqual([e["name"] for e in out], ["FAMix (table S3.T2 row 16)"])
        rows = [paper_row("Run 1", {"a": 1.0}, "S4.T1"), paper_row("AlignDrive", {"a": 1.0}, "A1.T9")]
        self.assertEqual([e["name"] for e in bl.collapse_repeats(rows)], ["AlignDrive"])

    def test_a_stated_split_beats_unknown(self):
        rows = [paper_row("Foo", {"a": 1.0}, "S4.T1", 1, "unknown"), paper_row("Foo", {"a": 1.0}, "S4.T3", 1, "test")]
        out = bl.collapse_repeats(rows)
        self.assertEqual([(e["table"], e["split"]) for e in out], [("S4.T1", "test")])

    def test_different_values_other_splits_and_other_papers_stay(self):
        rows = [paper_row("Foo", {"a": 1.0}, row=1), paper_row("Foo", {"a": 2.0}, row=2),
                paper_row("Foo", {"a": 1.0}, "S4.T2", 1, "val"), paper_row("Foo", {"a": 1.0}, arxiv="2501.00002")]
        self.assertEqual(len(bl.collapse_repeats(rows)), 4)

    def test_one_printed_row_read_twice_is_one_row_with_the_values_of_both(self):
        rows = [paper_row("MMFN", {"ds": 22.8, "rc": 47.22}, "S4.T3", 1, "unknown"), paper_row("MMFN", {"ds": 22.8, "rc": 47.22, "ip": 0.63}, "S4.T3", 1, "test")]
        out = bl.collapse_repeats(rows)
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0]["split"], sorted(out[0]["values"])), ("test", ["ds", "ip", "rc"]))

    def test_a_copy_with_fewer_decimals_is_the_same_row(self):
        rows = [paper_row("BLUE", {"ds": 90.58, "sr": 76.18}, "S3.T1", 20), paper_row("BLUE", {"ds": 90.6}, "S5.T10", 10)]
        self.assertEqual([e["table"] for e in bl.collapse_repeats(rows)], ["S3.T1"])
        rows = [paper_row("BLUE", {"ds": 90.58}, "S3.T1", 20), paper_row("BLUE", {"ds": 90.9}, "S5.T10", 10)]
        self.assertEqual(len(bl.collapse_repeats(rows)), 2)


class CollapseAcrossPapersTests(unittest.TestCase):
    def test_a_method_with_identical_numbers_in_two_papers_is_one_row_of_the_earlier_paper(self):
        rows = [dict(paper_row("FFNet", {"a": 55.37, "b": 31.66}, arxiv="2311.01682"), date="2023-11-01"),
                dict(paper_row("FFNet", {"a": 55.37, "b": 31.66}, arxiv="2303.10552"), date="2023-03-01")]
        out = bl.collapse_across_papers(rows)
        self.assertEqual([e["arxiv_id"] for e in out], ["2303.10552"])

    def test_other_numbers_other_names_and_other_splits_stay(self):
        rows = [paper_row("FFNet", {"a": 55.37}, arxiv="2303.10552"), paper_row("FFNet", {"a": 55.4}, arxiv="2311.01682"),
                paper_row("FFNet-C1", {"a": 55.37}, arxiv="2311.01682"), paper_row("FFNet", {"a": 55.37}, split="val", arxiv="2401.00001")]
        self.assertEqual(len(bl.collapse_across_papers(rows)), 4)

    def test_a_stated_split_beats_unknown_in_the_row_that_stays(self):
        rows = [paper_row("Foo", {"a": 1.0}, split="unknown", arxiv="2301.00001"), paper_row("Foo", {"a": 1.0}, split="test", arxiv="2302.00001")]
        out = bl.collapse_across_papers(rows)
        self.assertEqual([(e["arxiv_id"], e["split"]) for e in out], [("2301.00001", "test")])


class PaperTitleTests(unittest.TestCase):
    def test_what_is_not_a_title_is_recognised(self):
        for text in ("1 Introduction", "Abstract", "II. RELATED WORK", "Copyright © 2026 IEEE. Personal use of this material is permitted.",
                     "0.80784 0.15686 0.72549S0.65882 0.18431 0.69412p", "", None, "12"):
            self.assertFalse(bl.looks_like_title(text), text)
        for text in ("DINOv3", "SpaRC: Sparse Radar-Camera Fusion for 3D Object Detection", "Is 3D Detection Really Solved?"):
            self.assertTrue(bl.looks_like_title(text), text)

    def test_the_metadata_title_replaces_one_that_is_not_a_title(self):
        with mock.patch.object(bl, "metadata_title", return_value="Unified Modeling of Lane Topology"):
            self.assertEqual(bl.paper_title("2605.08911", "Copyright © 2026 IEEE."), "Unified Modeling of Lane Topology")
            self.assertEqual(bl.paper_title("2605.08911", "A Real Title Of A Paper"), "A Real Title Of A Paper")
        with mock.patch.object(bl, "metadata_title", return_value=None):
            self.assertEqual(bl.paper_title("2605.08911", "1 Introduction"), "1 Introduction")       # nothing better is known


def built_row(method, values, table="S4.T1", row=1, split="test", arxiv="2501.00001"):
    return {"method": method, "values": values, "table": table, "row": row, "split": split, "arxiv_id": arxiv}


class ApplySetupsTests(unittest.TestCase):
    def test_method_and_setup_are_stored_apart(self):
        rows = [built_row("Hydra-MDP-C (256x1024 ViT-L)", {"a": 1}), built_row("Plain", {"a": 2}, arxiv="2501.00002")]
        bl.apply_setups(rows)
        self.assertEqual((rows[0]["method"], rows[0]["setup"]), ("Hydra-MDP-C", "256x1024 ViT-L"))
        self.assertEqual((rows[1]["method"], "setup" in rows[1]), ("Plain", False))

    def test_rows_that_would_still_read_the_same_say_which_row_they_are(self):
        rows = [built_row("TFv6 (360°)", {"a": 1}, "S4.T5", 8), built_row("TFv6 (360°)", {"a": 2}, "S4.T5", 6), built_row("TFv6 (140°)", {"a": 3}, "S4.T5", 7)]
        bl.apply_setups(rows)
        self.assertEqual([r["setup"] for r in rows], ["360° · Table S4.T5, row 8", "360° · Table S4.T5, row 6", "140°"])

    def test_a_footnote_symbol_alone_does_not_tell_two_rows_apart(self):
        rows = [built_row("MindDrive", {"a": 1}, "S4.T1", 27), built_row("MindDrive†", {"a": 2}, "S4.T1", 25)]
        bl.apply_setups(rows)
        self.assertEqual([r["setup"] for r in rows], ["Table S4.T1, row 27", "Table S4.T1, row 25"])

    def test_the_papers_own_name_goes_in_front_of_a_label_that_names_no_method(self):
        rows = [built_row("C+T", {"a": 1}, "S4.T1", 3)]
        bl.apply_setups(rows, {"2501.00001": "FlowFormer"})
        self.assertEqual((rows[0]["method"], rows[0]["setup"]), ("FlowFormer", "C+T"))

    def test_without_the_papers_own_name_the_papers_best_named_row_is_borrowed(self):
        rows = [built_row("AlignDrive", {"a": 3}, "S4.T1", 1), built_row("Run 2", {"a": 2}, "A1.T9", 2), built_row("Average", {"a": 1}, "A1.T9", 3)]
        bl.apply_setups(rows)
        self.assertEqual([(r["method"], r.get("setup", "")) for r in rows], [("AlignDrive", ""), ("AlignDrive", "Run 2"), ("AlignDrive", "Average")])


class SameResultVariantsTests(unittest.TestCase):
    def test_two_variants_of_one_method_with_the_same_result_are_one_row(self):
        rows = [paper_row("Foo (ViT-B)", {"a": 1.5, "b": 2.5}, "S4.T1", 3), paper_row("Foo (ViT-L)", {"a": 1.5, "b": 2.5}, "S4.T2", 4)]
        self.assertEqual([e["name"] for e in bl.collapse_repeats(rows)], ["Foo (ViT-B)"])

    def test_variants_with_another_result_stay(self):
        rows = [paper_row("Foo (ViT-B)", {"a": 1.5}, "S4.T1", 3), paper_row("Foo (ViT-L)", {"a": 1.7}, "S4.T2", 4)]
        self.assertEqual(len(bl.collapse_repeats(rows)), 2)

    def test_two_names_in_one_paper_with_the_same_result_to_the_digit_are_one_result(self):
        rows = [paper_row("Foo", {"a": 1.5}, "S4.T1", 3), paper_row("Bar", {"a": 1.5}, "S4.T1", 4)]
        self.assertEqual(len(bl.collapse_repeats(rows)), 1)


class SamePaperNameAcrossPapersTests(unittest.TestCase):
    def test_the_same_method_and_variant_from_two_papers_say_which_paper(self):
        rows = [built_row("Conservative", {"a": 1}, arxiv="2501.00001"), built_row("Conservative", {"a": 2}, arxiv="2501.00002")]
        bl.apply_setups(rows)
        self.assertEqual([r["setup"] for r in rows], ["arXiv 2501.00001", "arXiv 2501.00002"])

    def test_different_names_or_one_paper_are_left_alone(self):
        rows = [built_row("Foo", {"a": 1}, arxiv="2501.00001"), built_row("Bar", {"a": 2}, arxiv="2501.00002")]
        bl.apply_setups(rows)
        self.assertEqual(["setup" in r for r in rows], [False, False])


class PaperKeysTests(unittest.TestCase):
    def test_a_paper_counts_once_whatever_the_version_or_the_number_of_rows(self):
        rows = [built_row("Foo", {"a": 1}, arxiv="2501.00001"), built_row("Bar", {"a": 2}, arxiv="2501.00001v2"), built_row("Baz", {"a": 3}, arxiv="2501.00002")]
        self.assertEqual(bl.paper_keys(rows), {"2501.00001", "2501.00002"})

    def test_a_row_without_a_paper_is_no_paper(self):
        self.assertEqual(bl.paper_keys([built_row("Team A", {"a": 1}, arxiv=None), {"method": "Team B"}]), set())


if __name__ == "__main__":
    unittest.main()
