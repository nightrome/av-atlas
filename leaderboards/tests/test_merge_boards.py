"""Joining duplicate boards (merge_boards.py): the config, the metric ids of stored readings, and a paper both boards read. No model is called."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import merge_boards as mb  # noqa: E402


def metric(mid, direction="higher"):
    return {"id": mid, "label": mid.upper(), "direction": direction, "unit": "fraction", "decimals": 3}


def board(bid, metrics, **extra):
    return dict({"id": bid, "dataset": "Data", "task": "t", "metrics": [metric(m) for m in metrics], "sources": {}}, **extra)


class MergeConfigTests(unittest.TestCase):
    def test_metrics_the_kept_board_lacks_are_added_and_the_others_stay(self):
        out, notes = mb.merge_config(board("a", ["x", "y"]), [board("b", ["y", "z"])])
        self.assertEqual([m["id"] for m in out["metrics"]], ["x", "y", "z"])
        self.assertEqual(notes, ["metric z added from b"])

    def test_a_renamed_metric_joins_the_kept_boards_metric(self):
        out, _ = mb.merge_config(board("a", ["nr_cls", "r_cls"]), [board("b", ["cls_nr", "cls_r", "progress"])],
                                 {"b": {"cls_nr": "nr_cls", "cls_r": "r_cls"}})
        self.assertEqual([m["id"] for m in out["metrics"]], ["nr_cls", "r_cls", "progress"])

    def test_a_metric_that_runs_the_other_way_is_refused(self):
        other = board("b", [])
        other["metrics"] = [metric("x", "lower")]
        with self.assertRaises(ValueError):
            mb.merge_config(board("a", ["x"]), [other])

    def test_match_words_and_extra_papers_are_joined_without_duplicates(self):
        a = board("a", ["x"], dataset_match="waymo womd", extra_papers=[{"arxiv_id": "2305.00002", "title": "B"}, {"arxiv_id": "2301.00001", "title": "A"}])
        b = board("b", ["x"], dataset_match="womd motion", extra_papers=[{"arxiv_id": "2301.00001", "title": "A again"}, {"arxiv_id": "2302.00003", "title": "C"}])
        out, _ = mb.merge_config(a, [b])
        self.assertEqual(out["dataset_match"], "waymo womd motion")
        self.assertEqual([p["arxiv_id"] for p in out["extra_papers"]], ["2301.00001", "2302.00003", "2305.00002"])
        self.assertEqual(out["extra_papers"][0]["title"], "A")

    def test_the_inputs_are_not_changed(self):
        a = board("a", ["x"])
        mb.merge_config(a, [board("b", ["y"])])
        self.assertEqual([m["id"] for m in a["metrics"]], ["x"])

    def test_boards_with_other_sources_or_settings_are_left_to_a_decision(self):
        with self.assertRaises(ValueError):
            mb.merge_config(board("a", ["x"], sources={"evalai": {"challenge": 1}}), [board("b", ["x"], sources={"evalai": {"challenge": 2}})])
        with self.assertRaises(ValueError):
            mb.merge_config(board("a", ["x"]), [board("b", ["x"], split_words={"test": ["navtest"]})])
        out, _ = mb.merge_config(board("a", ["x"], sources={"evalai": {"challenge": 1}}), [board("b", ["x"], sources={"evalai": {"challenge": 1}})])
        self.assertEqual(out["sources"], {"evalai": {"challenge": 1}})


def table(tid, **models):
    return {"table": tid, "headers": ["M", "a"], "rule_columns": {"1": "cls_nr"}, "models": {m: ({"answer": {"columns": {"1": "cls_nr"}, "role": "main_results"}} if ans else {"answer": None, "skipped": "no result"})
                                                                                          for m, ans in models.items()}}


class StoredReadingTests(unittest.TestCase):
    def test_metric_ids_of_the_rules_and_of_every_reader_are_renamed(self):
        an = {"analyses": [table("T1", sonnet=True, opus=True)]}
        mb.rename_metrics(an, {"cls_nr": "nr_cls"})
        rec = an["analyses"][0]
        self.assertEqual(rec["rule_columns"], {"1": "nr_cls"})
        self.assertEqual(rec["models"]["opus"]["answer"]["columns"], {"1": "nr_cls"})

    def test_a_paper_read_for_both_boards_keeps_every_table_once(self):
        kept = {"arxiv_id": "2301.00001", "board": "a", "read_by": ["opus", "sonnet"], "tables_total": 3, "analyses": [table("T1", sonnet=True, opus=True), table("T2", sonnet=True, opus=True)]}
        other = {"arxiv_id": "2301.00001", "board": "b", "read_by": ["opus", "sonnet"], "tables_total": 4, "analyses": [table("T2", sonnet=True, opus=True), table("T3", sonnet=True, opus=True)]}
        out = mb.join_analyses(kept, other, "a")
        self.assertEqual([r["table"] for r in out["analyses"]], ["T1", "T2", "T3"])
        self.assertEqual((out["board"], out["tables_total"], out["read_by"]), ("a", 4, ["opus", "sonnet"]))

    def test_the_reading_with_more_real_answers_of_a_table_wins_and_a_tie_keeps_the_kept_boards(self):
        kept = {"arxiv_id": "x", "analyses": [table("T1", sonnet=True, opus=False), table("T2", sonnet=True, opus=True)]}
        other = {"arxiv_id": "x", "analyses": [table("T1", sonnet=True, opus=True), table("T2", sonnet=True, opus=True)]}
        other["analyses"][1]["marker"] = "other"
        out = mb.join_analyses(kept, other, "a")
        t1, t2 = out["analyses"]
        self.assertEqual(t1["models"]["opus"]["answer"]["role"], "main_results")          # the other board's reading: opus found a result in it
        self.assertNotIn("marker", t2)                                                     # a tie: the kept board's own

    def test_a_reader_left_out_of_a_table_does_not_count_as_an_answer(self):
        self.assertEqual(mb.answers_of(table("T1", sonnet=True, opus=False)), 1)
        self.assertEqual(mb.answers_of(table("T1", sonnet=True, opus=True)), 2)

    def test_read_by_is_what_both_readings_share(self):
        kept = {"arxiv_id": "x", "read_by": ["opus", "sonnet"], "analyses": []}
        other = {"arxiv_id": "x", "analyses": []}                                         # stored before the readers were recorded
        self.assertEqual(mb.join_analyses(kept, other, "a")["read_by"], [])


if __name__ == "__main__":
    unittest.main()
