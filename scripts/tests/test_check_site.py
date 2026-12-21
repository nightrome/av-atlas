# -*- coding: utf-8 -*-
"""check_site.py: every page of the site, and the files each one loads, are there."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import check_site as cs

BASE = Path(__file__).resolve().parent.parent.parent
PAGES = ["index.html", "leaderboards/index.html"]
REQUIRED = ("stats.json", "leaderboards/data/index.json")

INDEX = '<link rel="stylesheet" href="theme.css"><script src="nav.js"></script><a href="leaderboards/">Boards</a>'
BOARDS = ('<link rel="stylesheet" href="../theme.css?v=1"><script src="../nav.js"></script>'
          '<script src="overview.js"></script><a href="../index.html#top">Home</a>')
NAV = "const PAGES = [{ href: 'index.html', label: 'Papers' }, { href: 'leaderboards/', label: 'Leaderboards' }];"


def make_site(root, drop=()):
    files = {
        "index.html": INDEX, "theme.css": "", "nav.js": NAV, "stats.json": "{}",
        "leaderboards/index.html": BOARDS, "leaderboards/overview.js": "",
        "leaderboards/data/index.json": "{}",
    }
    for rel, text in files.items():
        if rel in drop:
            continue
        path = Path(root) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


class TreeTests(unittest.TestCase):
    def problems(self, **kw):
        with tempfile.TemporaryDirectory() as d:
            make_site(d, **kw)
            return cs.check_tree(d, PAGES, REQUIRED)

    def test_a_whole_site_has_no_problems(self):
        self.assertEqual(self.problems(), [])

    def test_a_missing_leaderboards_folder_is_named_everywhere_it_matters(self):
        got = "\n".join(self.problems(drop=("leaderboards/index.html", "leaderboards/overview.js",
                                             "leaderboards/data/index.json")))
        self.assertIn("page missing: leaderboards/index.html", got)
        self.assertIn("file missing: leaderboards/data/index.json", got)
        self.assertIn("index.html loads leaderboards/index.html, which is missing", got)  # the link on the home page
        self.assertIn("nav.js links to leaderboards/index.html, which is missing", got)

    def test_a_script_a_page_loads_must_exist(self):
        got = self.problems(drop=("leaderboards/overview.js",))
        self.assertEqual(got, ["leaderboards/index.html loads leaderboards/overview.js, which is missing"])

    def test_a_missing_page_is_reported(self):
        self.assertIn("page missing: index.html", self.problems(drop=("index.html",)))

    def test_references_are_read_relative_to_their_page(self):
        self.assertEqual(cs.page_refs(BOARDS, "leaderboards/index.html"),
                         {"theme.css", "nav.js", "leaderboards/overview.js", "index.html"})
        self.assertEqual(cs.page_refs(INDEX, "index.html"), {"theme.css", "nav.js", "leaderboards/index.html"})

    def test_links_that_are_not_files_are_left_alone(self):
        html = ('<a href="https://example.org/x">a</a><a href="mailto:x@example.org">b</a><a href="#top">c</a>'
                '<a href="//cdn.example.org/x.js">d</a><a href="/av-atlas/logo.svg">e</a><a href="">f</a>'
                "<a href=\"author.html?name=\" + n>g</a><a href=\"${base}x.html\">h</a>"
                '<a href="download/av-atlas-v__AV_ATLAS_VERSION__-papers.csv.gz">i</a>')
        self.assertEqual(cs.page_refs(html, "index.html"), {"author.html"})


class SourcePagesTests(unittest.TestCase):
    """The real pages, without any build: a page that points at a file that is not in the sources fails here."""

    def test_the_pages_to_check_come_from_the_sources(self):
        pages = cs.expected_pages()
        for page in ("index.html", "about.html", "paper.html", "leaderboards/index.html",
                     "leaderboards/benchmark.html"):
            self.assertIn(page, pages)
        self.assertEqual(len(pages), len(set(pages)))

    def test_every_page_loads_only_files_that_exist(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for src, dst in ((BASE / "site", root), (BASE / "leaderboards" / "site", root / "leaderboards")):
                for f in src.rglob("*"):
                    if f.is_file():
                        target = dst / f.relative_to(src)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(f.read_bytes())
            for name in cs.REQUIRED_FILES:  # written by the build, not in the sources
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text("{}", encoding="utf-8")
            self.assertEqual(cs.check_tree(root), [])

    def test_the_nav_links_to_the_leaderboards_and_the_check_covers_them(self):
        nav = (BASE / "site" / "nav.js").read_text(encoding="utf-8")
        self.assertIn("leaderboards/index.html", cs.nav_refs(nav))


class LiveTests(unittest.TestCase):
    def site(self, gone=()):
        """A fetch() for a site with every page of PAGES except the ones in `gone`."""
        files = {"index.html": INDEX, "theme.css": "", "nav.js": NAV, "stats.json": "{}",
                 "leaderboards/index.html": BOARDS, "leaderboards/overview.js": "",
                 "leaderboards/data/index.json": "{}"}
        asked = []

        def fetch(url, method="GET"):
            asked.append((method, url))
            rel = url.split("/av-atlas/", 1)[1].replace("%2F", "/")
            if rel in files and not any(rel.startswith(g) for g in gone):
                return 200, files[rel].encode()
            return 404, b""

        fetch.asked = asked
        return fetch

    def check(self, fetch, **kw):
        return cs.check_live("https://example.org/av-atlas/", pages=PAGES, required=REQUIRED, fetch=fetch,
                             sleep=lambda s: None, **kw)

    def test_a_live_site_with_everything_has_no_problems(self):
        self.assertEqual(self.check(self.site()), [])

    def test_the_leaderboards_missing_from_the_live_site_are_found(self):
        got = self.check(self.site(gone=("leaderboards",)))
        self.assertIn("page leaderboards/index.html answers 404", got)
        self.assertIn("leaderboards/data/index.json answers 404", got)

    def test_a_page_is_not_reported_twice(self):
        got = self.check(self.site(gone=("leaderboards/index.html",)))
        self.assertEqual([p for p in got if "leaderboards/index.html" in p], ["page leaderboards/index.html answers 404"])

    def test_files_other_than_pages_are_asked_for_with_head(self):
        fetch = self.site()
        self.check(fetch)
        self.assertIn(("HEAD", "https://example.org/av-atlas/stats.json"), fetch.asked)
        self.assertIn(("GET", "https://example.org/av-atlas/index.html"), fetch.asked)

    def test_pages_that_appear_while_it_waits_pass(self):
        now = [0.0]
        fetches = [self.site(gone=("leaderboards",)), self.site()]
        calls = {"n": 0}

        def fetch(url, method="GET"):
            return fetches[min(calls["n"], 1)](url, method)

        def sleep(seconds):
            calls["n"] += 1
            now[0] += seconds

        got = cs.check_live("https://example.org/av-atlas/", wait_minutes=5, pages=PAGES, required=REQUIRED,
                            fetch=fetch, sleep=sleep, clock=lambda: now[0])
        self.assertEqual(got, [])
        self.assertEqual(calls["n"], 1)

    def test_it_gives_up_when_the_time_is_up(self):
        now = [0.0]

        def sleep(seconds):
            now[0] += seconds

        with contextlib.redirect_stdout(io.StringIO()):
            got = cs.check_live("https://example.org/av-atlas/", wait_minutes=1, pages=PAGES, required=REQUIRED,
                                fetch=self.site(gone=("leaderboards",)), sleep=sleep, clock=lambda: now[0])
        self.assertTrue(got)
        self.assertLessEqual(now[0], 60)


class CommandLineTests(unittest.TestCase):
    def test_it_exits_1_and_lists_what_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            make_site(d, drop=("leaderboards/index.html",))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(cs, "expected_pages", lambda: PAGES), \
                    mock.patch.object(cs, "REQUIRED_FILES", REQUIRED):
                code = cs.main([d])
            self.assertEqual(code, 1)
            self.assertIn("page missing: leaderboards/index.html", out.getvalue())

    def test_it_exits_0_for_a_whole_site(self):
        with tempfile.TemporaryDirectory() as d:
            make_site(d)
            with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(cs, "expected_pages", lambda: PAGES), \
                    mock.patch.object(cs, "REQUIRED_FILES", REQUIRED):
                self.assertEqual(cs.main([d]), 0)


if __name__ == "__main__":
    unittest.main()
