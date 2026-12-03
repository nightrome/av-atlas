import sys
import unittest
from pathlib import Path
from unittest import mock

LB = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(LB / "scripts"))
import paper_titles as pt  # noqa: E402
import tag_entries as te  # noqa: E402

README = ('# OptiPMB\nThis is the official implementation of our paper, "OptiPMB: Enhancing 3D Multi-Object Tracking with '
          'Optimized Poisson Multi-Bernoulli Filtering", published in a journal.\n- 2025-03-17: released on '
          '[arXiv](https://arxiv.org/abs/2503.12968).\n')
TITLE = "OptiPMB: Enhancing 3D Multi-Object Tracking with Optimized Poisson Multi-Bernoulli Filtering"


class LinkTests(unittest.TestCase):
    def test_repository_and_arxiv_links(self):
        self.assertEqual(pt.repo_of("https://github.com/dinggh0817/OptiPMB"), "dinggh0817/OptiPMB")
        self.assertEqual(pt.repo_of("https://github.com/PRBonn/MaskPLS/tree/main/docs"), "PRBonn/MaskPLS")
        self.assertIsNone(pt.repo_of("https://example.org/a/b"))
        self.assertIsNone(pt.repo_of("https://github.com/only-an-owner"))
        self.assertEqual(pt.arxiv_of("https://arxiv.org/pdf/2103.14107.pdf"), "2103.14107")
        self.assertIsNone(pt.arxiv_of("https://ieeexplore.ieee.org/document/10258113"))

    def test_a_page_states_its_title_in_a_meta_tag_and_a_script_only_page_has_none(self):
        html = '<html><head><meta name="citation_title" content="RICCARDO: Radar Hit Prediction"><title>x</title></head></html>'
        self.assertEqual(pt.page_title(html), "RICCARDO: Radar Hit Prediction")
        self.assertIsNone(pt.page_title(""))
        self.assertIsNone(pt.page_title("<title>IEEE Xplore</title>"))


class ReadmeTests(unittest.TestCase):
    def ask(self, answer):
        return lambda prompt, model, tag: (answer, {})

    def test_a_title_the_readme_contains_is_accepted_with_its_arxiv_link(self):
        self.assertEqual(pt.title_from_readme("a/b", README, self.ask({"title": TITLE})), (TITLE, "2503.12968", ""))

    def test_an_invented_title_is_not_accepted_but_an_arxiv_link_still_is(self):
        title, aid, why = pt.title_from_readme("a/b", README, self.ask({"title": "A Completely Different Paper Name"}))
        self.assertEqual((title, aid), (None, "2503.12968"))

    def test_nothing_is_found_when_the_readme_names_no_paper(self):
        title, aid, why = pt.title_from_readme("a/b", "# Tools\nSome scripts.", self.ask({"title": None}))
        self.assertEqual((title, aid), (None, None))
        self.assertTrue(why)


class FillTests(unittest.TestCase):
    CACHE = {"https://github.com/dinggh0817/OptiPMB": {"title": TITLE, "arxiv_id": "2503.12968", "via": "README"},
             "https://example.org/missing": {"title": None, "why": "not found"}}

    def test_an_entry_without_a_title_takes_the_one_found_for_its_code_link(self):
        rows = [{"name": "OptiPMB", "paper_url": "https://ieeexplore.ieee.org/document/11218799", "code_url": "https://github.com/dinggh0817/OptiPMB"}]
        self.assertEqual(pt.fill_missing_papers({"official": rows}, self.CACHE), 1)
        self.assertEqual((rows[0]["paper_title"], rows[0]["arxiv_id"]), (TITLE, "2503.12968"))
        self.assertEqual(rows[0]["paper_url"], "https://ieeexplore.ieee.org/document/11218799")     # the link it had stays

    def test_a_paper_link_is_added_when_there_was_none(self):
        rows = [{"name": "OptiPMB", "code_url": "https://github.com/dinggh0817/OptiPMB"}]
        pt.fill_missing_papers({"official": rows}, self.CACHE)
        self.assertEqual(rows[0]["paper_url"], "https://arxiv.org/abs/2503.12968")

    def test_entries_with_a_title_and_links_that_found_nothing_are_left_alone(self):
        rows = [{"name": "A", "paper_title": "Known", "arxiv_id": "2401.00001", "code_url": "https://github.com/dinggh0817/OptiPMB"},
                {"name": "B", "paper_url": "https://example.org/missing"}, {"name": "C"}]
        self.assertEqual(pt.fill_missing_papers({"paper": rows}, self.CACHE), 0)
        self.assertEqual(rows[0]["paper_title"], "Known")
        self.assertNotIn("paper_title", rows[1])


