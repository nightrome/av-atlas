import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import find_code_github as fg  # noqa: E402

TITLE = "FooNet: Fast Detection of Things"
METHODS = ["FooNet"]


def repo(full="jane-doe/foonet", desc="", fork=False, parent=None):
    return {"full": full, "description": desc, "fork": fork, "parent": parent}


def kind(r, readme="", owner_name=None, authors=None, title=TITLE, methods=METHODS):
    return fg.classify(r, readme, owner_name, authors, title, methods)[0]


class OfficialOrCommunity(unittest.TestCase):
    def test_the_repository_says_it_is_official(self):
        self.assertEqual(kind(repo(), "# FooNet\nThis repository is the official implementation of FooNet."), "official")
        self.assertEqual(kind(repo(desc='[ICCV 2025] Official code of "FooNet: Fast Detection of Things"')), "official")

    def test_code_for_our_paper_is_the_authors_voice(self):
        self.assertEqual(kind(repo(), "This repository contains the code for our paper on FooNet."), "official")

    def test_unofficial_and_reimplementations_are_community(self):
        self.assertEqual(kind(repo(desc="Unofficial PyTorch implementation of FooNet")), "community")
        self.assertEqual(kind(repo(), "A re-implementation of FooNet in JAX."), "community")
        self.assertEqual(kind(repo(), "This is not the official code."), "community")

    def test_a_fork_is_community_and_names_its_parent(self):
        k, why = fg.classify(repo(fork=True, parent="other/foonet"), "official implementation of FooNet", None, None, TITLE, METHODS)
        self.assertEqual(k, "community")
        self.assertIn("other/foonet", why)

    def test_negative_words_beat_an_official_claim(self):
        self.assertEqual(kind(repo(), "Official-style, unofficial implementation of FooNet."), "community")

    def test_a_claim_about_another_paper_does_not_count(self):
        r = repo("someone/barnet", desc="Official implementation of 'BarNet: Something Else'")
        self.assertEqual(kind(r, "Compares against FooNet."), "unclear")

    def test_a_sentence_that_only_uses_the_official_code_of_something_does_not_count(self):
        self.assertEqual(kind(repo(), "Our code is built on the official implementation of BazNet."), "unclear")
        self.assertEqual(kind(repo(), "In terms of speed, the official implementation uses a custom CUDA op."), "unclear")
        self.assertEqual(kind(repo(), "Download the official evaluation devkit first."), "unclear")

    def test_an_owner_who_is_an_author_is_official(self):
        self.assertEqual(kind(repo(), "Some README.", owner_name="Jane Doe", authors=["John Roe", "Jane Doe"]), "official")
        self.assertEqual(kind(repo(), "Some README.", owner_name="Jane Doe", authors=["John Roe"]), "unclear")

    def test_a_venue_tag_with_the_title_is_official(self):
        self.assertEqual(kind(repo("lab/other", desc="[CVPR 2023] FooNet: Fast Detection of Things")), "official")
        self.assertEqual(kind(repo("lab/other", desc="[CVPR 2023] Something unrelated")), "unclear")

    def test_a_repository_named_official_is_official_but_unofficial_is_not(self):
        self.assertEqual(kind(repo("lab/foonet-official", "FooNet code")), "official")
        self.assertEqual(kind(repo("fan/foonet-unofficial", "FooNet code")), "unclear")
        self.assertEqual(kind(repo("lab/other-official", "something else")), "unclear")      # not about this paper

    def test_nothing_said_is_unclear(self):
        self.assertEqual(kind(repo(), "# FooNet\nInstall with pip."), "unclear")

    def test_copies_of_an_official_repository_become_community(self):
        a = {"url": "https://github.com/lab/foonet", "kind": "official", "why": "says: Official code of FooNet", "stars": 400}
        b = {"url": "https://github.com/copy/foonet", "kind": "official", "why": "says: Official code of FooNet", "stars": 0}
        fg.settle_copies([a, b])
        self.assertEqual((a["kind"], b["kind"]), ("official", "community"))
        self.assertIn("lab/foonet", b["why"])

    def test_the_papers_own_link_beats_a_claim(self):
        paper = {"url": "https://github.com/lab/foonet", "kind": "official", "why": "linked from the paper (abstract)", "stars": 1}
        claim = {"url": "https://github.com/big/foonet", "kind": "official", "why": "says: Official code of FooNet", "stars": 900}
        fg.settle_copies([paper, claim])
        self.assertEqual((paper["kind"], claim["kind"]), ("official", "community"))


class Helpers(unittest.TestCase):
    def test_repository_names_are_normalised(self):
        self.assertEqual(fg.norm_repo("https://github.com/Jane-Doe/FooNet.git"), "jane-doe/foonet")
        self.assertEqual(fg.norm_repo("https://www.github.com/jane/foo/tree/main"), "jane/foo")
        self.assertIsNone(fg.norm_repo("https://example.org/jane/foo"))

    def test_author_names_match_in_any_order_or_by_initial(self):
        authors = ["Jane Doe", "Wei Zhang"]
        self.assertTrue(fg.author_match("Doe Jane", authors))
        self.assertTrue(fg.author_match("Jane Doe", authors))
        self.assertTrue(fg.author_match("J. Doe", authors))
        self.assertTrue(fg.author_match("Zhang Wei", authors))
        self.assertFalse(fg.author_match("Jane", authors))
        self.assertFalse(fg.author_match("John Doe", authors))
        self.assertFalse(fg.author_match("", authors))

    def test_lists_of_papers_are_recognised(self):
        self.assertTrue(fg.is_listing("someone/awesome-3d-detection", ""))
        self.assertTrue(fg.is_listing("someone/ad-arxiv-daily", ""))
        self.assertTrue(fg.is_listing("someone/stuff", "A curated list of driving papers"))
        self.assertTrue(fg.is_listing("org/.github", ""))
        self.assertFalse(fg.is_listing("jane/foonet", "FooNet code"))

    def test_a_repository_name_can_match_the_paper(self):
        self.assertTrue(fg.name_matches("foonet-pytorch", TITLE, METHODS))
        self.assertTrue(fg.name_matches("FooNet", TITLE, []))
        self.assertFalse(fg.name_matches("barnet", TITLE, METHODS))
        self.assertFalse(fg.name_matches("ab", TITLE, METHODS))

    def test_a_readme_names_the_paper_by_id_or_title(self):
        r = fg.readme_facts("See https://arxiv.org/abs/2501.00001 and arXiv:2501.00002. FooNet: Fast Detection of Things.")
        self.assertEqual(r["n_ids"], 2)
        self.assertTrue(fg.about_paper(r, "2501.00001", TITLE)["has_id"])
        self.assertTrue(fg.about_paper(r, "2501.99999", TITLE)["has_title"])
        self.assertFalse(fg.about_paper(r, "2501.99999", "Another Paper Title Entirely")["has_title"])

    def test_the_title_query_is_quoted_and_cut(self):
        q = fg.query_title('A "quoted" title ' + "word " * 40)
        self.assertTrue(q.startswith('"A quoted title'))
        self.assertLess(len(q), 170)


if __name__ == "__main__":
    unittest.main()
