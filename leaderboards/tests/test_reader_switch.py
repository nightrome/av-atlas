"""The table readers are sonnet and opus (policy final4); papers read with haiku and sonnet keep their earlier decision
until opus has read their tables. No model is called: every call is replaced."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

try:
    import arbitrate as ab
    import eval_policies as ep
    import read_papers as rpap
except ImportError:           # beautifulsoup4 / lxml are not installed in CI
    ab = ep = rpap = None


def answered(*models, tables=2, read_by=None):
    """A stored analysis whose every table holds a usable answer of each of the models. `read_by` is the record
    read_papers.analyse leaves of who read every table (absent in what was stored before the switch)."""
    d = {"arxiv_id": "2501.00001", "board": "b",
         "analyses": [{"table": f"T{i}", "models": {m: {"answer": {"role": "main_results"}} for m in models}} for i in range(tables)]}
    if read_by is not None:
        d["read_by"] = list(read_by)
    return d


@unittest.skipIf(rpap is None, "beautifulsoup4 is not installed")
class PolicyTests(unittest.TestCase):
    def test_final4_is_the_agreement_of_sonnet_and_opus_with_checks_and_quoted_evidence(self):
        pol = ep.POLICIES["final4"]
        self.assertEqual(pol, dict(ep.SONNET_OPUS, require_split_evidence=True))
        self.assertTrue(pol["checks"])
        for key in ("role", "cols", "rows", "split"):
            self.assertEqual(pol[key], ["sonnet", "opus"])

    def test_the_earlier_policies_stay_as_they_were_measured(self):
        self.assertIs(ep.POLICIES["final3"], ep.POLICIES["final2"])
        tiers = ep.POLICIES["final2"]
        self.assertEqual(len(tiers), 2)
        self.assertEqual(tiers[0]["role"], ["haiku", "sonnet"])
        self.assertEqual(tiers[1]["role"], ["sonnet", "opus"])

    def test_the_readers_of_a_policy(self):
        self.assertEqual(rpap.policy_readers(ep.POLICIES["final4"]), {"sonnet", "opus"})
        self.assertEqual(rpap.policy_readers(ep.POLICIES["final3"]), {"haiku", "sonnet", "opus"})     # a list of tiers
        self.assertEqual(rpap.policy_readers(ep.POLICIES["rules"]), set())                           # rules are code, not a model
        self.assertEqual(rpap.policy_readers({"cols": ["rules"]}), {"haiku"})                         # what decide.py reads by default

    def test_the_defaults_are_the_new_readers_and_the_new_policy(self):
        self.assertEqual(rpap.DEFAULT_MODELS, ("sonnet", "opus"))
        self.assertEqual(rpap.DEFAULT_POLICY, "final5")
        self.assertEqual(rpap.policy_readers(ep.POLICIES[rpap.DEFAULT_POLICY]), set(rpap.DEFAULT_MODELS))

    def test_a_paper_is_decided_with_the_new_policy_only_once_both_readers_have_read_every_table(self):
        both = ("sonnet", "opus")
        self.assertEqual(rpap.policy_for(answered(*both, read_by=both)), "final5")
        self.assertEqual(rpap.policy_for(answered("haiku", *both, read_by=both)), "final5")         # a topped-up paper
        self.assertEqual(rpap.policy_for(answered("haiku", "sonnet", read_by=("haiku", "sonnet"))), rpap.LEGACY_POLICY)
        mixed = answered("haiku", "sonnet", read_by=both)
        mixed["analyses"][0]["models"]["opus"] = {"answer": {"role": "main_results"}}               # opus on one table only
        self.assertEqual(rpap.policy_for(mixed), rpap.LEGACY_POLICY)
        failed = answered(*both, read_by=both)
        failed["analyses"][1]["models"]["opus"] = {"answer": None}                                  # a call that failed since
        self.assertEqual(rpap.policy_for(failed), rpap.LEGACY_POLICY)
        self.assertEqual(rpap.policy_for(answered(*both, tables=0, read_by=both)), "final5")        # nothing to read, nothing to lose

    def test_a_paper_stored_before_the_switch_keeps_its_policy_even_if_opus_happens_to_hold_every_answer(self):
        # opus read every table of this one because the readers disputed them all; nobody has read it with the new readers
        self.assertEqual(rpap.policy_for(answered("haiku", "sonnet", "opus")), rpap.LEGACY_POLICY)
        self.assertEqual(rpap.policy_for(answered("sonnet", "opus")), rpap.LEGACY_POLICY)

    def test_the_legacy_policy_is_the_one_the_stored_papers_were_decided_with(self):
        self.assertEqual(rpap.LEGACY_POLICY, "final3")
        self.assertEqual(rpap.policy_readers(ep.POLICIES[rpap.LEGACY_POLICY]), {"haiku", "sonnet", "opus"})


@unittest.skipIf(rpap is None, "beautifulsoup4 is not installed")
class AnalyseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.addCleanup(self.tmp.cleanup)
        self.bench = {"id": "b"}

    def store(self, analysis):
        (self.dir / "2501.00001.json").write_text(json.dumps(analysis), encoding="utf-8")

    def stored(self):
        return json.loads((self.dir / "2501.00001.json").read_text(encoding="utf-8"))

    def test_a_stored_paper_gets_the_answers_it_lacks_and_is_stored_again(self):
        self.store(answered("haiku", "sonnet"))

        def fill(analysis, bench, models, gate=None):
            for rec in analysis["analyses"]:
                rec["models"]["opus"] = {"answer": {"role": "main_results"}}
            return len(analysis["analyses"])

        with mock.patch.object(ab, "add_models", side_effect=fill) as add:
            analysis, ok = rpap.analyse("2501.00001", self.bench, ("sonnet", "opus"), self.dir)
        self.assertTrue(ok)
        add.assert_called_once()
        self.assertEqual(add.call_args.args[2], ("sonnet", "opus"))
        self.assertEqual(add.call_args.args[3], "sonnet")                       # opus only asked where sonnet claims a result
        self.assertTrue(all("opus" in rec["models"] for rec in self.stored()["analyses"]))
        self.assertEqual(self.stored()["read_by"], ["opus", "sonnet"])
        self.assertEqual(rpap.policy_for(self.stored()), "final5")

    def test_a_stored_paper_whose_new_calls_fail_stays_as_it_was_and_counts_as_incomplete(self):
        before = answered("haiku", "sonnet")
        self.store(before)
        with mock.patch.object(ab, "add_models", return_value=0):
            _, ok = rpap.analyse("2501.00001", self.bench, ("sonnet", "opus"), self.dir)
        self.assertFalse(ok)
        self.assertEqual(self.stored(), before)

    def test_a_stored_paper_that_has_every_answer_is_not_asked_again_but_is_recorded_as_read(self):
        self.store(answered("sonnet", "opus"))
        with mock.patch.object(ab, "add_models") as add, mock.patch.object(rpap.rp, "analyse_pair") as read:
            _, ok = rpap.analyse("2501.00001", self.bench, ("sonnet", "opus"), self.dir)
        self.assertTrue(ok)
        add.assert_not_called()
        read.assert_not_called()
        self.assertEqual(self.stored()["read_by"], ["opus", "sonnet"])

    def test_a_paper_that_is_already_recorded_is_left_alone(self):
        before = answered("sonnet", "opus", read_by=("opus", "sonnet"))
        self.store(before)
        (self.dir / "2501.00001.json").touch()
        stamp = (self.dir / "2501.00001.json").stat().st_mtime_ns
        rpap.analyse("2501.00001", self.bench, ("sonnet", "opus"), self.dir)
        self.assertEqual((self.dir / "2501.00001.json").stat().st_mtime_ns, stamp)
        self.assertEqual(self.stored(), before)

    def test_a_new_paper_is_read_by_sonnet_and_then_by_opus_where_sonnet_claims_a_result(self):
        def fill(analysis, bench, models, gate=None):
            for rec in analysis["analyses"]:
                rec["models"]["opus"] = {"answer": None, "skipped": "no result in the reading of sonnet"}
            return len(analysis["analyses"])

        with mock.patch.object(rpap.rp, "analyse_pair", return_value=answered("sonnet")) as read, \
                mock.patch.object(ab, "add_models", side_effect=fill) as add, mock.patch.object(ab, "arbitrate_analysis") as arbiter:
            analysis, ok = rpap.analyse("2501.00001", self.bench, ("sonnet", "opus"), self.dir)
        self.assertTrue(ok)
        self.assertEqual(read.call_args.args[2], ("sonnet",))
        self.assertEqual(add.call_args.args[2:], (("sonnet", "opus"), "sonnet"))
        arbiter.assert_not_called()
        self.assertEqual(self.stored()["read_by"], ["opus", "sonnet"])
        self.assertEqual(rpap.policy_for(self.stored()), "final5")             # a table opus was left out of on purpose counts as read

    def test_without_the_gate_both_readers_read_every_table_of_a_new_paper(self):
        fresh = answered("sonnet", "opus")
        with mock.patch.object(rpap.rp, "analyse_pair", return_value=fresh) as read, mock.patch.object(ab, "add_models") as add, \
                mock.patch.object(ab, "arbitrate_analysis") as arbiter:
            _, ok = rpap.analyse("2501.00001", self.bench, ("sonnet", "opus"), self.dir, gate=None)
        self.assertTrue(ok)
        self.assertEqual(read.call_args.args[2], ("sonnet", "opus"))
        add.assert_not_called()
        arbiter.assert_not_called()
        self.assertEqual(self.stored(), fresh)

    def test_with_the_earlier_readers_the_arbiter_still_reads_the_disputed_tables(self):
        with mock.patch.object(rpap.rp, "analyse_pair", return_value=answered("haiku", "sonnet")), \
                mock.patch.object(ab, "arbitrate_analysis") as arbiter:
            _, ok = rpap.analyse("2501.00001", self.bench, ("haiku", "sonnet"), self.dir)
        self.assertTrue(ok)
        arbiter.assert_called_once()

    def test_a_paper_whose_first_read_failed_is_not_stored(self):
        broken = answered("sonnet", "opus")
        broken["analyses"][0]["models"]["opus"] = {"answer": None}
        with mock.patch.object(rpap.rp, "analyse_pair", return_value=broken):
            _, ok = rpap.analyse("2501.00001", self.bench, ("sonnet", "opus"), self.dir, gate=None)
        self.assertFalse(ok)
        self.assertFalse((self.dir / "2501.00001.json").exists())
        failed_gate = answered("sonnet")
        failed_gate["analyses"][0]["models"]["sonnet"] = {"answer": None}
        with mock.patch.object(rpap.rp, "analyse_pair", return_value=failed_gate), mock.patch.object(ab, "add_models", return_value=0):
            _, ok = rpap.analyse("2501.00001", self.bench, ("sonnet", "opus"), self.dir)
        self.assertFalse(ok)
        self.assertFalse((self.dir / "2501.00001.json").exists())

    def test_the_gate_is_only_used_when_opus_reads(self):
        with mock.patch.object(rpap.rp, "analyse_pair", return_value=answered("haiku", "sonnet")) as read, \
                mock.patch.object(ab, "add_models") as add, mock.patch.object(ab, "arbitrate_analysis"):
            rpap.analyse("2501.00001", self.bench, ("haiku", "sonnet"), self.dir)
        self.assertEqual(read.call_args.args[2], ("haiku", "sonnet"))
        add.assert_not_called()

    def test_a_policy_whose_readers_are_not_among_the_models_is_refused_before_any_call(self):
        with mock.patch.object(rpap.gp, "config", return_value={"b": {"id": "b"}}), mock.patch.object(rpap.rp, "analyse_pair") as read:
            with self.assertRaises(ValueError):
                rpap.read_board("b", ids=["2501.00001"], models=("haiku", "sonnet"), policy_name="final4")
        read.assert_not_called()


@unittest.skipIf(rpap is None, "beautifulsoup4 is not installed")
class AddModelsTests(unittest.TestCase):
    def test_only_the_models_a_table_lacks_are_asked_and_cached_answers_stay(self):
        analysis = {"arxiv_id": "2501.00001", "board": "b", "analyses": [
            {"table": "T1", "models": {"sonnet": {"answer": {"role": "x"}}, "opus": {"answer": {"role": "y"}}}},
            {"table": "T2", "models": {"sonnet": {"answer": {"role": "x"}}}},
            {"table": "T3", "models": {"sonnet": {"answer": None}}}]}
        paper = {"title": "Demo", "body": "", "tables": [{"id": t} for t in ("T1", "T2", "T3")]}
        asked = []

        def read(table, bench, title, ctx, models=("haiku",), call=True):
            asked.append((table["id"], tuple(models)))
            return {"models": {m: {"answer": {"role": "new"}} for m in models}}

        bench = {"id": "b", "dataset": "nuScenes"}
        with mock.patch.object(ab.gp, "paper_tables", return_value=paper), mock.patch.object(ab.rt, "analyse_table", side_effect=read):
            n = ab.add_models(analysis, bench, ("sonnet", "opus"))
        self.assertEqual(n, 2)
        self.assertEqual(asked, [("T2", ("opus",)), ("T3", ("sonnet", "opus"))])
        self.assertEqual(analysis["analyses"][0]["models"]["opus"]["answer"], {"role": "y"})          # untouched
        self.assertEqual(analysis["analyses"][1]["models"]["opus"]["answer"], {"role": "new"})
        self.assertEqual(analysis["analyses"][2]["models"]["sonnet"]["answer"], {"role": "new"})       # a failed answer is asked again

    def test_with_a_gate_opus_is_asked_only_where_sonnet_claims_a_result(self):
        analysis = {"arxiv_id": "2501.00001", "board": "b", "analyses": [
            {"table": "T1", "models": {"sonnet": {"answer": {"role": "x"}}}},            # claimed
            {"table": "T2", "models": {"sonnet": {"answer": {"role": "x"}}}},            # not claimed
            {"table": "T3", "models": {}}]}                                              # sonnet's call fails
        paper = {"title": "Demo", "body": "", "tables": [{"id": t} for t in ("T1", "T2", "T3")]}
        asked = []

        def read(table, bench, title, ctx, models=("haiku",), call=True):
            asked.append((table["id"], tuple(models)))
            answer = None if table["id"] == "T3" else {"role": "new"}
            return {"models": {m: {"answer": answer} for m in models}}

        with mock.patch.object(ab.gp, "paper_tables", return_value=paper), mock.patch.object(ab.rt, "analyse_table", side_effect=read), \
                mock.patch.object(ab.ep, "refs_for", return_value=[]), \
                mock.patch.object(ab, "claims", side_effect=lambda rec, table, bench, refs, model: table["id"] == "T1"):
            n = ab.add_models(analysis, {"id": "b", "dataset": "nuScenes"}, ("sonnet", "opus"), gate="sonnet")
        self.assertEqual(n, 3)
        self.assertEqual(asked, [("T1", ("opus",)), ("T3", ("sonnet",))])                # nothing for T2, no opus for T3
        t1, t2, t3 = (r["models"] for r in analysis["analyses"])
        self.assertEqual(t1["opus"]["answer"], {"role": "new"})
        self.assertEqual(t2["opus"], {"answer": None, "skipped": "no result in the reading of sonnet"})
        self.assertNotIn("opus", t3)                                                        # a failed gate call skips nothing

    def test_a_table_opus_was_left_out_of_on_purpose_counts_as_answered(self):
        rec = {"models": {"sonnet": {"answer": {"role": "x"}}, "opus": {"answer": None, "skipped": "no result in the reading of sonnet"}}}
        self.assertTrue(ab.answered(rec, "opus"))
        self.assertFalse(ab.answered({"models": {"opus": {"answer": None}}}, "opus"))       # a failed call does not
        self.assertFalse(ab.answered({"models": {}}, "opus"))
        paper = {"arxiv_id": "2501.00001", "read_by": ["opus", "sonnet"], "analyses": [rec]}
        self.assertTrue(rpap.complete(paper, ("sonnet", "opus")))
        self.assertEqual(rpap.policy_for(paper), "final5")

    def test_a_table_without_header_rows_is_never_asked_and_does_not_hold_the_paper_back(self):
        headerless = {"table": "T1", "hrows": [], "models": {}}                            # kept, but no model can read it
        readable = {"table": "T2", "hrows": [0], "models": {"sonnet": {"answer": {"role": "x"}}, "opus": {"answer": {"role": "x"}}}}
        self.assertTrue(ab.answered(headerless, "opus"))
        self.assertFalse(ab.answered({"table": "T3", "hrows": [0], "models": {}}, "opus"))  # a table with headers still needs its answer
        paper = {"arxiv_id": "2501.00001", "analyses": [headerless, readable]}
        self.assertTrue(rpap.complete(paper, ("sonnet", "opus")))
        calls = []
        with mock.patch.object(ab.rt, "analyse_table", side_effect=lambda *a, **k: calls.append(k) or {"models": {}}), \
                mock.patch.object(ab, "table_setup", return_value=({"title": "t"}, {"T1": {}, "T2": {}}, [])):
            self.assertEqual(ab.add_models(paper, {"id": "b"}, ("sonnet", "opus"), "sonnet"), 0)
        self.assertEqual(calls, [])                                                         # no call for either table


if __name__ == "__main__":
    unittest.main()