class ResolveTests(unittest.TestCase):
    def test_arxiv_then_page_then_readme_and_the_cache_remembers_failures(self):
        entries = {
            "arxiv:2205.07002": {"name": "A", "arxiv_id": "2205.07002"},
            "https://openaccess.thecvf.com/x.html": {"name": "B", "paper_url": "https://openaccess.thecvf.com/x.html"},
            "https://github.com/dinggh0817/OptiPMB": {"name": "C", "code_url": "https://github.com/dinggh0817/OptiPMB"},
            "https://ieeexplore.ieee.org/document/1": {"name": "D", "paper_url": "https://ieeexplore.ieee.org/document/1"},
        }
        cache = {}
        with mock.patch.object(pt, "arxiv_titles", side_effect=lambda ids: {i: "Title of " + i for i in ids}), \
                mock.patch.object(pt, "fetch", side_effect=lambda url, timeout=30: '<meta name="citation_title" content="A page title that is long enough">' if "thecvf" in url else ""), \
                mock.patch.object(pt, "readme_text", return_value=README):
            resolved, unresolved = pt.resolve(entries, cache, lambda prompt, model, tag: ({"title": TITLE}, {}), 10)
            self.assertEqual(resolved, 3)
            self.assertEqual(unresolved, [("D", "https://ieeexplore.ieee.org/document/1")])
            self.assertEqual(cache["arxiv:2205.07002"]["title"], "Title of 2205.07002")
            self.assertEqual(cache["https://openaccess.thecvf.com/x.html"]["via"], "paper page")
            self.assertEqual(cache["https://github.com/dinggh0817/OptiPMB"]["arxiv_id"], "2503.12968")
            self.assertIsNone(cache["https://ieeexplore.ieee.org/document/1"]["title"])
            again, _ = pt.resolve(entries, cache, lambda *a, **k: ({}, {}), 10)
            self.assertEqual(again, 0)                                       # nothing is asked twice


class ModalityTests(unittest.TestCase):
    CACHE = {"2401.00002": {"value": "camera+lidar"}, "2401.00003": {"value": None}, "2401.00004": {"value": "radar"}}

    def row(self, aid, **extra):
        return dict({"name": "X", "arxiv_id": aid, "modality": [], "own_row": True}, **extra)

    def test_the_inputs_of_a_papers_own_method_come_from_the_paper(self):
        rows = [self.row("2401.00002"), self.row("2401.00003"), self.row("2499.00000")]
        self.assertEqual(te.fill_modality({"official": rows}, {"official": {"kind": "official"}}, self.CACHE), 1)
        self.assertEqual(rows[0]["modality"], ["camera", "lidar"])
        self.assertEqual((rows[1]["modality"], rows[2]["modality"]), ([], []))

    def test_what_the_source_says_stays_and_a_baseline_row_does_not_inherit(self):
        known = self.row("2401.00004", modality=["lidar"])
        baseline = self.row("2401.00004", own_row=False)
        te.fill_modality({"paper": [known, baseline]}, {"paper": {"kind": "extracted"}}, self.CACHE)
        self.assertEqual(known["modality"], ["lidar"])
        self.assertEqual(baseline["modality"], [])

    def test_the_question_names_every_combination_of_sensors(self):
        answers = te.SPECS["modality"]["answers"]
        for v in ("camera", "lidar", "radar", "camera+lidar", "camera+radar", "lidar+radar", "camera+lidar+radar", "unclear"):
            self.assertIn(v, answers)


if __name__ == "__main__":
    unittest.main()
