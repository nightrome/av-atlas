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
