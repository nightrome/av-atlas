import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build as bl  # noqa: E402

try:
    import extract_code_links as ecl
except ImportError:           # beautifulsoup4 is not installed in CI
    ecl = None

ABSTRACT_PAGE = """<html><head><title>FooNet: A Detector</title></head><body>
<div class="ltx_abstract"><p>We propose FooNet. Code is available at <a href="https://github.com/jane-doe/FooNet.git">here</a>.</p></div>
<section class="ltx_section"><h2 class="ltx_title_section">1 Introduction</h2><p>We build on <a href="https://github.com/open-mmlab/mmdet3d">mmdet3d</a> and our code is based on it.</p></section>
<section class="ltx_bibliography"><ul class="ltx_biblist"><li class="ltx_bibitem"><a href="https://github.com/other/baseline">x</a></li></ul></section>
</body></html>"""

LIBRARY_PAGE = """<html><head><title>BarNet: Segmentation</title></head><body>
<section class="ltx_section"><h2 class="ltx_title_section">1 Introduction</h2>
<p>Our implementation is built on <a href="https://github.com/Pointcept/Pointcept">Pointcept</a>.</p></section></body></html>"""


class CodeUrlTests(unittest.TestCase):
    def test_a_project_page_is_not_code(self):
        self.assertTrue(bl.is_code_url("https://github.com/jane/foo"))
        self.assertTrue(bl.is_code_url("https://www.gitlab.com/jane/foo/-/tree/main"))
        self.assertFalse(bl.is_code_url("https://jane.example.org/foo"))
        self.assertFalse(bl.is_code_url("https://github.com/jane"))
        self.assertFalse(bl.is_code_url(None))


class ChooseCodeTests(unittest.TestCase):
    def setUp(self):
        self._links, self._gh = dict(bl._CODE_LINKS), dict(bl._GITHUB_LINKS)
        bl._CODE_LINKS.clear()
        bl._CODE_LINKS["_"] = {}
        bl._GITHUB_LINKS.clear()
        bl._GITHUB_LINKS["_"] = {}

    def tearDown(self):
        for target, old in ((bl._CODE_LINKS, self._links), (bl._GITHUB_LINKS, self._gh)):
            target.clear()
            target.update(old)

    def found(self, *cands):
        bl._GITHUB_LINKS["2501.00001"] = {"checked": "2026-12-01", "candidates": [
            {"url": "https://github.com/" + r, "kind": k, "why": "", "origin": "search", "stars": 1} for r, k in cands]}

    def test_an_official_repository_beats_a_listed_community_one(self):
        self.found(("lab/foo", "official"), ("fan/foo", "community"))
        self.assertEqual(bl.choose_code("2501.00001", "https://github.com/fan/foo"), ("https://github.com/lab/foo", "official"))

    def test_the_listed_link_keeps_its_place_when_it_is_as_good(self):
        self.found(("lab/foo", "official"), ("lab/foo-lite", "official"))
        self.assertEqual(bl.choose_code("2501.00001", "https://github.com/Lab/Foo-Lite/"), ("https://github.com/Lab/Foo-Lite/", "official"))

    def test_only_community_code_is_shown_as_community(self):
        self.found(("fan/foo", "community"))
        self.assertEqual(bl.choose_code("2501.00001", None), ("https://github.com/fan/foo", "community"))

    def test_the_paper_announced_link_is_official(self):
        bl._CODE_LINKS["2501.00001"] = {"url": "https://github.com/lab/foo"}
        self.found(("fan/foo", "unclear"))
        self.assertEqual(bl.choose_code("2501.00001", "https://github.com/fan/foo"), ("https://github.com/lab/foo", "official"))

    def test_a_listed_link_that_was_never_checked_has_no_kind(self):
        self.assertEqual(bl.choose_code("2501.99999", "https://github.com/lab/foo"), ("https://github.com/lab/foo", None))
        self.assertEqual(bl.choose_code("2501.99999", None), (None, None))
        self.assertEqual(bl.choose_code(None, None), (None, None))

    def test_unclear_beats_community(self):
        self.found(("fan/foo", "community"), ("dev/foo", "unclear"))
        self.assertEqual(bl.choose_code("2501.00001", None), ("https://github.com/dev/foo", "unclear"))


@unittest.skipIf(ecl is None, "beautifulsoup4 is not installed")
class ExtractTests(unittest.TestCase):
    def test_abstract_link_wins_and_is_normalised(self):
        r = ecl.find(ABSTRACT_PAGE)
        self.assertEqual(r["url"], "https://github.com/jane-doe/FooNet")
        self.assertEqual(r["where"], "abstract")

    def test_library_in_the_text_is_not_the_papers_code(self):
        self.assertIsNone(ecl.find(LIBRARY_PAGE))

    def test_bibliography_links_are_ignored(self):
        self.assertNotEqual((ecl.find(ABSTRACT_PAGE) or {}).get("url"), "https://github.com/other/baseline")


if __name__ == "__main__":
    unittest.main()
